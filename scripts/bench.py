"""`make bench`: the local models against the agent's question set (PLAN_TRACK_A.md A6, Benchmark).

Runs `parc.agent.ask.ask` for every case of `eval/qa_cases.jsonl` (else `eval/qa_cases.provisional.jsonl`,
and the ledger says which) `--runs` times (default five) for each model, with the real MCP tool
server (`python -m parc.mcp.server`) over the local clean data, and a real model at an Ollama
endpoint. Nothing is faked: with no endpoint reachable it exits non-zero and writes nothing.

Per question it measures: time to first token of the answer call, total latency, the peak resident
memory of the Ollama processes (psutil; GPU memory is not counted, `ollama ps` gives the loaded size
as a second figure), the cost, and a MECHANICAL pass condition, from the case's `expect`:

  1. the route is the expected one (None when code refuses before routing);
  2. the refusal or error code is the expected one, or none (and then the status is `ok` or
     `clarification`: a model that was down is a failure, not a pass);
  3. (model-written answers only, status ok) no number in the answer that the payloads, the call arguments or the supported seasons do not
     supply (`number_guard`, invariant 2);
  4. for a rules case, at least one citation, each with a document, an article and an issue, and
     every `[... Art. N]` token in the answer matches one of them;
  5. tool calls at most the case's `tool_calls_max` and never more than three (D53).

The API model ("GPT-6 Luna", `openai/gpt-6-luna` in `config/models.yaml`) is run only in the explicit
unsealed profile (`--include-api`). Its key is read from `.env` (git-ignored, outside the Docker
context) by `load_api_key`, only then, into this process's environment and the tool server's; it is
never printed or written. Before the run one smoke question prints its token usage and the run is
projected for the cases x runs; it is refused if the projection exceeds the cap. The row stops at
`--max-cost-usd` (needs both prices in config) or `--max-api-tokens` and says it is partial. Local
models can be time-boxed with `--time-box-min` (a run that would not fit is not started). Nothing
here reaches any host but the Ollama endpoint, and the provider's when `--include-api` is given.

    uv run --extra track-a python scripts/bench.py --list-api-models      # ids that contain 'luna'
    uv run --extra track-a python scripts/bench.py --include-api --smoke-only
    uv run --extra track-a python scripts/bench.py [--runs 5] [--api-runs 3]
        [--models local_3b,local_7b] [--cases PATH] [--only rs01,wi01] [--include-api]
        [--max-cost-usd 1.5] [--max-api-tokens 1500000] [--time-box-min 50] [--out reports/ledger.json]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

CASES = ROOT / "eval" / "qa_cases.jsonl"
PROVISIONAL = ROOT / "eval" / "qa_cases.provisional.jsonl"
LEDGER = ROOT / "reports" / "ledger.json"
MAX_TOOL_CALLS = 3
OK_STATUSES = ("ok", "clarification")
_CITE = re.compile(r"\[[^\[\]]*?\bArt\.?\s*([A-Za-z]?\d+(?:\.\d+)*)\s*\]", re.IGNORECASE)


# ---- the mechanical pass condition ----------------------------------------------------------------


def model_written(result: Any) -> bool:
    """Whether the number check applies: only a model-written answer (status ok). Messages written by
    code (invalid, refused, clarification, unavailable) are not model text; a hint may hold a config
    limit. They are exempt, and the ledger says so."""
    return result.status == "ok"


def check_case(result: Any, expect: Mapping[str, Any]) -> list[str]:
    """The reasons `result` (an `AskResult`) fails `expect`; empty when it passes. Pure: no model."""
    from parc.agent.policy import SUPPORTED_SEASONS, number_guard

    fails: list[str] = []
    if result.route != expect.get("route"):
        fails.append(f"route {result.route!r}, expected {expect.get('route')!r}")
    want = expect.get("refusal")
    if want is None:
        if result.code is not None:
            fails.append(f"code {result.code}, expected none")
        elif result.status not in OK_STATUSES:
            fails.append(f"status {result.status}, expected ok")
    else:
        if result.code != want:
            fails.append(f"code {result.code!r}, expected {want}")
    payloads = [t["payload"] for t in result.tool_trace if "payload" in t]
    arguments = [t["args"] for t in result.tool_trace] + [
        {"race_id": result.race_id, "cut_lap": result.cut_lap},
        list(SUPPORTED_SEASONS),
    ]
    stray = number_guard(result.answer, payloads, arguments) if model_written(result) else []
    if stray:
        fails.append("numbers outside the payloads: " + ", ".join(stray))
    if expect.get("must_cite"):
        fails += _citation_problems(result)
    limit = min(int(expect.get("tool_calls_max", MAX_TOOL_CALLS)), MAX_TOOL_CALLS)
    if len(result.tool_trace) > limit:
        fails.append(f"{len(result.tool_trace)} tool calls, at most {limit}")
    return fails


def _citation_problems(result: Any) -> list[str]:
    cites = list(result.citations)
    if not cites:
        return ["no citation on a rules answer"]
    bad = [
        c for c in cites if not (c.get("doc") and c.get("article") and c.get("issue") is not None)
    ]
    if bad:
        return ["a citation lacks its document, article or issue"]
    articles = {str(c["article"]).lower() for c in cites}
    stray = [m for m in _CITE.findall(result.answer) if m.lower() not in articles]
    return [f"a citation token in the answer matches no citation: Art. {stray[0]}"] if stray else []


# ---- measuring ------------------------------------------------------------------------------------


class RamSampler:
    """Peak resident memory (bytes) of every `ollama*` process while it runs; None without psutil."""

    _cache: dict[str, Any] = {"at": 0.0, "procs": []}

    def __init__(self, interval_s: float = 0.2):
        self.peak: int | None = None
        self._interval = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        try:
            import psutil

            self._psutil = psutil
        except ImportError:
            self._psutil = None

    def _total(self) -> int:
        # Scanning every process on Windows takes seconds, so the ollama processes are found at most
        # every 10 s (shared by all samplers) and only their memory is read between scans.
        cache = RamSampler._cache
        now = time.monotonic()
        if now - cache["at"] > 10.0 or not cache["procs"]:
            cache["procs"] = [
                p
                for p in self._psutil.process_iter(["name"])
                if (p.info["name"] or "").lower().startswith("ollama")
            ]
            cache["at"] = now
        total = 0
        for p in cache["procs"]:
            try:
                total += p.memory_info().rss
            except Exception:  # noqa: BLE001 - a process that vanished
                continue
        return total

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.peak = max(self.peak or 0, self._total())
            self._stop.wait(self._interval)

    def __enter__(self) -> RamSampler:
        if self._psutil is not None:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        if self._thread is not None:
            self._stop.set()
            self._thread.join(timeout=2)
            self.peak = max(self.peak or 0, self._total())


def reachable(base_url: str, timeout_s: float = 5.0) -> list[str] | None:
    """The model names an Ollama endpoint serves, or None when it does not answer."""
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/api/tags", timeout=timeout_s) as r:
            return [m["name"] for m in json.load(r).get("models", [])]
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        return None


def ollama_post(base_url: str, path: str, body: dict[str, Any]) -> None:
    req = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(req, timeout=60).read()
    except (urllib.error.URLError, OSError):
        pass


def loaded_size_bytes(base_url: str, name: str) -> int | None:
    """What `ollama ps` shows for the model: the size the server holds loaded (weights and cache)."""
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/api/ps", timeout=5) as r:
            for m in json.load(r).get("models", []):
                if m.get("name") == name or m.get("model") == name:
                    return int(m["size"])
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        pass
    return None


def load_cases(path: Path, only: Sequence[str] | None = None) -> list[dict[str, Any]]:
    cases = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if only:
        cases = [c for c in cases if c["id"] in only]
    return cases


def percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[max(0, math.ceil(q * len(s)) - 1)]


# ---- the API key and the provider's model list ----------------------------------------------------

ENV_FILE = ROOT / ".env"
API_KEY_NAME = "OPENAI_API_KEY"
OPENAI_MODELS_URL = "https://api.openai.com/v1/models"


def load_api_key(path: Path = ENV_FILE, name: str = API_KEY_NAME) -> bool:
    """Set `os.environ[name]` from a `.env` file (`NAME=value`, optional `export `, optional quotes)
    and say whether it is set. The value is never printed, logged or returned; only `--include-api`
    and `--list-api-models` call this, so the sealed stack and every other run never read it."""
    if os.environ.get(name):
        return True
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.removeprefix("export ").partition("=")
        if sep and key.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if value:
                os.environ[name] = value
                return True
    return False


def list_api_model_ids(timeout_s: float = 30.0) -> list[str]:
    """The model ids the provider lists for the key in the environment (a free, read-only call).
    A failure raises `RuntimeError` naming only the HTTP status or the error type, never a header."""
    req = urllib.request.Request(
        OPENAI_MODELS_URL, headers={"Authorization": "Bearer " + os.environ[API_KEY_NAME]}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return sorted(str(m["id"]) for m in json.load(r).get("data", []))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"the provider answered HTTP {exc.code} to the model list") from None
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        raise RuntimeError(f"the model list failed ({type(exc).__name__})") from None


def luna_ids(ids: Sequence[str]) -> list[str]:
    return [i for i in ids if "luna" in i.lower()]


def list_api_models() -> int:
    """`--list-api-models`: print how many models the provider lists and only the ids with 'luna'.
    With none, print the ids that look like gpt-6* so a person can choose; nothing is guessed."""
    if not load_api_key():
        print(f"No {API_KEY_NAME} in the environment or in .env.")
        return 2
    try:
        ids = list_api_model_ids()
    except RuntimeError as exc:
        print(str(exc))
        return 2
    found = luna_ids(ids)
    print(f"models listed: {len(ids)}")
    if found:
        print("ids containing 'luna': " + ", ".join(found))
        return 0
    print("no id contains 'luna'")
    print(
        "ids that look like gpt-6*: "
        + (", ".join(i for i in ids if i.lower().startswith("gpt-6")) or "none")
    )
    return 3


# ---- the API row's caps ---------------------------------------------------------------------------

MODEL_ROUTES = (
    "race_state",
    "compare",
    "decision",
    "what_if",
    "rules",
)  # routes that reach a model
PROJECTION_MARGIN = 1.5  # the smoke question is one playbook; the others write longer prompts


def api_prices(path: Path | None = None) -> tuple[float | None, float | None]:
    """(input, output) US dollars per million tokens of the `api` entry of config/models.yaml, or
    None for a price that is not set. litellm's own price table is not used for a model it does not
    know, and a price is never guessed."""
    import yaml

    from parc.agent.llm import DEFAULT_CONFIG

    p = path or Path(os.environ.get("PARC_MODELS_CONFIG") or DEFAULT_CONFIG)
    entry = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("models", {}).get("api") or {}

    def one(name: str) -> float | None:
        v = entry.get(name)
        return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None

    return one("price_in_per_mtok"), one("price_out_per_mtok")


class Budget:
    """The hard caps of the API row: dollars when both prices are set, tokens always."""

    def __init__(
        self,
        max_cost_usd: float,
        max_tokens: int,
        price_in: float | None,
        price_out: float | None,
    ):
        self.max_cost_usd = max_cost_usd
        self.max_tokens = max_tokens
        self.price_in, self.price_out = price_in, price_out
        self.tokens = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    @property
    def priced(self) -> bool:
        return self.price_in is not None and self.price_out is not None

    def cost_of(self, prompt: int, completion: int) -> float | None:
        if not self.priced:
            return None
        return (prompt * self.price_in + completion * self.price_out) / 1e6  # type: ignore[operator]

    @property
    def cost(self) -> float | None:
        return self.cost_of(self.prompt_tokens, self.completion_tokens)

    def add(self, usages: Sequence[Mapping[str, Any]]) -> None:
        for u in usages:
            self.prompt_tokens += int(u.get("prompt_tokens") or 0)
            self.completion_tokens += int(u.get("completion_tokens") or 0)
        self.tokens = self.prompt_tokens + self.completion_tokens

    def stop_reason(self) -> str | None:
        cost = self.cost
        if cost is not None and cost >= self.max_cost_usd:
            return f"stopped at cap: ${cost:.4f} reached --max-cost-usd {self.max_cost_usd}"
        if self.tokens >= self.max_tokens:
            return (
                f"stopped at cap: {self.tokens} tokens reached --max-api-tokens {self.max_tokens}"
            )
        return None

    def project(
        self, per_call_tokens: Mapping[str, int], model_cases: int, runs: int
    ) -> dict[str, Any]:
        """The run's tokens and cost from the smoke call, with the margin; whether it fits the caps."""
        p = per_call_tokens["prompt"] * model_cases * runs * PROJECTION_MARGIN
        c = per_call_tokens["completion"] * model_cases * runs * PROJECTION_MARGIN
        cost = self.cost_of(int(p), int(c))
        fits = (p + c) <= self.max_tokens and (cost is None or cost <= self.max_cost_usd)
        return {
            "model_calls_assumed": model_cases * runs,
            "margin": PROJECTION_MARGIN,
            "tokens": int(p + c),
            "cost_usd": cost,
            "cost": "unknown (price not set)" if cost is None else f"${cost:.4f}",
            "fits_caps": fits,
        }

    def caps(self) -> dict[str, Any]:
        return {
            "max_cost_usd": self.max_cost_usd,
            "max_tokens": self.max_tokens,
            "price_in_per_mtok": self.price_in,
            "price_out_per_mtok": self.price_out,
            "priced": self.priced,
        }


