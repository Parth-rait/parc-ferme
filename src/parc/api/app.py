"""The A5 API (PLAN_TRACK_A.md Task A5): FastAPI over the five MCP tool functions.

`create_app(config=None)` builds the app; `app` is the default one (`uvicorn parc.api.app:app`).
It calls `parc.mcp.tools` directly through one `parc.mcp.server.Service`, so the HTTP surface and
the MCP surface share every argument check, every cut check and every refusal. The simulator and
the views make every number; this layer routes, wraps and measures (invariant 1). It holds no
strategy logic, never imports `parc.rules.approval` (invariant 8) and imports nothing of Track B.

**Endpoints** (see the plan's table):

| Endpoint | Body or query | Answer |
|---|---|---|
| `GET /api/races` | none | list of `RaceEntry` (2022 to 2024; 2025 only when the freeze record is valid) |
| `GET /api/race/state` | `race_id`, `cut_lap` | the `race_state` payload at the top level + envelope |
| `GET /api/race/positions` | `race_id`, `cut_lap` | `position_samples` (D69): the real position samples from the end of lap N-1 to the end of lap N, + envelope |
| `POST /api/race/compare` | `race_id`, `selections` | the compare payload + envelope |
| `POST /api/what-if` | `WhatIfRequest` | the backend's result + envelope |
| `POST /api/decision-audit` | `DecisionAuditRequest` | the backend's result + envelope + `race_rules` (the race's rule file items, `CITED` if approved with a citation, else `ASSUMED` with its source hint, each with `used_by_audit`; read from config/events, never from lap data) + `audit_rule` (the one rule the backend applied, `ASSUMED`, and whether it matches the rule file) |
| `POST /api/ask` | `AskRequest` | A6's agent (`env_ask_handler`); `UNAVAILABLE` with no model configured |
| `GET /health` | none | `{"status": "ok"}` |
| `GET /metrics` | none | latency per endpoint and cost, from this app's own call log |

**Envelope.** Every race-scoped answer carries `race_id`, `cut_lap` (the knowledge cut shown: the
cut asked for; for compare, the D68 cut, the largest selected lap plus one; for a decision audit,
`view_lap`, else `decision_lap`, the lap the backend reads when no `view_lap` is given: it then
answers `unavailable` with "scrub to at least decision lap + 2", the action not being visible yet), `backend_name` and `evidence_labels` (the
sorted evidence labels found in the payload).

**The 2025 holdout.** config/strategy.yaml lists 2025, but the holdout is closed (D48): every
race-scoped endpoint (and `/api/ask`, before any answer) refuses a 2025 race with `OUT_OF_SCOPE_V1`
unless docs/FREEZE.md is valid; `/api/races` lists the 2025 races only when the same check
(`Service.check_holdout`) passes. `Service.store` does this, so the MCP tools refuse it too.

**Concurrency.** One lock serialises cache misses: the service builds its stores, quality reports
and backend lazily, and the backend keeps lazy fit caches, which this layer cannot show to be safe
under threads. A `race_state` or `position_samples` cache hit does not take it (a finished payload
is only copied), so a long what-if never blocks a state that was already computed.

**Errors.** A failure is the `parc.mcp.errors.ToolError` body `{code, message, hint}` at the top
level, never a stack trace or a path: `INVALID_ARGUMENT` and every refusal code are HTTP 422,
`UNAVAILABLE` is 503, `INTERNAL_ERROR` is 500. A backend's own `status: "unavailable"` result (a
refused race for the decision tools) is a valid result: HTTP 200 with that status.

**Configuration.** `ApiConfig.server` is the MCP `ServerConfig` (command-line defaults over the
environment: `PARC_DATA_ROOT`, `PARC_STRATEGY_CONFIG`, ...), `races_dir` is `PARC_RACES_DIR`
(`config/races`), `metrics_path` is `PARC_API_METRICS` (a JSONL file with one line per call, off
when unset; arguments are not recorded). CORS allows only the Vite dev server
(`http://localhost:5173` and `http://127.0.0.1:5173`).
"""

from __future__ import annotations

import copy
import json
import logging
import math
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http import HTTPMethod
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from starlette.exceptions import HTTPException as StarletteHTTPException

from parc.core import Evidence
from parc.data.schedule import HOLDOUT_SEASON
from parc.mcp import tools
from parc.mcp.errors import ECHO_LIMIT, ToolError, ToolFailure, sanitise, to_tool_error, unavailable
from parc.mcp.server import REPO_ROOT, ServerConfig, Service, parse_args

