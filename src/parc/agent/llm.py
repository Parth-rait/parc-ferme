"""The model and the tools as the agent sees them (PLAN_TRACK_A.md Task A6). Imports only `parc.core`
among parc packages (invariant 9); `litellm` and the `mcp` SDK are third party and are imported
lazily, inside the call that needs them, so importing this module and running the tests stay light.

`LLM`
    A protocol of one method, `complete(prompt: str) -> str`, the same as `parc.core.ScriptedLLM`.
    Tests use `ScriptedLLM`; nothing in the test suite reaches a network or a real model.

`LiteLLMClient`
    One completion through `litellm` (OpenAI-compatible) at a local Ollama or llama.cpp endpoint,
    streamed so the time to first token is measured. Each call appends a `Usage` to `usage_log`:
    time to first token, token counts (the provider's own when it reports them, else an estimate
    that says so in `tokens_basis`) and `cost_usd`, which is 0 for a local model. Any failure
    (endpoint down, timeout, empty reply) raises `LLMUnavailable`; no stack trace or path leaves.

`make_llm(model_key=None)`
    The factory `parc.agent.llm:make_llm`, which `python -m parc.mcp.server --llm-factory` and the
    API's wiring both accept. It reads `config/models.yaml` and the environment overrides below.

`ToolClient`, `ToolCallError`, `McpToolClient`
    The agent reaches every tool through an MCP client (invariant 9). `ToolClient.call(name, args)`
    returns the tool's payload dict, or raises `ToolCallError(code, message, hint)` built from the
    server's structured `ToolError` body (`parc.mcp.errors`). `McpToolClient` launches
    `python -m parc.mcp.server` as a subprocess over stdio and keeps it open on a background
    thread, so a synchronous caller (the API's request threads) pays the server's start-up once.

Environment overrides: PARC_LLM_BASE_URL (the endpoint), PARC_LLM_NUM_CTX (Ollama context window),PARC_LLM_MODEL (a key of `models`, or a
model name; a name with no "/" is an Ollama model) and PARC_MODELS_CONFIG (another config file).
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = REPO_ROOT / "config" / "models.yaml"

# ---- the API key (read from the git-ignored .env, never printed) ---------------------------------

ENV_FILE = REPO_ROOT / ".env"  # PARC_ENV_FILE names another file (tests, a person's own layout)
API_KEY_NAME = "OPENAI_API_KEY"


def load_api_key(path: Path | None = None, name: str = API_KEY_NAME) -> bool:
    """Set `os.environ[name]` from a `.env` file (`NAME=value`, optional `export `, optional quotes)
    and say whether it is set. The value is never printed, logged or returned. The file is read only
    when a caller asks: the API's Ask handler for an `api` model, and `scripts/bench.py`."""
    if os.environ.get(name):
        return True
    if path is None:
        path = Path(os.environ.get("PARC_ENV_FILE") or ENV_FILE)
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


# ---- configuration ------------------------------------------------------------------------------


