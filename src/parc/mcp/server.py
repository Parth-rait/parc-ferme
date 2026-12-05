"""The MCP tool server (PLAN_TRACK_A.md Task A4): five typed tools over stdio, each enforcing the
cut and the race's eligibility in code. Run it with `python -m parc.mcp.server`.

| Tool | What it does |
|---|---|
| `get_race_state` | the race at a cut, through `parc.mcp.views.race_state` |
| `compare_laps` | 2 to 4 laps side by side, through `parc.mcp.views.compare_laps` |
| `get_rules` | A3's `answer_rules`: a rules answer with code-checked citations |
| `evaluate_decision` | the configured `StrategyBackend`'s audit, returned unchanged |
| `run_what_if` | the configured `StrategyBackend`'s what-if, returned unchanged; `n_runs` is 1 to 2000 |

The simulator and the views produce every number; this layer only checks arguments, picks the
race and passes the answer through (invariant 1). There is no `approve` tool and `parc.mcp` never
imports `parc.rules.approval` (invariant 8).

**Errors.** Every failure is a `parc.mcp.errors.ToolError` body `{code, message, hint}` returned as
the tool result with `is_error` set, never a stack trace, a path or the SDK's own text. The SDK
rejects malformed arguments itself, before a tool runs, with unstructured text; `ParcServer.call_tool`
turns that into an `INVALID_ARGUMENT` body that names the fields and never the rejected values.
An invisible lap answers `FUTURE_LAP_BLOCKED` whether or not it ever exists, so the code reveals
nothing about what follows the cut (invariant 3).

**Measuring what MCP costs.** Set `PARC_MCP_METRICS=/path/metrics.jsonl` (or give nothing: it is off
by default) and the server appends one JSON line per call: `tool`, `outcome` (`ok` or the error
code), `duration_ms` (the tool's wall time), `response_bytes` (the serialised result as sent),
`response_chars` (the text content a model reads) and `tokens_estimate` = ceil(chars / 4), labelled
`ESTIMATE` in `tokens_basis`: it is not a tokenizer count. Arguments are not recorded.

**Configuration.** Paths come from the command line, else the environment, else the repository's
defaults: `--data-root` (`PARC_DATA_ROOT`, the clean tables), `--rules-root` (`PARC_RULES_ROOT`, the
FIA documents and their manifest), `--model-dir` (`PARC_MODEL_DIR`, the embedding model),
`--cache-root` (`PARC_CACHE_ROOT`, the FastF1 cache, for the race start times of 2022 to 2024),
`--index-cache` (`PARC_INDEX_CACHE`, the rules index built by `scripts/build_rules_index.py`),
`--strategy-config` (`PARC_STRATEGY_CONFIG`, `config/strategy.yaml`, which names the `backend`).
`--index-factory`, `--llm-factory` and `--backend-factory` (`PARC_MCP_INDEX_FACTORY`,
`PARC_MCP_LLM_FACTORY`, `PARC_MCP_BACKEND_FACTORY`) take `module:callable` and replace the rules
index, the language model and the strategy backend (called `factory(store, strategy)`; without it
only `baseline_v1` is served); tests use them for doubles
and A6 wires the model router through the second. With no language model configured `get_rules`
answers `UNAVAILABLE`.
"""

import argparse
import functools
import importlib
import json
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as SdkToolError
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from parc.core import Cut, RefusalCode
from parc.data.models import RaceNotEligible
from parc.data.quality import QualityReport, quality_report
from parc.data.schedule import (
    DEFAULT_FREEZE,
    HOLDOUT_SEASON,
    ScheduleError,
    _check_freeze,
    race_starts,
)
from parc.data.sessions import load_race_configs
from parc.data.store import RaceStore
from parc.mcp import tools
from parc.mcp.errors import (
    ECHO_LIMIT,
    ToolError,
    ToolFailure,
    invalid,
    refused,
    to_tool_error,
    unavailable,
    validation_error,
)
from parc.mcp.tools import MAX_N_RUNS, MAX_SELECTIONS, MIN_SELECTIONS  # noqa: F401
from parc.rules.index import FastembedEmbedder, ModelMissingError, RuleIndex, assemble_index
from parc.rules.index_cache import index_key, load_index_cache, model_identity
from parc.strategy.baseline import BaselineBackend
from parc.strategy.config import DEFAULT_PATH, StrategyConfig, load_strategy_config
from parc.strategy.protocol import StrategyBackend