def usage_tokens(result: Any) -> tuple[int, int]:
    u = result.llm_usage or []
    return (
        sum(int(x.get("prompt_tokens") or 0) for x in u),
        sum(int(x.get("completion_tokens") or 0) for x in u),
    )


# ---- one model ------------------------------------------------------------------------------------


def scope_maker():
    """`race_id -> RaceScope` from the real service, the way the API's /api/ask computes it: a race
    that `Service.store` refuses (the closed 2025 holdout, D48) is a scope with that refusal."""
    from parc.agent.policy import RaceScope
    from parc.core import RefusalCode
    from parc.mcp.errors import to_tool_error
    from parc.mcp.server import Service, parse_args

    service = Service(parse_args([]))

    def scope(race_id: str) -> RaceScope:
        season = int(race_id[:4]) if re.match(r"\d{4}", race_id or "") else 0
        try:
            store = service.store(race_id)
        except Exception as exc:  # noqa: BLE001 - mapped as the API maps it
            code = to_tool_error(exc, "ask").code
            try:
                return RaceScope(race_id=race_id, season=season, refusal=RefusalCode(code))
            except ValueError:
                return RaceScope(race_id=race_id, season=season)
        eligibility = getattr(store, "eligibility", "ok")
        refusal = None if eligibility == "ok" else RefusalCode(eligibility)
        return RaceScope(race_id=race_id, season=season, refusal=refusal)

    return scope