class ModelSpec(BaseModel):
    """One entry of `models:`. `kind` is `local` (cost 0) or `api` (unsealed benchmark only)."""

    model_config = ConfigDict(frozen=True)

    name: str
    kind: Literal["local", "api"] = "local"
    note: str = ""
    base_url: str | None = None  # a model's own endpoint; None means the file's `base_url`
    input_usd_per_1k_tokens: float = 0.0
    output_usd_per_1k_tokens: float = 0.0

    @model_validator(mode="before")
    @classmethod
    def _prices_per_mtok_to_per_1k(cls, data: Any) -> Any:
        """`config/models.yaml` states prices in US dollars per million tokens (`price_in_per_mtok`,
        `price_out_per_mtok`). They become the per-1k fields here. An explicit per-1k value wins; a
        null price is left alone, so the field keeps 0.0 (no price is guessed)."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for mtok, per_1k in (
            ("price_in_per_mtok", "input_usd_per_1k_tokens"),
            ("price_out_per_mtok", "output_usd_per_1k_tokens"),
        ):
            price = data.get(mtok)
            if price is not None and per_1k not in data:
                data[per_1k] = float(price) / 1000
        return data


class ModelsConfig(BaseModel):
    """`config/models.yaml` with the environment overrides applied."""

    model_config = ConfigDict(frozen=True)

    version: int = 1
    max_question_chars: int = Field(gt=0)
    race_id_pattern: str
    max_cut_lap: int = Field(gt=0)
    driver_pattern: str = "[A-Z]{3}"
    what_if_runs: int = Field(gt=0)
    base_url: str
    temperature: float = 0.0
    timeout_s: float = Field(gt=0)
    max_tokens: int = Field(gt=0)
    num_ctx: int = Field(default=8192, gt=0)  # Ollama's context window; its own default is 4096
    ttft_target_s: float = Field(gt=0)
    default_model: str
    models: dict[str, ModelSpec]

    def spec(self, key: str | None = None) -> tuple[str, ModelSpec]:
        """The (key, spec) to use: `key`, else PARC_LLM_MODEL, else `default_model`. A value that is
        not a key of `models` is a model name (no "/" means an Ollama model); unknown keys of the
        file itself raise KeyError."""
        return resolve_model(self, key, os.environ)


def load_models_config(
    path: str | Path | None = None, env: Mapping[str, str] | None = None
) -> ModelsConfig:
    """The settings from `path` (else PARC_MODELS_CONFIG, else config/models.yaml). The base URL
    override is applied here; the model override is applied by `ModelsConfig.spec`."""
    env = os.environ if env is None else env
    p = Path(path or env.get("PARC_MODELS_CONFIG") or DEFAULT_CONFIG)
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    base = env.get("PARC_LLM_BASE_URL")
    if base:
        data["base_url"] = base
    num_ctx = env.get("PARC_LLM_NUM_CTX")
    if num_ctx:
        data["num_ctx"] = int(num_ctx)
    return ModelsConfig.model_validate(data)


def resolve_model(
    config: ModelsConfig, key: str | None, env: Mapping[str, str]
) -> tuple[str, ModelSpec]:
    wanted = key or env.get("PARC_LLM_MODEL") or config.default_model
    if wanted in config.models:
        return wanted, config.models[wanted]
    if key is not None and not env.get("PARC_LLM_MODEL"):
        raise KeyError(f"{wanted!r} is not a model of config/models.yaml: {sorted(config.models)}")
    name = wanted if "/" in wanted else f"ollama/{wanted}"
    return wanted, ModelSpec(name=name, kind="local")


# ---- the language model -------------------------------------------------------------------------


@runtime_checkable
class LLM(Protocol):
    """What the agent needs of a model: a prompt in, text out (the same as `ScriptedLLM`)."""

    def complete(self, prompt: str) -> str: ...


class LLMUnavailable(RuntimeError):  # noqa: N818 - a typed signal, named for what it says
    """The model cannot answer now (endpoint down, timeout, empty reply). `reason` is short and
    carries no path or trace."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Usage:
    """What one completion cost, as measured. Estimated token counts say so in `tokens_basis`."""

    model: str
    ttft_s: float | None  # seconds to the first streamed token; None when nothing streamed
    total_s: float
    prompt_tokens: int
    completion_tokens: int
    tokens_basis: str  # "reported" (by the endpoint) or "ESTIMATE" (characters / 4, rounded up)
    cost_usd: float


def _estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


def _get(obj: Any, name: str) -> Any:
    """`obj.name` or `obj[name]`, whichever the chunk type offers; None when neither."""
    if isinstance(obj, Mapping):
        return obj.get(name)
    return getattr(obj, name, None)


def _chunk_text(chunk: Any) -> str:
    choices = _get(chunk, "choices") or []
    if not choices:
        return ""
    delta = _get(choices[0], "delta")
    text = _get(delta, "content") if delta is not None else None
    return text if isinstance(text, str) else ""


def _litellm_completion(**kwargs: Any) -> Any:
    """`litellm.completion`, imported on first use. The sealed stack has no route out, so litellm
    is told to read its model price table from its own package, not from GitHub, and to send no
    telemetry; both are set before and after the import because versions differ in which they read."""
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    import litellm  # lazy: importing litellm takes seconds and tests never need it

    if hasattr(litellm, "telemetry"):
        litellm.telemetry = False
    return litellm.completion(**kwargs)