log = logging.getLogger("parc.mcp")

REPO_ROOT = Path(__file__).resolve().parents[3]
BASELINE_BACKEND = "baseline_v1"
_RACE_ID = re.compile(r"(\d{4})_[a-z0-9_]+")
TOKENS_BASIS = "ESTIMATE: characters of the text content / 4, rounded up; not a tokenizer count"


# ---- configuration --------------------------------------------------------------------------


@dataclass(frozen=True)
class ServerConfig:
    """Where the server reads from. The two factories are test and A6 hooks (see the module doc)."""

    data_root: Path = REPO_ROOT / "data" / "clean"
    rules_root: Path = REPO_ROOT / "data" / "sources" / "fia"
    model_dir: Path = REPO_ROOT / "data" / "models" / "bge-small-en-v1.5"
    cache_root: Path = REPO_ROOT / "data" / "fastf1_cache"
    races_dir: Path = REPO_ROOT / "config" / "races"  # the race ids `get_rules` accepts as events
    index_cache: Path = (
        REPO_ROOT / "data" / "models" / "rules_index"
    )  # scripts/build_rules_index.py
    strategy_config: Path = DEFAULT_PATH
    freeze_path: Path = DEFAULT_FREEZE  # docs/FREEZE.md: the holdout season opens only with it
    index_factory: Callable[[], RuleIndex] | None = None
    # Builds the StrategyBackend named in config/strategy.yaml, e.g. Track B's make_backend, given by
    # `module:callable` so Track A never imports it. None: only baseline_v1 can be served.
    backend_factory: Callable[[RaceStore, StrategyConfig], StrategyBackend] | None = None
    llm_factory: Callable[[], Any] | None = None
    metrics_path: Path | None = None
    coverage_path: Path | None = None  # None: reports/coverage.json beside data/ (see Service)


def _resolve(spec: str) -> Callable[..., Any]:
    """`module:callable` as the callable."""
    module, _, attr = spec.partition(":")
    if not module or not attr:
        raise SystemExit(f"a factory is written module:callable, not {spec!r}")
    try:
        return getattr(importlib.import_module(module), attr)
    except (ImportError, AttributeError) as exc:
        raise SystemExit(f"cannot load the factory {spec!r}: {exc}") from exc


def parse_args(argv: Sequence[str], env: Mapping[str, str] | None = None) -> ServerConfig:
    """The command line over the environment over the defaults."""
    env = os.environ if env is None else env
    d = ServerConfig()
    p = argparse.ArgumentParser(
        prog="python -m parc.mcp.server", description=__doc__.split("\n")[0]
    )
    for flag, var, default in (
        ("--data-root", "PARC_DATA_ROOT", d.data_root),
        ("--rules-root", "PARC_RULES_ROOT", d.rules_root),
        ("--model-dir", "PARC_MODEL_DIR", d.model_dir),
        ("--cache-root", "PARC_CACHE_ROOT", d.cache_root),
        ("--index-cache", "PARC_INDEX_CACHE", d.index_cache),
        ("--strategy-config", "PARC_STRATEGY_CONFIG", d.strategy_config),
    ):
        p.add_argument(flag, type=Path, default=Path(env.get(var, default)))
    p.add_argument("--index-factory", default=env.get("PARC_MCP_INDEX_FACTORY"))
    p.add_argument("--llm-factory", default=env.get("PARC_MCP_LLM_FACTORY"))
    p.add_argument("--backend-factory", default=env.get("PARC_MCP_BACKEND_FACTORY"))
    a = p.parse_args(list(argv))
    metrics = env.get("PARC_MCP_METRICS")
    return ServerConfig(
        data_root=a.data_root,
        rules_root=a.rules_root,
        model_dir=a.model_dir,
        cache_root=a.cache_root,
        index_cache=a.index_cache,
        strategy_config=a.strategy_config,
        index_factory=_resolve(a.index_factory) if a.index_factory else None,
        llm_factory=_resolve(a.llm_factory) if a.llm_factory else None,
        backend_factory=_resolve(a.backend_factory) if a.backend_factory else None,
        metrics_path=Path(metrics) if metrics else None,
    )