log = logging.getLogger("parc.api")

DEV_UI_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")  # the Vite dev server
REFUSAL_NOTE = "A refusal covers the whole race, at every lap (D54); no part of it is answered."
_EVIDENCE_ORDER = ("MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED")
_DEFAULT_REASONS = {
    "UNSUPPORTED_RACE_CONDITION": "A wet, red-flagged or shortened race: not supported in "
    "version one, and never approximated.",
    "INSUFFICIENT_DATA": "The timing data fails the coverage thresholds.",
}
STATE_CACHE_SIZE = 128  # finished race_state payloads kept per app (LRU)
_NO_TABLE = "No clean table for this race is available on this server."


# ---- configuration --------------------------------------------------------------------------


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


@dataclass(frozen=True)
class ApiConfig:
    """Where the API reads from (see the module doc)."""

    server: ServerConfig = field(default_factory=lambda: parse_args([]))
    races_dir: Path = field(
        default_factory=lambda: _env_path("PARC_RACES_DIR") or REPO_ROOT / "config" / "races"
    )
    metrics_path: Path | None = field(default_factory=lambda: _env_path("PARC_API_METRICS"))
    cors_origins: tuple[str, ...] = DEV_UI_ORIGINS


# ---- request and response models ------------------------------------------------------------


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SelectionIn(_Request):
    """One lap of one driver, for compare."""

    driver: str
    lap: StrictInt


class CompareRequest(_Request):
    """Mirrors `parc.mcp.tools.compare_laps`: 2 to 4 selections."""

    race_id: str
    selections: list[SelectionIn]


class WhatIfRequest(_Request):
    """Mirrors `parc.mcp.tools.run_what_if`; `n_runs` is 1 to 2000."""

    race_id: str
    driver: str
    cut_lap: StrictInt
    alt_pit_lap: StrictInt | None = None
    alt_compound: str | None = None
    alt_stops: StrictInt | None = None
    n_runs: StrictInt = 500


class DecisionAuditRequest(_Request):
    """Mirrors `parc.mcp.tools.evaluate_decision`."""

    race_id: str
    driver: str
    decision_lap: StrictInt
    view_lap: StrictInt | None = None


class AskRequest(_Request):
    """A question for A6's agent, asked at a cut."""

    race_id: str
    cut_lap: StrictInt
    question: Annotated[str, Field(max_length=tools.MAX_QUERY_CHARS)]  # rt70; the agent caps lower
    driver: str | None = None
    # The stop lap the interface proposes when the question names none: the pinned driver's latest
    # stop before the cut. The agent uses it only for a decision question with no lap of its own.
    decision_lap: StrictInt | None = None


RefusalOrOk = Literal["ok", "UNSUPPORTED_RACE_CONDITION", "INSUFFICIENT_DATA"]


class RaceEntry(BaseModel):
    race_id: str
    season: int
    name: str
    eligibility: RefusalOrOk
    reason: str | None
    refusal_code: Literal["UNSUPPORTED_RACE_CONDITION", "INSUFFICIENT_DATA"] | None
    note: str | None
    openable: bool


class Envelope(BaseModel):
    """What every race-scoped response carries; the rest of the payload rides beside it."""

    model_config = ConfigDict(extra="allow")

    race_id: str
    cut_lap: int
    backend_name: str
    evidence_labels: list[Evidence]


class RaceStateResponse(Envelope):
    """`parc.mcp.views.race_state` flattened at the top level (see its docstring for each key)."""

    race_laps: Any
    cut_moment_s: Any
    eligibility: Any
    timing_tower: Any
    stints: Any
    track_status: Any
    weather: Any
    positions: Any
    weekend_coverage: Any
    gap_trace: Any
    pace_by_tyre_age: Any
    track_outline: Any
    not_yet_timed: Any


class PositionSamplesResponse(Envelope):
    """`parc.mcp.views.position_samples` at the top level (D69): `lap`, `from_lap`, `label`,
    `window_start_s`, `window_end_s`, `sampling`, `drivers` (each with `samples` as
    `[t_s, x_m, y_m]` rows and `gaps_before`) and `message`."""

    lap: int
    from_lap: int | None
    label: str
    window_start_s: Any
    window_end_s: Any
    sampling: Any
    drivers: list[Any]
    message: str | None


class CompareResponse(Envelope):
    """`parc.mcp.views.compare_laps` at the top level."""