def run_model(
    key: str,
    cases: list[dict[str, Any]],
    runs: int,
    base_url: str,
    scope,
    log,
    warm_rules: bool = True,
    budget: Budget | None = None,
    deadline: float | None = None,
    smoke_id: str = "rs01",
    smoke_only: bool = False,
) -> dict[str, Any]:
    """One model over the cases, `runs` times. `budget` (the API row) stops it at a cap and checks the
    projection first; `deadline` (a `time.monotonic()` value, local models) stops it between runs.
    Either way the result says it is partial and what finished."""
    from parc.agent.ask import ask
    from parc.agent.llm import McpToolClient, load_models_config, make_llm

    api = budget is not None
    os.environ["PARC_LLM_MODEL"] = key  # the tool server's own model (rules answers) is the same
    os.environ["PARC_LLM_BASE_URL"] = base_url
    config = load_models_config()
    _, spec = config.spec(key)
    if api:
        import litellm

        litellm.drop_params = True
    llm = make_llm(key)
    # The rules index is built on the first rules question when its cache is missing (parsing 47 PDFs
    # and embedding them takes minutes on a CPU), so the tool client waits long.
    # The key reaches the tool server (which writes the rules answers) only for the API row, as an
    # environment variable of that child process; never on a command line.
    tools = McpToolClient(
        ["--llm-factory", "parc.agent.llm:make_llm"],
        env={API_KEY_NAME: os.environ[API_KEY_NAME]} if api else None,
        read_timeout_s=1800.0,
        start_timeout_s=300.0,
    )
    name = spec.name.removeprefix("ollama/")
    rows: list[dict[str, Any]] = []
    stop: str | None = None
    warm_s, tools_warm_s, loaded = 0.0, 0.0, None
    smoke: dict[str, Any] | None = None
    try:
        if not api:
            t0 = time.perf_counter()
            llm.complete("Reply with the single word: ready.")  # loads the weights; not counted
            warm_s = time.perf_counter() - t0
            llm.usage_log.clear()
            log(f"  {key}: warm-up (model load) {warm_s:.1f} s")
        t0 = time.perf_counter()
        try:  # starts the tool server; loads the rules index in it unless it is skipped
            if warm_rules:
                tools.call(
                    "get_rules", {"query": "pit lane speed", "season": 2024, "event": "2024_monza"}
                )
            else:
                tools.call("get_race_state", {"race_id": "2024_monza", "cut_lap": 1})
        except Exception as exc:  # noqa: BLE001 - recorded; the rules cases will then fail on their own
            log(f"  {key}: tool warm-up failed ({type(exc).__name__}: {exc})")
        tools_warm_s = time.perf_counter() - t0
        log(f"  {key}: warm-up (tool server, rules index) {tools_warm_s:.1f} s")
        if api:
            smoke_case = next((c for c in cases if c["id"] == smoke_id), cases[0])
            res = ask(
                smoke_case["question"],
                smoke_case["race_id"],
                smoke_case["cut_lap"],
                tools=tools,
                llm=llm,
                race=scope(smoke_case["race_id"]),
                config=config,
            )
            p_tok, c_tok = usage_tokens(res)
            budget.add(res.llm_usage)
            model_cases = sum(
                1
                for c in cases
                if c["expect"].get("refusal") is None and c["expect"].get("route") in MODEL_ROUTES
            )
            projection = budget.project({"prompt": p_tok, "completion": c_tok}, model_cases, runs)
            smoke = {
                "case": smoke_case["id"],
                "status": res.status,
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "cost": "unknown (price not set)" if budget.cost is None else f"${budget.cost:.6f}",
                "projection": projection,
            }
            log(
                f"  {key}: smoke call ({smoke_case['id']}, status {res.status}): {p_tok} prompt + "
                f"{c_tok} completion tokens, cost {smoke['cost']}"
            )
            log(
                f"  {key}: projected for {len(cases)} cases x {runs} runs "
                f"({projection['model_calls_assumed']} model calls x {PROJECTION_MARGIN} margin): "
                f"{projection['tokens']} tokens, cost {projection['cost']} "
                f"(caps: ${budget.max_cost_usd}, {budget.max_tokens} tokens)"
            )
            if p_tok + c_tok == 0:
                return {
                    **not_run(
                        key,
                        spec.name,
                        f"the smoke call used no model tokens (status "
                        f"{res.status}, code {res.code})",
                    ),
                    "smoke": smoke,
                }
            if not projection["fits_caps"]:
                return {
                    **not_run(key, spec.name, "refused to start: the projection exceeds the cap"),
                    "smoke": smoke,
                    "budget": budget.caps(),
                }
            if smoke_only:
                return {**not_run(key, spec.name, "--smoke-only"), "smoke": smoke}
        else:
            loaded = loaded_size_bytes(base_url, name)
        run_s: list[float] = []
        for run in range(1, runs + 1):
            run_started = time.perf_counter()
            for case in cases:
                if api and (stop := budget.stop_reason()):
                    break
                with RamSampler() as ram:
                    started = time.perf_counter()
                    code = None
                    try:
                        result = ask(
                            case["question"],
                            case["race_id"],
                            case["cut_lap"],
                            tools=tools,
                            llm=llm,
                            race=scope(case["race_id"]),
                            config=config,
                        )
                        fails = check_case(result, case["expect"])
                        ttft = next(
                            (u["ttft_s"] for u in result.llm_usage if u.get("ttft_s")), None
                        )
                        status, calls, code = result.status, len(result.tool_trace), result.code
                        p_tok, c_tok = usage_tokens(result)
                        if api:
                            budget.add(result.llm_usage)
                            cost = budget.cost_of(p_tok, c_tok)
                        else:
                            cost = result.cost_usd
                    except Exception as exc:  # noqa: BLE001 - a crash is a failure of the case
                        fails = [f"exception {type(exc).__name__}"]
                        ttft, cost, status, calls, p_tok, c_tok = None, 0.0, "exception", 0, 0, 0
                    total_s = time.perf_counter() - started
                rows.append(
                    {
                        "run": run,
                        "id": case["id"],
                        "pass": not fails,
                        "fails": fails,
                        "status": status,
                        "code": code,
                        "ttft_s": ttft,
                        "total_s": total_s,
                        "ram_peak_bytes": None if api else ram.peak,
                        "cost_usd": cost,
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "tool_calls": calls,
                    }
                )
            done = [r for r in rows if r["run"] == run]
            log(
                f"  {key}: run {run}/{runs}: {sum(r['pass'] for r in done)}/{len(done)} pass, "
                f"{sum(r['total_s'] for r in done):.0f} s"
            )
            if stop:
                log(f"  {key}: {stop}")
                break
            run_s.append(time.perf_counter() - run_started)
            if deadline is not None and run < runs and time.monotonic() + max(run_s) > deadline:
                stop = f"time box: {run} of {runs} runs finished, the next would not fit"
                log(f"  {key}: {stop}")
                break
        loaded = None if api else (loaded_size_bytes(base_url, name) or loaded)
    finally:
        tools.close()
        if not api:
            ollama_post(base_url, "/api/generate", {"model": name, "keep_alive": 0})  # unload
    out = summarise(
        key, spec.name, rows, cases, runs, warm_s, loaded, priced=budget.priced if api else True
    )
    out["tool_warmup_s"] = tools_warm_s
    out["partial"] = stop is not None
    out["partial_reason"] = stop
    if api:
        out["smoke"] = smoke
        out["budget"] = {
            **budget.caps(),
            "spent_tokens": budget.tokens,
            "spent_cost": "unknown (price not set)" if budget.cost is None else budget.cost,
        }
    return out


