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
`--strategy-config` (`PARC_STRATEGY_CONFIG`, `config/strategy.yaml`, which names the `backend`).
`--index-factory` and `--llm-factory` (`PARC_MCP_INDEX_FACTORY`, `PARC_MCP_LLM_FACTORY`) take
`module:callable` and replace the rules index and the language model; tests use them for doubles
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
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as SdkToolError
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from parc.core import Cut, RefusalCode
from parc.data.models import RaceNotEligible
from parc.data.quality import QualityReport, quality_report
from parc.data.schedule import HOLDOUT_SEASON, ScheduleError, race_starts
from parc.data.store import RaceStore
from parc.mcp.errors import (
    ECHO_LIMIT,
    ToolError,
    invalid,
    refused,
    to_tool_error,
    unavailable,
    validation_error,
)
from parc.rules.answer import answer_rules
from parc.rules.index import FastembedEmbedder, ModelMissingError, RuleIndex, build_index
from parc.rules.pdfs import parse_pdfs, version_articles
from parc.strategy.baseline import BaselineBackend
from parc.strategy.config import DEFAULT_PATH, StrategyConfig, load_strategy_config

log = logging.getLogger("parc.mcp")

REPO_ROOT = Path(__file__).resolve().parents[3]
MAX_N_RUNS = 2000  # PLAN_TRACK_A.md A4: the most Monte Carlo runs a what-if may ask for
MIN_SELECTIONS, MAX_SELECTIONS = 2, 4
BASELINE_BACKEND = "baseline_v1"
_RACE_ID = re.compile(r"(\d{4})_[a-z0-9_]+")
_EVENT = re.compile(r"(\d{4})_[a-z0-9_]+")
TOKENS_BASIS = "ESTIMATE: characters of the text content / 4, rounded up; not a tokenizer count"


# ---- configuration --------------------------------------------------------------------------