# ---- results and metrics --------------------------------------------------------------------


def _text(payload: Any) -> TextContent:
    return TextContent(type="text", text=json.dumps(payload, separators=(",", ":")))


def ok_result(payload: dict[str, Any]) -> CallToolResult:
    return CallToolResult(content=[_text(payload)], structured_content=payload, is_error=False)


def error_result(error: ToolError) -> CallToolResult:
    body = error.model_dump(mode="json")
    return CallToolResult(content=[_text(body)], structured_content=body, is_error=True)


class Metrics:
    """The per-call recorder; off (and free) unless a path is given."""

    def __init__(self, path: Path | None):
        self.path = path
        self._lock = threading.Lock()

    def record(self, tool: str, outcome: str, seconds: float, result: CallToolResult) -> None:
        if self.path is None:
            return
        chars = sum(len(c.text) for c in result.content if isinstance(c, TextContent))
        line = {
            "tool": tool,
            "outcome": outcome,
            "duration_ms": round(seconds * 1000, 3),
            "response_bytes": len(
                result.model_dump_json(by_alias=True, exclude_none=True).encode()
            ),
            "response_chars": chars,
            "tokens_estimate": (chars + 3) // 4,
            "tokens_basis": TOKENS_BASIS,
        }
        try:
            with self._lock, open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(line) + "\n")
        except OSError:
            log.warning("cannot write the metrics file")  # never fail a tool over its measurement


# ---- the service behind the tools -----------------------------------------------------------