class StrategyResponse(Envelope):
    """A `StrategyBackend` result (`WhatIfResult` or `DecisionAuditResult`) unchanged, with the
    envelope. `status` is `ok` or `unavailable` (then `refusal` and `reason` say why: HTTP 200)."""

    status: Literal["ok", "unavailable"]


class RuleFigure(BaseModel):
    value: float | int | str
    unit: str
    evidence: Literal["CITED", "ASSUMED"]
    source: str


class RuleCitationOut(BaseModel):
    doc: str
    article: str
    issue: str
    effective_date: str
    page: int | None = None


class RaceRule(BaseModel):
    """One item of the race's rule file (fixed before the race, so no cut). `used_by_audit` is
    true only for the rule the backend applies to the verdict (`AuditRule`)."""

    key: str
    label: str
    figure: RuleFigure
    status: str
    citation: RuleCitationOut | None = None
    source_hint: str | None = None
    used_by_audit: bool


class AuditRule(BaseModel):
    """The rule the backend applied to the verdict: `parc.strategy.config.default_rule_config`,
    `ASSUMED` until a person approves the season's rule file. `matches_rule_file` compares it with
    the race's rule file (null when the file has no such item)."""

    key: str
    figure: RuleFigure
    matches_rule_file: bool | None


# The one rule the baseline backend applies (parc.strategy.baseline, `_rules`).
AUDIT_RULE_KEY = "min_distinct_dry_compounds"


class DecisionAuditResponse(StrategyResponse):
    race_rules: list[RaceRule] = []
    audit_rule: AuditRule | None = None
    # What the ex_ante half alone says (`sound`, `poor` or `between`), by the verdict rule's lines in
    # config/strategy.yaml, so the interface can lead with it before the flag, when `verdict` is
    # `pending_hindsight`. Words only: the interface compares and computes nothing.
    ex_ante_judgement: Literal["sound", "poor", "between"] | None = None


def _rule_file(race_id: str, root: Path | None) -> tuple[int, Mapping[str, Any]] | None:
    """(season, items) of the race's rule file (season file overlaid with the event file), or None
    if the race id or the file does not load: rules are context, so a bad file never fails the audit."""
    import re

    from parc.rules.configs import load_rule_config

    m = re.fullmatch(r"(\d{4})_(.+)", race_id)
    if not m:
        return None
    season = int(m.group(1))
    try:
        items = load_rule_config(season, m.group(2), root or REPO_ROOT / "config" / "events").items
    except Exception:  # noqa: BLE001 - rules are context; a bad file never fails the audit
        log.warning("rule config for %s did not load", race_id)
        return None
    return season, items


def race_rules(race_id: str, root: Path | None = None) -> list[dict[str, Any]]:
    """The race's rule items. Empty if none load. Only `AUDIT_RULE_KEY` is used by the audit."""
    import re

    loaded = _rule_file(race_id, root)
    if loaded is None:
        return []
    season, items = loaded
    out: list[dict[str, Any]] = []
    for key, it in items.items():
        cited = it.status == "CITED" and it.citation is not None
        page = None
        if it.source_hint:
            pm = re.search(r"page (\d+)", it.source_hint)
            page = int(pm.group(1)) if pm and cited else None
        out.append(
            {
                "key": key,
                "label": key.replace("_", " ").capitalize(),
                "figure": {
                    "value": it.value,
                    "unit": it.unit,
                    "evidence": "CITED" if cited else "ASSUMED",
                    "source": f"config/events/{season}",
                },
                "status": it.status,
                "citation": (
                    {
                        "doc": it.citation.doc,
                        "article": it.citation.article,
                        "issue": str(it.citation.issue),
                        "effective_date": it.citation.effective_date.isoformat(),
                        "page": page,
                    }
                    if cited and it.citation
                    else None
                ),
                "source_hint": it.source_hint,
                "used_by_audit": key == AUDIT_RULE_KEY,
            }
        )
    return out


def audit_rule(race_id: str, root: Path | None = None) -> dict[str, Any] | None:
    """The rule the backend applied, from `default_rule_config(season)`. None on any load error."""
    from parc.strategy.config import default_rule_config

    loaded = _rule_file(race_id, root)
    if loaded is None:
        return None
    season, items = loaded
    try:
        rule = default_rule_config(season)
    except Exception:  # noqa: BLE001 - an unknown season or a bad strategy config is context, not a failure
        log.warning("default rule for %s did not load", race_id)
        return None
    file_item = items.get(AUDIT_RULE_KEY)
    matches = None if file_item is None else file_item.value == rule.min_distinct_dry_compounds
    return {
        "key": AUDIT_RULE_KEY,
        "figure": {
            "value": rule.min_distinct_dry_compounds,
            "unit": "compounds",
            "evidence": "ASSUMED",
            "source": rule.source,
        },
        "matches_rule_file": matches,
    }