@dataclass(frozen=True)
class ServerConfig:
    """Where the server reads from. The two factories are test and A6 hooks (see the module doc)."""

    data_root: Path = REPO_ROOT / "data" / "clean"
    rules_root: Path = REPO_ROOT / "data" / "sources" / "fia"
    model_dir: Path = REPO_ROOT / "data" / "models" / "bge-small-en-v1.5"
    cache_root: Path = REPO_ROOT / "data" / "fastf1_cache"
    strategy_config: Path = DEFAULT_PATH
    index_factory: Callable[[], RuleIndex] | None = None
    llm_factory: Callable[[], Any] | None = None
    metrics_path: Path | None = None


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
        ("--strategy-config", "PARC_STRATEGY_CONFIG", d.strategy_config),
    ):
        p.add_argument(flag, type=Path, default=Path(env.get(var, default)))
    p.add_argument("--index-factory", default=env.get("PARC_MCP_INDEX_FACTORY"))
    p.add_argument("--llm-factory", default=env.get("PARC_MCP_LLM_FACTORY"))
    a = p.parse_args(list(argv))
    metrics = env.get("PARC_MCP_METRICS")
    return ServerConfig(
        data_root=a.data_root,
        rules_root=a.rules_root,
        model_dir=a.model_dir,
        cache_root=a.cache_root,
        strategy_config=a.strategy_config,
        index_factory=_resolve(a.index_factory) if a.index_factory else None,
        llm_factory=_resolve(a.llm_factory) if a.llm_factory else None,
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
        self._backend: BaselineBackend | None = None
        self._index: RuleIndex | None = None
        self._llm: Any = None

    # -- settings

    @property
    def strategy(self) -> StrategyConfig:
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

    # -- races

    def supported_races(self) -> list[str]:
        """The race ids in the data folder that are eligible, sorted."""
        found = []
        root = self.config.data_root
        for d in sorted(root.iterdir()) if root.is_dir() else []:
            try:
                if _RACE_ID.fullmatch(d.name) and RaceStore(d).eligibility == "ok":
                    found.append(d.name)
            except (OSError, ValueError, KeyError):
                continue
        return found

    def _supported_hint(self) -> str:
        races = self.supported_races()
        return "Supported races: " + (", ".join(races) if races else "none found") + "."

    def store(self, race_id: str) -> RaceStore:
        if not _RACE_ID.fullmatch(race_id):
            raise invalid(
                f"{race_id[:ECHO_LIMIT]!r} is not a race id.",
                "A race id is a season and an event, such as 2024_<event>. "
                + self._supported_hint(),
            )
        self.check_season(int(race_id[:4]))
        if race_id not in self._stores:
            root = self.config.data_root / race_id
            if not (root / "manifest.json").is_file() or not (root / "eligibility.json").is_file():
                raise invalid(
                    f"Race {race_id[:ECHO_LIMIT]} is not available.", self._supported_hint()
                )
            self._stores[race_id] = RaceStore(root)
        return self._stores[race_id]

    def quality(self, store: RaceStore) -> QualityReport | None:
        """One quality report per race, built on first use (None when the race has no car data)."""
        key = store.race_id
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

    def backend(self, store: RaceStore) -> BaselineBackend:
        name = self.strategy.backend
        if name != BASELINE_BACKEND:
            raise unavailable(
                f"The strategy backend {name!r} cannot be built by this server.",
                f"Set backend: {BASELINE_BACKEND} in config/strategy.yaml.",
            )
        if self._backend is None:
            self._backend = BaselineBackend(store, self.strategy)
        return self._backend

    def _build_index(self) -> RuleIndex:
        cfg = self.config
        if not (cfg.rules_root / "manifest.yaml").is_file():
            raise unavailable(
                "The FIA documents are not available on this server.",
                "Ask the person running the server to place them in the rules folder.",
            )
        embedder = FastembedEmbedder(cfg.model_dir)  # ModelMissingError when it is not there
        versions = version_articles(parse_pdfs(cfg.rules_root))
        starts = {}
        for season in self.strategy.era.seasons:
            if season == HOLDOUT_SEASON:
                continue  # the holdout season stays closed (D48)
            for event, start in race_starts(season, cfg.cache_root).items():
                starts[(season, event)] = start
        return build_index(versions, cfg.model_dir, embedder=embedder, event_starts=starts)

    def index(self) -> RuleIndex:
        if self._index is None:
            try:
                factory = self.config.index_factory
                self._index = factory() if factory is not None else self._build_index()
            except (ModelMissingError, ScheduleError, OSError) as exc:
                log.error("the rules index cannot be built: %s", exc)
                raise unavailable(
                    "The rules index is not available on this server.",
                    "Ask the person running the server to check the embedding model and the FIA "
                    "documents.",
                ) from exc
        return self._index

    def llm(self) -> Any:
        if self._llm is None:
            if self.config.llm_factory is None:
                raise unavailable(
                    "No language model is configured for rules answers.",
                    "Ask the person running the server to start it with a language model.",
                )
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
        store = service.store(race_id)
        service.require_eligible(store)
        if not 0 <= cut_lap <= store.total_laps:
            raise invalid(
                f"cut_lap {cut_lap} is outside the race.",
                f"cut_lap is from 0 to {store.total_laps} for {race_id}.",
            )
        from parc.mcp import views  # written beside this module; read only when a table is needed

        return views.race_state(
            store,
            Cut(race_id=store.race_id, lap=cut_lap),
            weekend_prior_on=service.strategy.weekend_prior != "off",
            long_runs_params=service.strategy.weekend_params.long_runs,
        )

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
        store = service.store(race_id)
        service.require_eligible(store)
        if not MIN_SELECTIONS <= len(selections) <= MAX_SELECTIONS:
            raise invalid(
                f"{len(selections)} selections were given.",
                f"Give {MIN_SELECTIONS} to {MAX_SELECTIONS} selections, each a driver and a lap.",
            )
        if any(not s.driver.strip() for s in selections):
            raise invalid("A selection has no driver.", "Give a driver code such as LEC.")
        if any(s.lap < 1 for s in selections):
            raise invalid("A selection's lap is below 1.", "Laps are numbered from 1.")
        if any(s.lap > store.total_laps for s in selections):
            raise refused(
                RefusalCode.FUTURE_LAP_BLOCKED,
                f"A selected lap is after lap {store.total_laps}, the last lap of {race_id}.",
                "Select laps that have been run: 1 to the race's laps.",
            )
        from parc.mcp import views  # written beside this module; read only when a table is needed

        cut_lap = views.compare_cut_lap([s.lap for s in selections], store.total_laps)
        cut = Cut(race_id=store.race_id, lap=cut_lap)
        visible = store.table("laps", cut)
        known = set(visible["driver"])
        unknown = sorted({s.driver for s in selections} - known)
        if unknown:
            raise invalid(
                f"No lap of {', '.join(d[:20] for d in unknown)} is visible at lap {cut_lap}.",
                "Driver codes in this race at that lap: " + ", ".join(sorted(known)) + ".",
            )
        shown = set(zip(visible["driver"], visible["lap"].astype(int), strict=True))
        if any((s.driver, s.lap) not in shown for s in selections):
            raise refused(
                RefusalCode.FUTURE_LAP_BLOCKED,
                f"A selected lap is not visible at the cut, lap {cut_lap}.",
                "The cut is the largest selected lap plus one (at most the last lap), and a lap "
                "is visible once it has ended by the leader's end of the cut lap; select earlier "
                "laps, or a later lap for another driver to raise the cut. At the last lap of "
                "the race only the leader's lap is visible.",
            )
        return views.compare_laps(
            store, [(s.driver, s.lap) for s in selections], quality=service.quality(store)
        )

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
        service.check_season(season)
        if not query.strip():
            raise invalid("The query is empty.", "Ask a question about the regulations.")
        if event is not None:
            m = _EVENT.fullmatch(event)
            if not m or int(m[1]) != season:
                raise invalid(
                    f"{event[:40]!r} is not an event of season {season}.",
                    f"Write an event id such as {season}_<event>, or leave event out for the end of "
                    "the season.",
                )
        llm = service.llm()
        index = service.index()
        try:
            answer = answer_rules(index, query, season, event, llm)
        except ValueError as exc:
            raise invalid(
                "The event is unknown for that season.",
                "Event start times are known for 2022 to 2024; leave event out for the end of "
                "the season.",
            ) from exc
        return answer.model_dump(mode="json")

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
        store = service.store(race_id)
        if store.eligibility == "ok":
            if not 1 <= decision_lap <= store.total_laps:
                raise invalid(
                    f"decision_lap {decision_lap} is outside the race.",
                    f"decision_lap is from 1 to {store.total_laps} for {race_id}.",
                )
            if view_lap is not None and not decision_lap <= view_lap <= store.total_laps:
                raise invalid(
                    f"view_lap {view_lap} is not from decision_lap to the last lap.",
                    f"view_lap is from {decision_lap} to {store.total_laps}, or leave it out.",
                )
            service.check_driver(store, driver, decision_lap - 1)
        result = service.backend(store).evaluate_decision(race_id, driver, decision_lap, view_lap)
        return result.model_dump(mode="json")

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
        service.check_n_runs(n_runs)
        store = service.store(race_id)
        service.check_compound(alt_compound)
        if alt_stops is not None and alt_stops < 0:
            raise invalid(
                "alt_stops is negative.", "alt_stops is the number of further stops, 0 or more."
            )
        if store.eligibility == "ok":
            if not 1 <= cut_lap <= store.total_laps - 1:
                raise invalid(
                    f"cut_lap {cut_lap} is outside what can be simulated.",
                    f"cut_lap must be from 1 to total_laps-1, that is 1 to {store.total_laps - 1} "
                    f"for {race_id}.",
                )
            if alt_pit_lap is not None and not cut_lap < alt_pit_lap <= store.total_laps:
                raise invalid(
                    f"alt_pit_lap {alt_pit_lap} is not after the cut (lap {cut_lap}).",
                    f"alt_pit_lap is from {cut_lap + 1} to {store.total_laps}: a stop comes after "
                    "the cut.",
                )
            service.check_driver(store, driver, cut_lap)
        result = service.backend(store).run_what_if(
            race_id, driver, cut_lap, alt_pit_lap, alt_compound, alt_stops, n_runs
        )
        return result.model_dump(mode="json")

    return server


def main(argv: Sequence[str] | None = None) -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)  # stdout carries the protocol
    config = parse_args(sys.argv[1:] if argv is None else argv)
    build_server(config).run("stdio")


if __name__ == "__main__":
    main()