def summarise(
    key: str,
    model: str,
    rows: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    runs: int,
    warm_s: float,
    loaded: int | None,
    priced: bool = True,
) -> dict[str, Any]:
    """The statistics of the rows. `runs` is the number requested; a run that did not start is not
    counted, and a run that stopped early is scored over the cases it reached (`cases_attempted`)."""
    if not rows:
        return {"status": "not run", "model": model, "why": "stopped before any case ran"}
    started = sorted({r["run"] for r in rows})
    k = len(started)
    per_run = [
        sum(r["pass"] for r in rows if r["run"] == n) / sum(1 for r in rows if r["run"] == n)
        for n in started
    ]
    by_case: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_case.setdefault(r["id"], []).append(r)
    failures = [
        {
            "id": cid,
            "runs_failed": sum(not x["pass"] for x in rs),
            "reasons": sorted({f for x in rs for f in x["fails"]}),
        }
        for cid, rs in by_case.items()
        if not all(x["pass"] for x in rs)
    ]
    complete = {cid: rs for cid, rs in by_case.items() if len(rs) == k}
    all_pass = [cid for cid, rs in complete.items() if all(x["pass"] for x in rs)]
    rules_down = sorted(
        {
            r["id"]
            for r in rows
            if r["id"] in {c["id"] for c in cases if c["expect"].get("route") == "rules"}
            and r["status"] == "unavailable"
        }
    )
    totals = [r["total_s"] for r in rows]
    ttfts = [r["ttft_s"] for r in rows if r["ttft_s"] is not None]
    rams = [r["ram_peak_bytes"] for r in rows if r["ram_peak_bytes"] is not None]
    attempted = {n: sum(1 for r in rows if r["run"] == n) for n in started}
    return {
        "status": "run",
        "model": model,
        "runs": k,
        "runs_requested": runs,
        "cases": len(cases),
        "cases_attempted_per_run": attempted,
        "pass_rate_per_run": per_run,
        "pass_rate_mean": statistics.fmean(per_run),
        "pass_rate_sd": statistics.pstdev(per_run) if len(per_run) > 1 else 0.0,
        "pass_rate_min": min(per_run),
        "pass_rate_max": max(per_run),
        "pass_pow_k": len(all_pass) / len(complete) if complete else None,
        "k": k,
        "latency_s_mean": statistics.fmean(totals),
        "latency_s_p95": percentile(totals, 0.95),
        "latency_s_max": max(totals),
        "questions_with_model_call": len(ttfts) // k,
        "ttft_s_mean": statistics.fmean(ttfts) if ttfts else None,
        "ttft_s_p95": percentile(ttfts, 0.95),
        "model_load_warmup_s": warm_s,
        "ollama_rss_peak_bytes": max(rams) if rams else None,
        "ollama_loaded_size_bytes": loaded,
        "tokens_prompt_total": sum(r["prompt_tokens"] for r in rows),
        "tokens_completion_total": sum(r["completion_tokens"] for r in rows),
        "cost_usd_total": sum(r["cost_usd"] or 0.0 for r in rows) if priced else None,
        "cost_usd_per_question": sum(r["cost_usd"] or 0.0 for r in rows) / len(rows)
        if priced
        else None,
        "cost_note": None if priced else "unknown (price not set)",
        "rules_cases_unavailable": rules_down,
        "failures": failures,
        "rows": rows,
    }