def ex_ante_judgement(
    payload: Mapping[str, Any], strategy_config: str | Path | None = None
) -> str | None:
    """`sound`, `poor` or `between` for the audit's ex_ante probability of a poor outcome, by the
    rule `classify_verdict` applies (poor at or above the poor line, sound at or below the sound
    line, both from the server's strategy config, `config/strategy.yaml` by default). None when the
    audit is not ok or has no such figure."""
    from parc.strategy.config import load_strategy_config

    fig = payload.get("p_poor_ex_ante")
    if isinstance(fig, Mapping) and isinstance(fig.get("figure"), Mapping):
        fig = fig["figure"]
    value = fig.get("value") if isinstance(fig, Mapping) else None
    if (
        payload.get("status") != "ok"
        or isinstance(value, bool)
        or not isinstance(value, int | float)
    ):
        return None
    try:
        rule = load_strategy_config(strategy_config).verdict
    except Exception:  # noqa: BLE001 - context for the interface; a bad config never fails the audit
        log.warning("verdict rule did not load")
        return None
    if value >= rule.poor_probability:
        return "poor"
    return "sound" if value <= rule.sound_probability else "between"


class AskResponse(BaseModel):
    """A6's answer, or `status: "unavailable"` with `code: "UNAVAILABLE"` until it is wired."""

    model_config = ConfigDict(extra="allow")

    status: str
    race_id: str
    cut_lap: int
    backend_name: str | None = None
    evidence_labels: list[Evidence] = []
    # The plain verdict is `answer`; this is what stands behind it (notes, evidence labels,
    # knowledge modes, the caveat; the facts when the answer is a template), shown folded away.
    evidence_notes: list[str] = []
    code: str | None = None
    reason: str | None = None
    hint: str | None = None


class ErrorBody(BaseModel):
    """`parc.mcp.errors.ToolError`: `code` is a refusal code or INVALID_ARGUMENT, UNAVAILABLE or
    INTERNAL_ERROR."""

    code: str
    message: str
    hint: str


class HealthResponse(BaseModel):
    status: Literal["ok"]


class EndpointMetrics(BaseModel):
    count: int
    errors: int
    mean_ms: float
    p50_ms: float
    p95_ms: float
    max_ms: float


class MetricsResponse(BaseModel):
    endpoints: dict[str, EndpointMetrics]
    cost_usd: float


_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorBody, "description": "INVALID_ARGUMENT or a refusal code"},
    500: {"model": ErrorBody, "description": "INTERNAL_ERROR"},
    503: {"model": ErrorBody, "description": "UNAVAILABLE"},
}


# ---- metrics --------------------------------------------------------------------------------


def _percentile(sorted_ms: list[float], q: float) -> float:
    """Nearest-rank percentile of a sorted list."""
    return sorted_ms[max(0, math.ceil(q * len(sorted_ms)) - 1)]


class ApiMetrics:
    """The per-call log: kept in memory and, with a path, appended as JSONL. `cost_usd` is 0 until
    a model is behind /api/ask (A6 passes the call's cost to `record`)."""

    def __init__(self, path: Path | None):
        self.path = path
        self.calls: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def record(
        self, path: str, method: str, status: int, seconds: float, cost_usd: float = 0.0
    ) -> None:
        line = {
            "path": path,
            "method": method,
            "status": status,
            "duration_ms": round(seconds * 1000, 3),
            "cost_usd": cost_usd,
        }
        with self._lock:
            self.calls.append(line)
            if self.path is None:
                return
            try:
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(line) + "\n")
            except OSError:
                log.warning("cannot write the metrics file")  # never fail a call over this

    def summary(self) -> dict[str, Any]:
        with self._lock:
            calls = list(self.calls)
        endpoints: dict[str, Any] = {}
        for path in sorted({c["path"] for c in calls}):
            rows = [c for c in calls if c["path"] == path]
            ms = sorted(c["duration_ms"] for c in rows)
            endpoints[path] = {
                "count": len(rows),
                "errors": sum(1 for c in rows if c["status"] >= 400),
                "mean_ms": round(sum(ms) / len(ms), 3),
                "p50_ms": _percentile(ms, 0.50),
                "p95_ms": _percentile(ms, 0.95),
                "max_ms": ms[-1],
            }
        return {"endpoints": endpoints, "cost_usd": round(sum(c["cost_usd"] for c in calls), 6)}