class Service:
    """What the tools share: the settings, the stores, the backend, the rules index and the model,
    each built on first use."""

    def __init__(self, config: ServerConfig):
        self.config = config
        self.metrics = Metrics(config.metrics_path)
        self._strategy: StrategyConfig | None = None
        self._stores: dict[str, RaceStore] = {}
        self._quality: dict[str, QualityReport | None] = {}
        self._backend: StrategyBackend | None = None
        self._index: RuleIndex | None = None
        self._race_dates: dict[str, date | None] | None = None
        self._llm: Any = None
        # The SDK runs sync tools on worker threads and the API's /ask runs outside its lock, so
        # concurrent calls reach the lazy builders below. Each is built once (double-checked under
        # its own lock); reads that are already built never wait, so read-only calls stay concurrent.
        self._lock_strategy = threading.Lock()
        self._lock_stores = threading.Lock()
        self._lock_quality = threading.Lock()
        self._lock_backend = threading.Lock()
        self._lock_index = threading.Lock()
        self._lock_llm = threading.Lock()

    # -- settings

    @property
    def strategy(self) -> StrategyConfig:
        if self._strategy is None:
            with self._lock_strategy:
                if self._strategy is None:
                    try:
                        self._strategy = load_strategy_config(self.config.strategy_config)
                    except (OSError, ValueError) as exc:
                        log.error("the strategy settings cannot be loaded: %s", exc)
                        raise unavailable(
                            "The strategy settings cannot be loaded.",
                            "Ask the person running the server to check config/strategy.yaml.",
                        ) from exc
        return self._strategy

    def _seasons(self) -> tuple[int, int]:
        seasons = self.strategy.era.seasons
        return min(seasons), max(seasons)

    def check_season(self, season: int) -> None:
        lo, hi = self._seasons()
        if season not in self.strategy.era.seasons:
            raise refused(
                RefusalCode.OUT_OF_SCOPE_V1,
                f"Season {season} is outside {lo} to {hi}.",
                f"Only Grand Prix races of {lo} to {hi} are supported in version one.",
            )

    def check_holdout(self, season: int) -> None:
        """The holdout season (2025) is closed unless docs/FREEZE.md is valid (D48), although
        config/strategy.yaml lists it: every race-scoped path refuses it with OUT_OF_SCOPE_V1."""
        if season != HOLDOUT_SEASON:
            return
        try:
            _check_freeze(self.config.freeze_path)
        except (ScheduleError, OSError, ValueError) as exc:
            log.info("holdout refused: %s", exc)
            raise refused(
                RefusalCode.OUT_OF_SCOPE_V1,
                f"Season {season} is the holdout and is not open.",
                "The holdout opens only after the freeze record exists (D48); pick a race of "
                "2022 to 2024.",
            ) from exc

    # -- races

    def race_date(self, race_id: str) -> date | None:
        """The date of a configured race (config/races), or None when `race_id` is not one."""
        if self._race_dates is None:
            try:
                configs = load_race_configs(self.config.races_dir)
            except (OSError, ValueError) as exc:
                log.error("the race configuration cannot be read: %s", exc)
                configs = {}
            self._race_dates = {rid: r.race_date for rid, r in configs.items()}
        return self._race_dates.get(race_id)

    def supported_races(self) -> list[str]:
        """The race ids in the data folder that are eligible, sorted."""
        found = []
        root = self.config.data_root
        for d in sorted(root.iterdir()) if root.is_dir() else []:
            try:
                if not _RACE_ID.fullmatch(d.name):
                    continue
                self.check_holdout(int(d.name[:4]))  # a closed holdout is not offered either
                if RaceStore(d).eligibility == "ok":
                    found.append(d.name)
            except (OSError, ValueError, KeyError, ToolFailure):
                continue
        return found

    def _supported_hint(self) -> str:
        races = self.supported_races()
        return "Supported races: " + (", ".join(races) if races else "none found") + "."

    def catalogue_verdict(self, race_id: str) -> tuple[RefusalCode, list[str]] | None:
        """The refusal of a catalogue race that has no clean folder (D54), or None when no source
        records one. A refused race is built nowhere (the pipeline and the coverage run write no
        clean folder for it), so its verdict is read from, in order: `<data_root>/<id>.status.json`
        (the pipeline's clean stage), `<data_root>/../eligibility/<id>.json` (its eligibility
        stage) and the coverage run's report (`reports/coverage.json` beside `data/`, or
        `ServerConfig.coverage_path`). Only the two refusal codes count; a source that is absent,
        unreadable or says ok gives None, so the caller keeps its own answer."""
        root = self.config.data_root
        codes = {RefusalCode.UNSUPPORTED_RACE_CONDITION.value, RefusalCode.INSUFFICIENT_DATA.value}

        def read(path: Path) -> Any:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None

        def found(code: Any, reasons: Any) -> tuple[RefusalCode, list[str]] | None:
            if code not in codes:
                return None
            return RefusalCode(code), [str(r) for r in reasons or [] if isinstance(r, str)]

        doc = read(root / f"{race_id}.status.json")
        if isinstance(doc, dict) and doc.get("status") == "refused":
            if hit := found(doc.get("code"), doc.get("reasons")):
                return hit
        doc = read(root.parent / "eligibility" / f"{race_id}.json")
        if isinstance(doc, dict) and doc.get("race") != "ok":
            if hit := found(doc.get("race"), doc.get("reasons")):
                return hit
        path = self.config.coverage_path or root.parent.parent / "reports" / "coverage.json"
        doc = read(path)
        rows = doc.get("races") if isinstance(doc, dict) else None
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and row.get("race_id") == race_id:
                if row.get("status") == "refused":
                    return found(row.get("code"), row.get("reasons"))
                break
        return None

    def store(self, race_id: str) -> RaceStore:
        if not _RACE_ID.fullmatch(race_id):
            raise invalid(
                f"{race_id[:ECHO_LIMIT]!r} is not a race id.",
                "A race id is a season and an event, such as 2024_<event>. "
                + self._supported_hint(),
            )
        self.check_season(int(race_id[:4]))
        self.check_holdout(int(race_id[:4]))
        if race_id not in self._stores:
            root = self.config.data_root / race_id
            if not (root / "manifest.json").is_file() or not (root / "eligibility.json").is_file():
                verdict = self.catalogue_verdict(race_id)
                if verdict is not None:  # refused at every cut with its code, never "not available"
                    raise RaceNotEligible(verdict[0])
                raise invalid(
                    f"Race {race_id[:ECHO_LIMIT]} is not available.", self._supported_hint()
                )
            with self._lock_stores:
                if race_id not in self._stores:
                    self._stores[race_id] = RaceStore(root)
        return self._stores[race_id]

    def quality(self, store: RaceStore) -> QualityReport | None:
        """One quality report per race, built on first use (None when the race has no car data)."""
        key = store.race_id
        if key not in self._quality:
            with self._lock_quality:
                if key not in self._quality:
                    has_car = (store.root / "car_data_clean.parquet").is_file()
                    self._quality[key] = (
                        quality_report(store.root.parent, [store.root.name]) if has_car else None
                    )
        return self._quality[key]

    @staticmethod
    def require_eligible(store: RaceStore) -> None:
        """The race's refusal code for an ineligible race (D54): it is refused at every cut."""
        if store.eligibility != "ok":
            raise RaceNotEligible(RefusalCode(store.eligibility))

    def visible_drivers(self, store: RaceStore, cut_lap: int) -> set[str]:
        """The drivers with a lap row at the cut (only what the cut shows)."""
        laps = store.table("laps", Cut(race_id=store.race_id, lap=cut_lap))
        return set(laps["driver"])

    def check_driver(self, store: RaceStore, driver: str, cut_lap: int) -> None:
        """INVALID_ARGUMENT for a driver with no lap at the cut. At cut 0 nothing is shown, so the
        backend answers for the driver."""
        if cut_lap < 1 or store.eligibility != "ok":
            return
        known = self.visible_drivers(store, cut_lap)
        if driver not in known:
            raise invalid(
                f"Driver {driver[:20]!r} has no lap in {store.race_id} at lap {cut_lap}.",
                "Driver codes in this race at that lap: " + ", ".join(sorted(known)) + ".",
            )

    # -- backend, rules index, model

    def backend(self, store: RaceStore) -> StrategyBackend:
        factory = self.config.backend_factory
        name = self.strategy.backend
        if factory is None and name != BASELINE_BACKEND:
            raise unavailable(
                f"The strategy backend {name!r} cannot be built by this server.",
                f"Set backend: {BASELINE_BACKEND} in config/strategy.yaml.",
            )
        if self._backend is None:
            with self._lock_backend:
                if self._backend is None:
                    self._backend = (
                        factory(store, self.strategy)
                        if factory is not None
                        else BaselineBackend(store, self.strategy)
                    )
        return self._backend

    def _build_index(self) -> RuleIndex:
        cfg = self.config
        if not (cfg.rules_root / "manifest.yaml").is_file():
            raise unavailable(
                "The FIA documents are not available on this server.",
                "Ask the person running the server to place them in the rules folder.",
            )
        # The corpus is never parsed or embedded inside a tool call (that took over 30 minutes and
        # several GB): a person builds the index once with scripts/build_rules_index.py and the
        # server loads it. A missing or stale cache answers UNAVAILABLE at once.
        loaded = load_index_cache(
            cfg.index_cache, index_key(cfg.rules_root, model_identity(cfg.model_dir))
        )
        if isinstance(loaded, str):
            log.error("the rules index cache cannot be used: %s", loaded)
            raise unavailable(
                "The rules index has not been built for this corpus and model.",
                "Ask the person running the server to run scripts/build_rules_index.py.",
            )
        versions, vectors = loaded
        embedder = FastembedEmbedder(cfg.model_dir)  # ModelMissingError when it is not there
        starts = {}
        for season in self.strategy.era.seasons:
            try:
                self.check_holdout(season)
            except ToolFailure:
                continue  # the holdout season stays closed until the freeze is valid (D48)
            try:
                season_starts = race_starts(season, cfg.cache_root, freeze_path=cfg.freeze_path)
            except ScheduleError as exc:
                if season != HOLDOUT_SEASON:
                    raise
                log.warning("holdout %s race starts are not available, skipped: %s", season, exc)
                continue
            for event, start in season_starts.items():
                starts[(season, event)] = start
        return assemble_index(versions, vectors, embedder, starts)

    def index(self) -> RuleIndex:
        if self._index is None:
            with self._lock_index:
                if self._index is None:
                    try:
                        factory = self.config.index_factory
                        self._index = factory() if factory is not None else self._build_index()
                    except (ModelMissingError, ScheduleError, OSError) as exc:
                        log.error("the rules index cannot be built: %s", exc)
                        raise unavailable(
                            "The rules index is not available on this server.",
                            "Ask the person running the server to check the embedding model and "
                            "the FIA documents.",
                        ) from exc
        return self._index

    def llm(self) -> Any:
        if self._llm is None:
            if self.config.llm_factory is None:
                raise unavailable(
                    "No language model is configured for rules answers.",
                    "Ask the person running the server to start it with a language model.",
                )
            with self._lock_llm:
                if self._llm is None:
                    self._llm = self.config.llm_factory()
        return self._llm

    # -- the tools' checks that need the strategy settings

    def check_n_runs(self, n_runs: int) -> None:
        if not 1 <= n_runs <= MAX_N_RUNS:
            raise invalid(f"n_runs is {n_runs}.", f"n_runs is at least 1 and at most {MAX_N_RUNS}.")

    def check_compound(self, compound: str | None) -> None:
        dry = list(self.strategy.compounds.dry)
        if compound is not None and compound not in dry:
            raise invalid(
                f"{compound[:20]!r} is not a dry compound.",
                "Dry compounds: " + ", ".join(dry) + ".",
            )

    # -- the metered call

    def instrument(self, fn: Callable[..., dict[str, Any]]) -> Callable[..., CallToolResult]:
        """`fn` as a tool body: its dict is the result, any exception a structured error, and the
        call is timed for the metrics file."""

        @functools.wraps(fn)
        def run(*args: Any, **kwargs: Any) -> CallToolResult:
            start = time.perf_counter()
            try:
                result, outcome = ok_result(fn(*args, **kwargs)), "ok"
            except Exception as exc:  # noqa: BLE001 - every failure is a structured error
                error = to_tool_error(exc, fn.__name__)
                if error.code == "INTERNAL_ERROR":
                    log.exception("tool %s failed unexpectedly", fn.__name__)
                result, outcome = error_result(error), str(error.code)
            self.metrics.record(fn.__name__, outcome, time.perf_counter() - start, result)
            return result

        return run