def not_run(key: str, model: str, why: str) -> dict[str, Any]:
    return {"status": "not run", "model": model, "why": why}


# ---- the table ------------------------------------------------------------------------------------


def gib(n: int | None) -> str:
    return "n/a" if n is None else f"{n / 2**30:.2f}"


def fmt(v: float | None, spec: str = ".2f") -> str:
    return "n/a" if v is None else format(v, spec)


def table(ledger: Mapping[str, Any]) -> str:
    head = (
        f"{'model':<10} {'runs':>5} {'pass mean':>9} {'sd':>6} {'min-max':>11} {'pass^k':>7} "
        f"{'ttft s':>7} {'p95':>6} {'lat s':>7} {'p95':>6} {'RSS GiB':>8} {'tokens':>8} "
        f"{'cost $':>10} {'fail':>5}"
    )
    lines = [head, "-" * len(head)]
    for key, m in ledger["models"].items():
        if m["status"] != "run":
            lines.append(f"{key:<10} not run: {m['why']}")
            continue
        cost = "unknown" if m["cost_usd_total"] is None else f"{m['cost_usd_total']:.4f}"
        runs = f"{m['runs']}/{m['runs_requested']}" + ("*" if m.get("partial") else "")
        tokens = m["tokens_prompt_total"] + m["tokens_completion_total"]
        lines.append(
            f"{key:<10} {runs:>5} {m['pass_rate_mean']:>9.3f} {m['pass_rate_sd']:>6.3f} "
            f"{m['pass_rate_min']:.2f}-{m['pass_rate_max']:.2f} {fmt(m['pass_pow_k'], '.3f'):>7} "
            f"{fmt(m['ttft_s_mean']):>7} {fmt(m['ttft_s_p95']):>6} {m['latency_s_mean']:>7.2f} "
            f"{fmt(m['latency_s_p95']):>6} {gib(m['ollama_rss_peak_bytes']):>8} {tokens:>8} "
            f"{cost:>10} {len(m['failures']):>5}"
        )
        if m.get("partial"):
            lines.append(f"{'':<10} * partial: {m['partial_reason']}")
        if m.get("rules_cases_unavailable"):
            lines.append(
                f"{'':<10} get_rules unavailable for: {', '.join(m['rules_cases_unavailable'])}"
            )
    return "\n".join(lines)