# ---- errors ---------------------------------------------------------------------------------


class ApiFailure(Exception):  # noqa: N818 - a signal carrying a ToolError, not a fault
    def __init__(self, error: ToolError):
        super().__init__(error.message)
        self.error = error


def status_for(error: ToolError) -> int:
    """INVALID_ARGUMENT and the refusal codes are 422, UNAVAILABLE 503, INTERNAL_ERROR 500."""
    return {"UNAVAILABLE": 503, "INTERNAL_ERROR": 500}.get(str(error.code), 422)


def _error_response(error: ToolError, status: int | None = None) -> JSONResponse:
    return JSONResponse(error.model_dump(mode="json"), status_code=status or status_for(error))


def _request_error(exc: RequestValidationError) -> ToolError:
    """A request that does not match its model: the fields and what is wrong, never the values."""
    problems = sorted(
        {
            ".".join(sanitise(str(p), ECHO_LIMIT) for p in err["loc"] if p not in ("body", "query"))
            + f": {sanitise(err['msg'], 120)}"
            for err in exc.errors()
        }
    )
    return ToolError(
        code="INVALID_ARGUMENT",
        message="The request is not valid.",
        hint="Fix and call again. " + "; ".join(problems) + ". See /openapi.json.",
    )


def _clean_reason(payload: dict[str, Any]) -> dict[str, Any]:
    """A backend's `reason` can carry `ExceptionType: message` text, so it passes the same
    sanitiser as every error body: no local path and no traceback line reaches a client."""
    reason = payload.get("reason")
    if isinstance(reason, str):
        return {**payload, "reason": sanitise(reason)}
    return payload


def evidence_labels(payload: Any) -> list[str]:
    """The evidence labels found anywhere in `payload`, in the fixed order of the five."""
    found: set[str] = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            if isinstance(obj.get("evidence"), str):
                found.add(obj["evidence"])
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    walk(payload)
    return [e for e in _EVIDENCE_ORDER if e in found]


# ---- the races list -------------------------------------------------------------------------