class LiteLLMClient:
    """One streamed completion per `complete()`; see the module doc. `completion` replaces the
    `litellm.completion` call (tests give a fake that yields chunks)."""

    def __init__(
        self,
        model: str,
        *,
        base_url: str | None = None,
        temperature: float = 0.0,
        timeout_s: float = 120.0,
        max_tokens: int = 700,
        num_ctx: int | None = None,
        local: bool = True,
        input_usd_per_1k_tokens: float = 0.0,
        output_usd_per_1k_tokens: float = 0.0,
        completion: Callable[..., Any] | None = None,
    ):
        self.model = model
        self.base_url = base_url or None
        self.temperature = temperature
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens
        self.num_ctx = num_ctx
        self.local = local
        self._in_usd = input_usd_per_1k_tokens
        self._out_usd = output_usd_per_1k_tokens
        self._completion = completion or _litellm_completion
        self.usage_log: list[Usage] = []

    @property
    def total_cost_usd(self) -> float:
        return sum(u.cost_usd for u in self.usage_log)

    def _cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        if self.local:
            return 0.0
        return prompt_tokens / 1000 * self._in_usd + completion_tokens / 1000 * self._out_usd

    def complete(self, prompt: str) -> str:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "timeout": self.timeout_s,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        ollama = self.model.startswith("ollama")
        if ollama:
            kwargs["temperature"] = self.temperature
            kwargs["max_tokens"] = self.max_tokens
        else:
            # An API model (for example the provider's GPT-6 Luna) rejects `max_tokens` and any
            # temperature but its default: send `max_completion_tokens`, leave temperature out.
            kwargs["max_completion_tokens"] = self.max_tokens
        if self.base_url:
            kwargs["api_base"] = self.base_url
        if self.num_ctx and ollama:
            kwargs["num_ctx"] = self.num_ctx  # Ollama defaults to 4096, too small for 10 passages
        start = time.perf_counter()
        first: float | None = None
        parts: list[str] = []
        reported: tuple[int, int] | None = None
        try:
            for chunk in self._completion(**kwargs):
                text = _chunk_text(chunk)
                if text:
                    if first is None:
                        first = time.perf_counter() - start
                    parts.append(text)
                usage = _get(chunk, "usage")
                if usage is not None and _get(usage, "completion_tokens") is not None:
                    reported = (
                        int(_get(usage, "prompt_tokens") or 0),
                        int(_get(usage, "completion_tokens") or 0),
                    )
        except Exception as exc:  # noqa: BLE001 - any endpoint failure is "unavailable"
            raise LLMUnavailable(f"the model endpoint failed ({type(exc).__name__})") from exc
        reply = "".join(parts)
        if not reply.strip():
            raise LLMUnavailable("the model returned no text")
        if reported is None:
            p_tok, c_tok, basis = _estimate_tokens(prompt), _estimate_tokens(reply), "ESTIMATE"
        else:
            (p_tok, c_tok), basis = reported, "reported"
        self.usage_log.append(
            Usage(
                model=self.model,
                ttft_s=first,
                total_s=time.perf_counter() - start,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                tokens_basis=basis,
                cost_usd=self._cost(p_tok, c_tok),
            )
        )
        return reply


def make_llm(model_key: str | None = None) -> LiteLLMClient:
    """`parc.agent.llm:make_llm`: the client for `model_key`, else PARC_LLM_MODEL, else the file's
    default. It takes no network step: the endpoint is first reached by `complete()`."""
    config = load_models_config()
    _, spec = config.spec(model_key)
    return LiteLLMClient(
        spec.name,
        base_url=spec.base_url if spec.base_url is not None else config.base_url,
        temperature=config.temperature,
        timeout_s=config.timeout_s,
        max_tokens=config.max_tokens,
        num_ctx=config.num_ctx,
        local=spec.kind == "local",
        input_usd_per_1k_tokens=spec.input_usd_per_1k_tokens,
        output_usd_per_1k_tokens=spec.output_usd_per_1k_tokens,
    )


# ---- the tools ----------------------------------------------------------------------------------


class ToolCallError(Exception):
    """A tool's structured failure: `code` is a RefusalCode value, INVALID_ARGUMENT, UNAVAILABLE or
    INTERNAL_ERROR, as in `parc.mcp.errors.ToolError`; `hint` says what to do next."""

    def __init__(self, code: str, message: str, hint: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.hint = hint

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message, "hint": self.hint}


@runtime_checkable
class ToolClient(Protocol):
    """`call(name, args)` is the payload dict of the tool, or raises `ToolCallError`."""

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]: ...


# What the tool server inherits from this process: PARC_* settings, PYTHONPATH (so a stack that runs
# from src/, the Dockerfile, finds `parc` in the tool server too), and OPENAI_API_KEY, which the
# rules playbook needs when the `api` model is used (the playbook calls the model inside the server).
# Nothing else from the environment is passed on.
_PARC_ENV = re.compile(r"PARC_[A-Z0-9_]+|PYTHONPATH|OPENAI_API_KEY")


@dataclass
class _Job:
    name: str
    args: dict[str, Any]
    done: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: ToolCallError | None = None