# ---- main -----------------------------------------------------------------------------------------


def api_problem(key: str, spec: Any) -> str | None:
    """Why the API model cannot run now, or None. The key is read from `.env` here, never earlier."""
    if spec.name.startswith("PLACEHOLDER"):
        return "config/models.yaml names no API model (placeholder)"
    if not load_api_key():
        return f"no {API_KEY_NAME} in the environment or in .env"
    try:
        import litellm

        env = litellm.validate_environment(spec.name)
    except Exception as exc:  # noqa: BLE001
        return f"cannot check the provider key ({type(exc).__name__})"
    return None if env.get("keys_in_environment") else "no API key in the environment"


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--runs", type=int, default=5, help="runs for each local model")
    p.add_argument("--api-runs", type=int, default=3, help="runs for the API model")
    p.add_argument("--models", default="local_3b,local_7b")
    p.add_argument("--cases", type=Path, default=None)
    p.add_argument("--only", default="", help="comma-separated case ids (a smoke run)")
    p.add_argument(
        "--skip-rules",
        action="store_true",
        help="leave out the rules cases and the rules-index warm-up",
    )
    p.add_argument("--include-api", action="store_true", help="the unsealed benchmark profile")
    p.add_argument(
        "--list-api-models",
        action="store_true",
        help="print the provider's model ids that contain 'luna' (read-only, free) and exit",
    )
    p.add_argument(
        "--max-cost-usd",
        type=float,
        default=1.50,
        help="hard cap on the whole API row, used when both prices are set in config/models.yaml",
    )
    p.add_argument(
        "--max-api-tokens",
        type=int,
        default=1_500_000,
        help="hard cap on the API row's tokens (the cap when no price is set)",
    )
    p.add_argument(
        "--time-box-min",
        type=float,
        default=0.0,
        help="minutes for all local models together; a run that would not fit is not started",
    )
    p.add_argument(
        "--api-only",
        action="store_true",
        help="run only the API row and put it into the existing ledger (same cases file); the "
        "local rows stay as they were",
    )
    p.add_argument(
        "--smoke-only", action="store_true", help="API row: the smoke call and projection"
    )
    p.add_argument("--out", type=Path, default=LEDGER)
    args = p.parse_args(argv)
    if args.list_api_models:
        return list_api_models()

    def log(msg: str) -> None:
        print(msg, file=sys.stderr, flush=True)

    from parc.agent.llm import load_models_config

    config = load_models_config()
    base_url = config.base_url
    cases_path = args.cases or (CASES if CASES.exists() else PROVISIONAL)
    cases = load_cases(cases_path, [x for x in args.only.split(",") if x])
    skipped = []
    if args.skip_rules:
        skipped = [c["id"] for c in cases if c["expect"].get("route") == "rules"]
        cases = [c for c in cases if c["id"] not in skipped]
    if not cases:
        log(f"No cases in {cases_path}.")
        return 2
    served = reachable(base_url)
    if served is None:
        log(
            f"No Ollama endpoint answers at {base_url}. Start Ollama (or set PARC_LLM_BASE_URL) "
            "and run `make bench` again. Nothing was measured and nothing was written."
        )
        return 2

    keys = [k for k in args.models.split(",") if k and k != "api"]
    keys.append("api")  # listed always, run only with --include-api
    if args.smoke_only or args.api_only:
        keys = ["api"]  # smoke-only writes nothing; api-only replaces the api row of the ledger
    scope = scope_maker()
    ledger: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "cases_file": str(cases_path.relative_to(ROOT)).replace("\\", "/"),
        "cases_file_kind": "person-written"
        if cases_path == CASES
        else "provisional (Claude-drafted, smoke use)",
        "n_cases": len(cases),
        "case_ids": [c["id"] for c in cases],
        "cases_not_run": {
            "ids": skipped,
            "why": "--skip-rules: the rules cases and the rules-index warm-up were left out",
        }
        if skipped
        else None,
        "runs_requested_local": args.runs,
        "runs_requested_api": args.api_runs,
        "time_box_min_local": args.time_box_min or None,
        "endpoint": base_url,
        "ttft_target_s": config.ttft_target_s,
        "host": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": platform.python_version(),
        },
        "pass_condition": "mechanical: route, refusal code, no number outside the payloads, valid "
        "citations on rules cases, tool calls <= min(case max, 3)",
        "number_check_scope": "model-written answers only (status ok). Code-written statuses "
        "(invalid, refused, clarification, unavailable) are exempt: their text is not model text "
        "and may hold a config limit (for example the cut limit in an INVALID_ARGUMENT hint).",
        "ram_note": "peak RSS of ollama* processes (psutil); GPU memory is not included; n/a for the API",
        "api_param_note": "LiteLLMClient sends an API model max_completion_tokens (not max_tokens) "
        "and no temperature, so the API row runs at the provider's default temperature (the model "
        "refuses temperature 0); local rows run at temperature 0, so the API row is not "
        "reproducible run to run",
        "rules_llm_usage_not_metered": True,
        "api_token_note": "API tokens and cost count the agent's own model calls; the tool server's "
        "own call that writes a rules answer is not metered here",
        "models": {},
    }
    try:
        import psutil

        ledger["host"]["ram_total_gib"] = round(psutil.virtual_memory().total / 2**30, 1)
        ledger["host"]["cpus"] = psutil.cpu_count()
    except ImportError:
        pass
    if args.api_only and not args.smoke_only:
        if not args.out.is_file():
            log(f"--api-only needs an existing ledger at {args.out}.")
            return 2
        before = json.loads(args.out.read_text(encoding="utf-8"))
        if before.get("case_ids") != ledger["case_ids"]:
            log("The existing ledger was made from other cases: run all the models together.")
            return 2
        before["api_generated_at"] = ledger["generated_at"]
        for k in ("runs_requested_api", "api_param_note", "api_token_note"):
            before[k] = ledger[k]
        ledger = before
    log(f"Cases: {cases_path.name} ({len(cases)}), runs: {args.runs}, endpoint: {base_url}")

    local_left = sum(1 for k in keys if k != "api")
    local_end = time.monotonic() + args.time_box_min * 60 if args.time_box_min else None
    for key in keys:
        try:
            _, spec = config.spec(key)
        except KeyError:
            ledger["models"][key] = not_run(key, key, "not a model of config/models.yaml")
            continue
        budget: Budget | None = None
        deadline: float | None = None
        if spec.kind == "api":
            why = (
                "not requested (the unsealed API profile needs --include-api)"
                if not args.include_api
                else api_problem(key, spec)
            )
            if why:
                ledger["models"][key] = not_run(key, spec.name, why)
                continue
            price_in, price_out = api_prices()
            budget = Budget(args.max_cost_usd, args.max_api_tokens, price_in, price_out)
        else:
            name = spec.name.removeprefix("ollama/")
            if name not in served and f"{name}:latest" not in served:
                ledger["models"][key] = not_run(key, spec.name, f"not pulled at {base_url}")
                local_left -= 1
                continue
            if (
                local_end is not None
            ):  # an equal share of what is left for each local model still to run
                deadline = time.monotonic() + max(0.0, local_end - time.monotonic()) / max(
                    1, local_left
                )
            local_left -= 1
        log(f"Benchmarking {key} ({spec.name})")
        ledger["models"][key] = run_model(
            key,
            cases,
            args.api_runs if budget else args.runs,
            base_url,
            scope,
            log,
            warm_rules=not args.skip_rules,
            budget=budget,
            deadline=deadline,
            smoke_only=args.smoke_only,
        )
        if not args.smoke_only:
            args.out.parent.mkdir(parents=True, exist_ok=True)  # after each model: nothing is lost
            args.out.write_text(json.dumps(ledger, indent=1, default=str), encoding="utf-8")

    if args.smoke_only:
        print(json.dumps(ledger["models"].get("api", {}).get("smoke"), indent=1))
        return 0
    if not any(m["status"] == "run" for m in ledger["models"].values()):
        log("No model ran, so no ledger was written.\n" + table(ledger))
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(ledger, indent=1, default=str), encoding="utf-8")
    print(f"cases: {ledger['cases_file']} ({ledger['cases_file_kind']}), {len(cases)} cases")
    print(table(ledger))
    print(f"ledger: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