class RaceList:
    """The races of `config/races` in the seasons in scope, each with its verdict, built on first
    use and kept (a snapshot is immutable)."""

    def __init__(self, config: ApiConfig, service: Service):
        self.config, self.service = config, service
        self._entries: list[RaceEntry] | None = None
        self._lock = threading.Lock()

    def _verdict(self, race_id: str) -> tuple[str, str | None]:
        root = self.config.server.data_root / race_id
        if not (root / "manifest.json").is_file() or not (root / "eligibility.json").is_file():
            refusal = self.service.catalogue_verdict(race_id)  # the one source Service.store reads
            if refusal is None:
                return "INSUFFICIENT_DATA", _NO_TABLE
            code, raw_reasons = refusal
            reasons = [sanitise(r, 160) for r in raw_reasons]
            return code.value, "; ".join(reasons) or _DEFAULT_REASONS[code.value]
        try:
            code = self.service.store(race_id).eligibility
            raw = json.loads((root / "eligibility.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError):
            return "INSUFFICIENT_DATA", "The clean table for this race cannot be read."
        if code == "ok":
            return "ok", None
        reasons = [sanitise(str(r), 160) for r in raw.get("reasons") or []]
        if code not in _DEFAULT_REASONS:  # any other code is shown as the data failing
            return "INSUFFICIENT_DATA", "; ".join(reasons) or _DEFAULT_REASONS["INSUFFICIENT_DATA"]
        return code, "; ".join(reasons) or _DEFAULT_REASONS[code]

    def entries(self) -> list[RaceEntry]:
        with self._lock:
            if self._entries is None:
                seasons = set(self.service.strategy.era.seasons)
                try:  # the holdout is listed exactly when the freeze check passes (D48)
                    self.service.check_holdout(HOLDOUT_SEASON)
                except ToolFailure:
                    seasons -= {HOLDOUT_SEASON}
                rows: list[dict[str, Any]] = []
                for path in sorted(self.config.races_dir.glob("*.yaml")):
                    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                    rows += [r for r in doc.get("races", []) if int(r["year"]) in seasons]
                rows.sort(key=lambda r: (int(r["year"]), int(r.get("round", 0))))
                out = []
                for r in rows:
                    code, reason = self._verdict(r["race_id"])
                    refused = code != "ok"
                    out.append(
                        RaceEntry(
                            race_id=r["race_id"],
                            season=int(r["year"]),
                            name=str(r.get("event_name", r["race_id"])),
                            eligibility=code,  # type: ignore[arg-type]
                            reason=reason,
                            refusal_code=code if refused else None,  # type: ignore[arg-type]
                            note=REFUSAL_NOTE if refused else None,
                            openable=not refused,
                        )
                    )
                self._entries = out
            return self._entries


# ---- the app --------------------------------------------------------------------------------

AskHandler = Callable[[Any, AskRequest], dict[str, Any]]

LLM_ENV = ("PARC_LLM_BASE_URL", "PARC_LLM_MODEL")  # either one names a model endpoint (A6)
MCP_LLM_FACTORY = "parc.agent.llm:make_llm"  # the model the rules tool's tool server uses


def env_ask_handler(environ: Mapping[str, str] | None = None) -> AskHandler | None:
    """The agent behind `/api/ask`, when a model endpoint is configured: PARC_LLM_BASE_URL or
    PARC_LLM_MODEL set (the sealed stack sets both). It is lazy: building it starts nothing, and the
    tool server (a subprocess of `python -m parc.mcp.server`, which inherits every PARC_* variable)
    and the model client are created on the first question. With neither variable it returns None
    and `/api/ask` answers a structured `UNAVAILABLE`. Importing this module never calls a model."""
    env = os.environ if environ is None else environ
    if not any(env.get(name) for name in LLM_ENV):
        return None
    from parc.agent.ask import build_ask_handler
    from parc.agent.llm import (
        McpToolClient,
        load_api_key,
        load_models_config,
        make_llm,
        resolve_model,
    )

    # An `api` model (config/models.yaml) needs its key from the git-ignored .env. Without it the
    # endpoint answers UNAVAILABLE, as it does with no model at all. Only the key's presence is logged.
    _, spec = resolve_model(load_models_config(env=env), None, env)
    if spec.kind == "api" and not load_api_key():
        log.warning(
            "the api model needs OPENAI_API_KEY (environment or .env); /api/ask is unavailable"
        )
        return None

    return build_ask_handler(
        tools=lambda: McpToolClient(["--llm-factory", MCP_LLM_FACTORY]),
        llm=make_llm,
    )


class _AskService:
    """What the ask handler sees of the service: `store` is taken under the API's lock, everything
    else is the service itself. The handler runs outside the lock, so a question that waits for the
    model (seconds on a CPU) never blocks the other endpoints."""

    def __init__(self, service: Service, store: Callable[[str], Any]):
        self._service = service
        self.store = store

    def __getattr__(self, name: str) -> Any:
        return getattr(self._service, name)


def create_app(
    config: ApiConfig | None = None, *, ask_handler: AskHandler | None = None
) -> FastAPI:
    """The API over `config`. Nothing is read until a request needs it.

    `ask_handler` is the one hook for A6: a function `(service, AskRequest) -> dict` that answers
    /api/ask. With none, /api/ask answers `status: "unavailable"`, `code: "UNAVAILABLE"`. The
    module's `app` passes `env_ask_handler()`; `create_app` itself never reads the environment for it.
    """
    config = config or ApiConfig()
    service = Service(config.server)
    races = RaceList(config, service)
    metrics = ApiMetrics(config.metrics_path)
    # One lock serialises every call that can build service state (stores, quality reports, the
    # backend and its fit caches are built lazily and are not shown to be thread-safe), so misses
    # and the other endpoints queue behind it. A race_state cache hit takes only `cache_lock`.
    lock = threading.RLock()
    cache_lock = threading.Lock()
    # Finished race_state payloads, keyed by every argument that shapes the output. A key holds the
    # cut, so a value is only ever served for the cut it was computed at (invariant 3); nothing
    # cut-dependent is shared between keys. Snapshots are immutable, so entries never go stale. A
    # hit exists only for a race that passed `Service.store` (the holdout check) when it was built.
    state_cache: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
    # Finished position_samples payloads (D69), keyed by race and cut alone (nothing else shapes
    # them); the same rules as state_cache.
    positions_cache: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()

    def state_key(race_id: str, cut_lap: int) -> tuple[Any, ...]:
        return (
            race_id,
            cut_lap,
            service.strategy.weekend_prior != "off",
            repr(service.strategy.weekend_params.long_runs),
        )

    def cache_get(
        key: tuple[Any, ...], cache: OrderedDict[tuple[Any, ...], dict[str, Any]] = state_cache
    ) -> dict[str, Any] | None:
        with cache_lock:
            hit = cache.get(key)
            if hit is None:
                return None
            cache.move_to_end(key)
            return copy.deepcopy(hit)

    def cached(
        cache: OrderedDict[tuple[Any, ...], dict[str, Any]],
        fn: Callable[..., dict[str, Any]],
        race_id: str,
        cut_lap: int,
        key: tuple[Any, ...],
    ) -> dict[str, Any]:
        """A miss, under the lock: another request may have filled the key while this one waited."""
        hit = cache_get(key, cache)
        if hit is not None:
            return hit
        payload = fn(service, race_id, cut_lap)  # errors are never cached
        with cache_lock:
            cache[key] = copy.deepcopy(payload)
            while len(cache) > STATE_CACHE_SIZE:
                cache.popitem(last=False)
        return payload

    def cached_race_state(race_id: str, cut_lap: int, key: tuple[Any, ...]) -> dict[str, Any]:
        return cached(state_cache, tools.get_race_state, race_id, cut_lap, key)

    def cached_positions(race_id: str, cut_lap: int, key: tuple[Any, ...]) -> dict[str, Any]:
        return cached(positions_cache, tools.get_position_samples, race_id, cut_lap, key)

    app = FastAPI(
        title="Parc Ferme Pit Wall Replay API",
        description="Race strategy at a knowledge cut. Every read takes a cut; every figure "
        "carries its evidence label; the simulator makes the numbers, the agents explain them.",
        version="1",
    )
    app.state.state_cache = state_cache
    app.state.positions_cache = positions_cache
    app.state.lock = lock

    def guarded(name: str, fn: Callable[..., Any], *args: Any) -> Any:
        """`fn` as it is; any exception becomes an `ApiFailure` with a structured body."""
        try:
            return fn(*args)
        except Exception as exc:  # noqa: BLE001 - every failure is a structured error
            error = to_tool_error(exc, name)
            if error.code == "INTERNAL_ERROR":
                log.exception("endpoint %s failed unexpectedly", name)
            raise ApiFailure(error) from exc

    def call(name: str, fn: Callable[..., Any], *args: Any) -> Any:
        """`guarded`, under the lock."""
        with lock:
            return guarded(name, fn, *args)

    def backend_name(payload: dict[str, Any]) -> str:
        name = payload.get("backend_name")
        return (
            name
            if isinstance(name, str)
            else guarded("backend_name", lambda: service.strategy.backend)  # no lock: a read
        )

    def wrap(payload: dict[str, Any], race_id: str, cut_lap: int) -> dict[str, Any]:
        return {
            **payload,
            "race_id": race_id,
            "cut_lap": cut_lap,
            "backend_name": backend_name(payload),
            "evidence_labels": evidence_labels(payload),
        }

    # -- handlers

    @app.exception_handler(ApiFailure)
    async def _failure(_: Request, exc: ApiFailure) -> JSONResponse:
        return _error_response(exc.error)

    @app.exception_handler(RequestValidationError)
    async def _bad_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(_request_error(exc), 422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        error = ToolError(
            code="INVALID_ARGUMENT",
            message="There is no such endpoint or method."
            if exc.status_code in (404, 405)
            else "The request cannot be answered.",
            hint="See /openapi.json for the endpoints.",
        )
        return _error_response(error, exc.status_code)

    @app.middleware("http")
    async def _meter(request: Request, call_next: Callable[..., Any]) -> Any:
        start, status = time.perf_counter(), 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", None) or "unmatched"
            if path != "/metrics":
                cost = float(getattr(request.state, "cost_usd", 0.0) or 0.0)  # set by /api/ask
                metrics.record(
                    path, request.method, status, time.perf_counter() - start, cost_usd=cost
                )

    app.add_middleware(  # added last, so outermost: a preflight never reaches the meter
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_methods=[m.value for m in (HTTPMethod.GET, HTTPMethod.POST, HTTPMethod.OPTIONS)],
        allow_headers=["Content-Type"],
    )

    # -- endpoints

    @app.get("/api/races", response_model=list[RaceEntry], responses=_ERRORS)
    def list_races() -> list[RaceEntry]:
        return call("list_races", races.entries)

    @app.get("/api/race/state", response_model=RaceStateResponse, responses=_ERRORS)
    def race_state(
        race_id: Annotated[str, Query(description="Race id, as listed by /api/races")],
        cut_lap: Annotated[int, Query(description="Last lap visible; 0 is before the start")],
    ) -> dict[str, Any]:
        key = guarded("get_race_state", state_key, race_id, cut_lap)
        payload = guarded("get_race_state", cache_get, key)  # a hit never waits for the lock
        if payload is None:
            payload = call("get_race_state", cached_race_state, race_id, cut_lap, key)
        return wrap(payload, race_id, cut_lap)

    @app.get("/api/race/positions", response_model=PositionSamplesResponse, responses=_ERRORS)
    def race_positions(
        race_id: Annotated[str, Query(description="Race id, as listed by /api/races")],
        cut_lap: Annotated[
            int, Query(description="Lap N: samples from the end of lap N-1 to the end of lap N")
        ],
    ) -> dict[str, Any]:
        key = (race_id, cut_lap)
        payload = guarded("get_position_samples", cache_get, key, positions_cache)
        if payload is None:
            payload = call("get_position_samples", cached_positions, race_id, cut_lap, key)
        return wrap(payload, race_id, cut_lap)

    @app.post("/api/race/compare", response_model=CompareResponse, responses=_ERRORS)
    def compare(req: CompareRequest) -> dict[str, Any]:
        payload = call("compare_laps", tools.compare_laps, service, req.race_id, req.selections)

        def cut() -> int:
            from parc.mcp import views  # the D68 cut, as the tool computed it

            total = service.store(req.race_id).total_laps
            return views.compare_cut_lap([s.lap for s in req.selections], total)

        return wrap(payload, req.race_id, call("compare_laps", cut))

    @app.post("/api/what-if", response_model=StrategyResponse, responses=_ERRORS)
    def what_if(req: WhatIfRequest) -> dict[str, Any]:
        payload = call(
            "run_what_if",
            tools.run_what_if,
            service,
            req.race_id,
            req.driver,
            req.cut_lap,
            req.alt_pit_lap,
            req.alt_compound,
            req.alt_stops,
            req.n_runs,
        )
        return wrap(_clean_reason(payload), req.race_id, req.cut_lap)

    @app.post("/api/decision-audit", response_model=DecisionAuditResponse, responses=_ERRORS)
    def decision_audit(req: DecisionAuditRequest) -> dict[str, Any]:
        payload = call(
            "evaluate_decision",
            tools.evaluate_decision,
            service,
            req.race_id,
            req.driver,
            req.decision_lap,
            req.view_lap,
        )
        # With no view_lap the backend reads at decision_lap (and answers "unavailable: scrub to
        # at least decision lap + 2"), so that is the cut shown.
        cut = req.view_lap if req.view_lap is not None else req.decision_lap
        payload = {
            **_clean_reason(payload),
            "race_rules": race_rules(req.race_id),
            "audit_rule": audit_rule(req.race_id),
            "ex_ante_judgement": ex_ante_judgement(payload, config.server.strategy_config),
        }
        return wrap(payload, req.race_id, cut)

    @app.post("/api/ask", response_model=AskResponse, responses=_ERRORS)
    def ask(req: AskRequest, request: Request) -> dict[str, Any]:
        call("ask", service.store, req.race_id)  # the race is checked before anything answers
        if ask_handler is None:  # no model endpoint is configured: no agent
            error = unavailable(
                "The agent is not available: no language model is configured.",
                "Use the what-if and decision-audit panels, or ask the person running the stack "
                "to set PARC_LLM_BASE_URL and PARC_LLM_MODEL.",
            ).error
            body = {
                "status": "unavailable",
                "code": "UNAVAILABLE",
                "reason": error.message,
                "hint": error.hint,
            }
        else:
            view = _AskService(service, lambda rid: call("ask", service.store, rid))
            body = guarded("ask", ask_handler, view, req)  # not under the lock: it waits on a model
            request.state.cost_usd = float(body.get("cost_usd") or 0.0)  # into /metrics
            if not body.get("backend_name"):  # a tool that names none: the backend in use
                body = {**body, "backend_name": backend_name(body)}
        return {
            **body,
            "race_id": req.race_id,
            "cut_lap": req.cut_lap,
            "evidence_labels": evidence_labels(body),
        }

    @app.get("/health", response_model=HealthResponse)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics", response_model=MetricsResponse)
    def get_metrics() -> dict[str, Any]:
        return metrics.summary()

    return app


app = create_app(ask_handler=env_ask_handler())