# ---- the server -----------------------------------------------------------------------------


class Selection(BaseModel):
    """One lap of one driver, for `compare_laps`."""

    model_config = ConfigDict(extra="forbid")

    driver: Annotated[str, Field(description="Driver code as in the race, e.g. LEC")]
    lap: Annotated[StrictInt, Field(description="Race lap number, 1 to the race's laps")]


class ParcServer(MCPServer):
    """An MCPServer whose argument-validation failures are structured errors too."""

    def __init__(self, service: Service):
        super().__init__(
            "parc-mcp",
            instructions=(
                "Race-strategy tools over real dry Grand Prix races of 2022 to 2025. Every read "
                "is cut at a lap; nothing after the cut is visible. Figures are labelled MEASURED, "
                "INFERRED, MODELLED, CITED or ASSUMED, and a person makes the call."
            ),
        )
        self.service = service

    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None, context: Any = None
    ) -> Any:
        if arguments is None:  # no arguments at all: the missing fields are named as for {}
            arguments = {}
        try:
            return await super().call_tool(name, arguments, context)
        except SdkToolError as exc:
            start = time.perf_counter()
            if isinstance(exc.__cause__, ValidationError):
                error = validation_error(exc.__cause__, name)
            elif str(exc).startswith("Unknown tool"):
                names = ", ".join(sorted(t.name for t in self._tool_manager.list_tools()))
                error = ToolError(
                    code="INVALID_ARGUMENT",
                    message=f"There is no tool called {name[:40]!r}.",
                    hint=f"The tools are: {names}.",
                )
            else:
                log.error("tool %s failed before it ran: %r", name, exc.__cause__ or exc)
                error = to_tool_error(RuntimeError(), name)
            result = error_result(error)
            self.service.metrics.record(name, str(error.code), time.perf_counter() - start, result)
            return result