class McpToolClient:
    """A synchronous MCP client over stdio to `python -m parc.mcp.server`.

    `server_args` are the server's command-line flags (`--data-root ...`, `--llm-factory
    parc.agent.llm:make_llm`); the server also reads its own PARC_* settings from the environment,
    and every PARC_* variable and PYTHONPATH of this process is passed on, plus `env`. The first `call` starts the
    subprocess; `close()` stops it. A server that cannot start or a lost connection raises
    `ToolCallError("UNAVAILABLE", ...)`, never a stack trace.
    """

    def __init__(
        self,
        server_args: Sequence[str] = (),
        *,
        env: Mapping[str, str] | None = None,
        cwd: str | Path | None = None,
        command: str | None = None,
        module: str = "parc.mcp.server",
        read_timeout_s: float = 180.0,
        start_timeout_s: float = 120.0,
    ):
        self._command = command or sys.executable
        self._args = ["-m", module, *server_args]
        self._env = {k: v for k, v in os.environ.items() if _PARC_ENV.fullmatch(k)}
        self._env.update(env or {})
        self._cwd = Path(cwd) if cwd is not None else REPO_ROOT
        self._read_timeout = read_timeout_s
        self._start_timeout = start_timeout_s
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ready = threading.Event()
        self._start_error: str | None = None
        self._stop: asyncio.Event | None = None
        self._client: Any = None

    # -- the background connection

    async def _main(self) -> None:
        from mcp import Client, StdioServerParameters  # lazy: the SDK is third party

        self._stop = asyncio.Event()
        params = StdioServerParameters(
            command=self._command, args=self._args, env=self._env, cwd=self._cwd
        )
        try:
            async with Client(params, read_timeout_seconds=self._read_timeout) as client:
                self._client = client
                self._ready.set()
                await self._stop.wait()
        except Exception as exc:  # noqa: BLE001 - reported as UNAVAILABLE to the caller
            self._start_error = f"the tool server stopped ({type(exc).__name__})"
        finally:
            self._client = None
            self._ready.set()

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._main())

    def _ensure(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._ready.clear()
                self._start_error = None
                self._client = None
                self._thread = threading.Thread(target=self._run, name="parc-mcp", daemon=True)
                self._thread.start()
        if not self._ready.wait(self._start_timeout) or self._client is None:
            raise ToolCallError(
                "UNAVAILABLE",
                self._start_error or "The tool server did not start in time.",
                "Ask the person running the stack to check the tool server and its data folders.",
            )

    def close(self) -> None:
        loop, stop = self._loop, self._stop
        if loop is not None and stop is not None and loop.is_running():
            loop.call_soon_threadsafe(stop.set)
        if self._thread is not None:
            self._thread.join(timeout=10)
        self._thread = None

    def __enter__(self) -> McpToolClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- one call

    async def _call(self, name: str, args: dict[str, Any]) -> Any:
        return await self._client.call_tool(name, args)

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self._ensure()
        assert self._loop is not None
        future = asyncio.run_coroutine_threadsafe(self._call(name, dict(args)), self._loop)
        try:
            result = future.result(timeout=self._read_timeout + 10)
        except Exception as exc:  # noqa: BLE001 - transport failure: the server is not reachable
            raise ToolCallError(
                "UNAVAILABLE",
                f"The tool server did not answer ({type(exc).__name__}).",
                "Retry; if it repeats, ask the person running the stack to restart it.",
            ) from exc
        return _payload_of(result)


def _payload_of(result: Any) -> dict[str, Any]:
    """The tool's payload, or `ToolCallError` from an `is_error` result's `{code, message, hint}`."""
    body = getattr(result, "structured_content", None)
    if not isinstance(body, dict):
        for item in getattr(result, "content", None) or []:
            text = getattr(item, "text", None)
            if isinstance(text, str):
                try:
                    parsed = json.loads(text)
                except ValueError:
                    continue
                if isinstance(parsed, dict):
                    body = parsed
                    break
    if getattr(result, "is_error", False):
        b = body if isinstance(body, dict) else {}
        raise ToolCallError(
            str(b.get("code") or "INTERNAL_ERROR"),
            str(b.get("message") or "The tool failed."),
            str(b.get("hint") or "Retry; if it repeats, report it."),
        )
    if not isinstance(body, dict):
        raise ToolCallError(
            "INTERNAL_ERROR", "The tool returned no payload.", "Retry; if it repeats, report it."
        )
    return body