def build_server(config: ServerConfig) -> ParcServer:
    """The five tools over `config`. Nothing is read until a tool is called."""
    service = Service(config)
    server = ParcServer(service)

    def tool(fn: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
        server.add_tool(service.instrument(fn), name=fn.__name__, structured_output=False)
        return fn

    @tool
    def get_race_state(
        race_id: Annotated[str, Field(description="Race id, season and event, e.g. 2024_<event>")],
        cut_lap: Annotated[StrictInt, Field(description="Last lap visible; 0 is before the start")],
    ) -> dict[str, Any]:
        """The race as it stood at the cut: timing tower, gaps, stints, track status, weather and
        car positions, as labelled figures. Nothing after `cut_lap` is visible."""
        return tools.get_race_state(service, race_id, cut_lap)

    @tool
    def compare_laps(
        race_id: Annotated[str, Field(description="Race id, season and event, e.g. 2024_<event>")],
        selections: Annotated[
            list[Selection], Field(description="2 to 4 laps, each a driver and a race lap number")
        ],
    ) -> dict[str, Any]:
        """Compare 2 to 4 race laps: sector and speed-trap table, distance-aligned traces, zone
        breakdown and coasting share. The cut is the largest lap selected plus one, capped at the
        race length, so two cars on the same lap can be compared; a lap that had not ended at that
        cut is refused. At the last lap of the race only the leader's lap is visible."""
        return tools.compare_laps(service, race_id, selections)

    @tool
    def get_rules(
        query: Annotated[str, Field(description="A question about the FIA regulations")],
        season: Annotated[StrictInt, Field(description="Season of the rules, 2022 to 2025")],
        event: Annotated[
            str | None,
            Field(
                description="Event id such as 2024_<event> (rules in force at its start), or none"
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Answer a rules question from the FIA documents in force in the season (or at the event),
        with citations checked in code against the articles retrieved. An unsupported question
        gets a refusal, never a guess."""
        return tools.get_rules(service, query, season, event)

    @tool
    def evaluate_decision(
        race_id: Annotated[str, Field(description="Race id, season and event, e.g. 2024_<event>")],
        driver: Annotated[str, Field(description="Driver code as in the race, e.g. LEC")],
        decision_lap: Annotated[StrictInt, Field(description="The in-lap of the stop judged")],
        view_lap: Annotated[
            StrictInt | None,
            Field(description="The lap the viewer has reached; hindsight only at the last lap"),
        ] = None,
    ) -> dict[str, Any]:
        """Review a stop decision with the configured strategy backend: a verdict worded as the
        model's judgement, from what was known before the decision lap and, once the race is over,
        with hindsight. The backend's result is returned unchanged."""
        return tools.evaluate_decision(service, race_id, driver, decision_lap, view_lap)

    @tool
    def run_what_if(
        race_id: Annotated[str, Field(description="Race id, season and event, e.g. 2024_<event>")],
        driver: Annotated[str, Field(description="Driver code as in the race, e.g. LEC")],
        cut_lap: Annotated[
            StrictInt,
            Field(description="Last lap the model may read, from 1 to total_laps-1"),
        ],
        alt_pit_lap: Annotated[
            StrictInt | None, Field(description="In-lap of the alternative stop, after the cut")
        ] = None,
        alt_compound: Annotated[
            str | None, Field(description="Compound fitted at the alternative stop")
        ] = None,
        alt_stops: Annotated[
            StrictInt | None, Field(description="Further stops after the cut in the alternative")
        ] = None,
        n_runs: Annotated[
            StrictInt, Field(description=f"Monte Carlo runs, 1 to {MAX_N_RUNS}")
        ] = 500,
    ) -> dict[str, Any]:
        """Simulate the rest of the race from the cut with the configured strategy backend, the
        baseline plan against an alternative stop, on common random numbers. The backend's result
        is returned unchanged; every figure is MODELLED."""
        return tools.run_what_if(
            service, race_id, driver, cut_lap, alt_pit_lap, alt_compound, alt_stops, n_runs
        )

    return server


def main(argv: Sequence[str] | None = None) -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)  # stdout carries the protocol
    config = parse_args(sys.argv[1:] if argv is None else argv)
    build_server(config).run("stdio")


if __name__ == "__main__":
    main()
