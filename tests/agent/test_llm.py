"""The model client, the tool client and the config (PLAN_TRACK_A.md A6). No network, no real model.

`LiteLLMClient` runs against a fake `completion` that streams chunks; one test points the real
`litellm.completion` at a closed local port to see that the failure is typed. `McpToolClient` is
exercised for real: it spawns `python -m parc.mcp.server` over stdio against the synthetic strategy
root of tests/conftest.py, the second client of the A4 contract (the first is the SDK's own).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from parc.agent.llm import (
    DEFAULT_CONFIG,
    LLM,
    LiteLLMClient,
    LLMUnavailable,
    McpToolClient,
    ModelsConfig,
    ModelSpec,
    ToolCallError,
    ToolClient,
    _payload_of,
    load_models_config,
    make_llm,
)
from parc.core import ScriptedLLM

ROOT = Path(__file__).resolve().parents[2]
MONZA = "2024_monza"


# ---- config ------------------------------------------------------------------------------------


def test_the_shipped_config_has_the_three_models_and_the_limits():
    c = load_models_config(env={})
    assert isinstance(c, ModelsConfig)
    assert set(c.models) == {"local_3b", "local_7b", "api"}
    assert c.models["local_3b"].name == "ollama/qwen2.5:3b" and c.models["local_3b"].kind == "local"
    assert c.models["local_7b"].name == "ollama/qwen2.5:7b"
    assert c.models["api"].kind == "api" and "unsealed benchmark" in c.models["api"].note
    assert c.base_url == "http://localhost:11434" and c.temperature == 0
    assert c.ttft_target_s == 1.5 and c.max_question_chars > 0 and c.timeout_s > 0
    assert c.default_model == "local_3b"
    assert DEFAULT_CONFIG.is_file()


def test_the_environment_overrides_the_endpoint_and_the_model():
    env = {"PARC_LLM_BASE_URL": "http://model:11434", "PARC_LLM_MODEL": "qwen2.5:7b"}
    c = load_models_config(env=env)
    assert c.base_url == "http://model:11434"
    import parc.agent.llm as m

    assert m.resolve_model(c, None, env)[1].name == "ollama/qwen2.5:7b"  # a bare name is Ollama
    assert m.resolve_model(c, None, {"PARC_LLM_MODEL": "local_7b"})[1].name == "ollama/qwen2.5:7b"
    assert m.resolve_model(c, None, {"PARC_LLM_MODEL": "x/y"})[1].name == "x/y"
    assert m.resolve_model(c, "api", env)[0] == "api"  # an explicit key beats the environment
    assert m.resolve_model(c, None, {})[0] == "local_3b"
    with pytest.raises(KeyError):
        m.resolve_model(c, "nonsense", {})


def test_api_prices_are_read_per_million_tokens_and_converted_to_per_thousand():
    c = load_models_config(env={})
    assert c.models["api"].input_usd_per_1k_tokens == pytest.approx(0.0001)
    assert c.models["api"].output_usd_per_1k_tokens == pytest.approx(0.0005)
    assert c.models["local_3b"].input_usd_per_1k_tokens == 0.0
    assert c.models["local_3b"].output_usd_per_1k_tokens == 0.0


def test_the_api_client_costs_money_and_the_local_one_does_not():
    api = make_llm("api")
    assert api.local is False
    assert api._cost(1000, 1000) == pytest.approx(0.0006)
    assert make_llm("local_3b")._cost(1000, 1000) == 0.0


def test_price_rules_explicit_per_1k_wins_and_a_null_price_is_not_guessed():
    explicit = ModelSpec.model_validate(
        {"name": "m", "kind": "api", "price_in_per_mtok": 0.10, "input_usd_per_1k_tokens": 0.5}
    )
    assert explicit.input_usd_per_1k_tokens == 0.5
    assert explicit.output_usd_per_1k_tokens == 0.0
    null = ModelSpec.model_validate({"name": "m", "kind": "api", "price_out_per_mtok": None})
    assert null.input_usd_per_1k_tokens == 0.0 and null.output_usd_per_1k_tokens == 0.0


def test_a_config_file_can_be_pointed_to(tmp_path):
    data = yaml.safe_load(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    data["max_question_chars"] = 77
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert load_models_config(env={"PARC_MODELS_CONFIG": str(p)}).max_question_chars == 77
    assert load_models_config(p, env={}).max_question_chars == 77


def test_make_llm_builds_a_client_without_touching_the_network(monkeypatch):
    monkeypatch.delenv("PARC_LLM_MODEL", raising=False)
    monkeypatch.setenv("PARC_LLM_BASE_URL", "http://model:11434")
    llm = make_llm()
    assert isinstance(llm, LiteLLMClient) and isinstance(llm, LLM)
    assert llm.model == "ollama/qwen2.5:3b" and llm.base_url == "http://model:11434"
    assert llm.temperature == 0 and llm.local and llm.usage_log == []
    monkeypatch.setenv("PARC_LLM_MODEL", "qwen2.5:7b")
    assert make_llm().model == "ollama/qwen2.5:7b"
    assert make_llm("api").local is False
    monkeypatch.delenv("PARC_LLM_MODEL")
    assert make_llm("local_7b").model == "ollama/qwen2.5:7b"


def test_importing_the_agent_does_not_import_litellm_or_the_mcp_sdk():
    code = (
        "import sys, parc.agent.llm, parc.agent.ask, parc.agent.playbooks, parc.agent.policy;"
        "assert 'litellm' not in sys.modules, 'litellm';"
        "assert 'mcp' not in sys.modules, 'mcp';"
        "assert not any(m == 'parc.mcp' or m.startswith('parc.mcp.') for m in sys.modules);"
        "assert 'parc.api' not in sys.modules"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stderr


# ---- LiteLLMClient ---------------------------------------------------------------------------------


def chunk(text=None, usage=None):
    delta = SimpleNamespace(content=text)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)], usage=usage)


class FakeCompletion:
    def __init__(self, chunks=(), error=None, delay=0.0):
        self.chunks, self.error, self.delay = list(chunks), error, delay
        self.kwargs: list[dict] = []

    def __call__(self, **kwargs):
        self.kwargs.append(kwargs)
        if self.error:
            raise self.error
        return iter(self.chunks)


def test_num_ctx_is_forwarded_to_ollama_only(monkeypatch):
    comp = FakeCompletion([chunk("ok")])
    LiteLLMClient("ollama/qwen2.5:3b", num_ctx=8192, completion=comp).complete("p")
    assert comp.kwargs[0]["num_ctx"] == 8192 and comp.kwargs[0]["max_tokens"] == 700
    other = FakeCompletion([chunk("ok")])
    LiteLLMClient("gpt-x", num_ctx=8192, completion=other).complete("p")
    assert "num_ctx" not in other.kwargs[0]
    assert load_models_config(env={}).num_ctx == 8192
    assert load_models_config(env={"PARC_LLM_NUM_CTX": "16384"}).num_ctx == 16384
    monkeypatch.delenv("PARC_LLM_NUM_CTX", raising=False)
    assert make_llm().num_ctx == 8192


def test_an_api_model_gets_max_completion_tokens_and_no_temperature():
    comp = FakeCompletion([chunk("ok")])
    LiteLLMClient("openai/gpt-6-luna", local=False, max_tokens=321, completion=comp).complete("p")
    kw = comp.kwargs[0]
    assert kw["max_completion_tokens"] == 321
    assert "max_tokens" not in kw and "temperature" not in kw and "num_ctx" not in kw
    assert kw["stream"] is True and kw["model"] == "openai/gpt-6-luna"


def test_ollama_keeps_temperature_zero_max_tokens_and_num_ctx():
    comp = FakeCompletion([chunk("ok")])
    LiteLLMClient("ollama/qwen2.5:3b", num_ctx=8192, completion=comp).complete("p")
    kw = comp.kwargs[0]
    assert kw["temperature"] == 0 and kw["max_tokens"] == 700 and kw["num_ctx"] == 8192
    assert "max_completion_tokens" not in kw


def test_a_streamed_reply_is_joined_and_measured():
    comp = FakeCompletion(
        [
            chunk(None),
            chunk("Hello "),
            chunk("pit wall."),
            chunk(None, usage=SimpleNamespace(prompt_tokens=120, completion_tokens=7)),
        ]
    )
    llm = LiteLLMClient("ollama/qwen2.5:3b", base_url="http://x:1", completion=comp)
    assert llm.complete("Say hello") == "Hello pit wall."
    (u,) = llm.usage_log
    assert u.ttft_s is not None and 0 <= u.ttft_s <= u.total_s
    assert (u.prompt_tokens, u.completion_tokens, u.tokens_basis) == (120, 7, "reported")
    assert u.cost_usd == 0 and llm.total_cost_usd == 0  # a local model costs nothing
    kw = comp.kwargs[0]
    assert kw["model"] == "ollama/qwen2.5:3b" and kw["api_base"] == "http://x:1"
    assert kw["stream"] is True and kw["temperature"] == 0
    assert kw["messages"] == [{"role": "user", "content": "Say hello"}]


def test_dict_chunks_and_estimated_tokens():
    comp = FakeCompletion(
        [
            {"choices": [{"delta": {"content": "abcd"}}]},
            {"choices": [{"delta": {"content": "efgh"}}]},
        ]
    )
    llm = LiteLLMClient("m", completion=comp)
    assert llm.complete("12345678") == "abcdefgh"
    u = llm.usage_log[0]
    assert (u.prompt_tokens, u.completion_tokens, u.tokens_basis) == (2, 2, "ESTIMATE")
    assert "api_base" not in comp.kwargs[0]


def test_an_api_model_has_a_cost_and_a_local_one_has_none():
    usage = SimpleNamespace(prompt_tokens=2000, completion_tokens=1000)
    chunks = [chunk("ok"), chunk(None, usage=usage)]
    api = LiteLLMClient(
        "m", local=False, input_usd_per_1k_tokens=0.5, output_usd_per_1k_tokens=2.0,
        completion=FakeCompletion(chunks),
    )  # fmt: skip
    api.complete("p")
    assert api.total_cost_usd == pytest.approx(3.0)
    local = LiteLLMClient("m", completion=FakeCompletion(chunks))
    local.complete("p")
    assert local.total_cost_usd == 0


@pytest.mark.parametrize(
    "completion",
    [
        FakeCompletion(error=ConnectionError("refused at C:\\secret\\path")),
        FakeCompletion(error=TimeoutError()),
        FakeCompletion([chunk(None)]),
        FakeCompletion([chunk("   ")]),
    ],
)
def test_any_failure_is_a_typed_llm_unavailable_without_detail(completion):
    llm = LiteLLMClient("m", completion=completion)
    with pytest.raises(LLMUnavailable) as e:
        llm.complete("p")
    assert "secret" not in str(e.value) and "\\" not in str(e.value)
    assert llm.usage_log == []


def test_a_stream_that_breaks_midway_is_unavailable():
    def broken(**kwargs):
        yield chunk("partial")
        raise ConnectionResetError("reset")

    with pytest.raises(LLMUnavailable):
        LiteLLMClient("m", completion=broken).complete("p")


def test_the_real_litellm_path_fails_typed_against_a_closed_port():
    """The real `litellm.completion`, lazily imported, at a port nothing listens on."""
    llm = LiteLLMClient("ollama/none", base_url="http://127.0.0.1:9", timeout_s=5)
    with pytest.raises(LLMUnavailable):
        llm.complete("hello")


def test_scripted_llm_satisfies_the_protocol():
    assert isinstance(ScriptedLLM(["x"]), LLM)


# ---- ToolClient ---------------------------------------------------------------------------------


def test_a_tool_error_body_becomes_a_tool_call_error():
    body = {"code": "FUTURE_LAP_BLOCKED", "message": "Not visible.", "hint": "Pick earlier laps."}
    result = SimpleNamespace(structured_content=body, content=[], is_error=True)
    with pytest.raises(ToolCallError) as e:
        _payload_of(result)
    assert (e.value.code, e.value.message, e.value.hint) == (
        "FUTURE_LAP_BLOCKED", "Not visible.", "Pick earlier laps.",
    )  # fmt: skip
    assert e.value.as_dict() == body


def test_a_payload_is_read_from_structured_content_or_the_text():
    ok = SimpleNamespace(structured_content={"a": 1}, content=[], is_error=False)
    assert _payload_of(ok) == {"a": 1}
    text = SimpleNamespace(
        structured_content=None, content=[SimpleNamespace(text='{"b": 2}')], is_error=False
    )
    assert _payload_of(text) == {"b": 2}
    with pytest.raises(ToolCallError) as e:
        _payload_of(SimpleNamespace(structured_content=None, content=[], is_error=False))
    assert e.value.code == "INTERNAL_ERROR"
    with pytest.raises(ToolCallError) as e:
        _payload_of(SimpleNamespace(structured_content=None, content=[], is_error=True))
    assert e.value.code == "INTERNAL_ERROR" and e.value.hint


def test_a_server_that_cannot_start_is_unavailable_not_a_trace():
    client = McpToolClient(["--no-such-flag"], start_timeout_s=60)
    try:
        with pytest.raises(ToolCallError) as e:
            client.call("get_race_state", {"race_id": MONZA, "cut_lap": 3})
    finally:
        client.close()
    assert e.value.code == "UNAVAILABLE" and e.value.hint
    assert "Traceback" not in e.value.message and "\\" not in e.value.message


# ---- the real server over stdio (the second client of the A4 contract) -----------------------------


@pytest.fixture(scope="module")
def mcp_client(strategy_clean_root):
    client = McpToolClient(
        [
            "--data-root",
            str(strategy_clean_root),
            "--index-factory",
            "mcp_fakes:make_index",
            "--llm-factory",
            "mcp_fakes:make_llm",
        ],  # fmt: skip
        env={"PYTHONPATH": str(ROOT / "tests" / "mcp")},
        cwd=ROOT,
    )
    yield client
    client.close()


def test_the_client_satisfies_the_protocol():
    assert isinstance(McpToolClient([]), ToolClient)


def test_the_real_server_answers_through_the_sync_client(mcp_client):
    state = mcp_client.call("get_race_state", {"race_id": MONZA, "cut_lap": 5})
    assert state["race_id"] == MONZA and state["cut_lap"] == 5
    assert state["timing_tower"]["rows"][0]["position"]["figure"]["evidence"] == "MEASURED"
    again = mcp_client.call("get_race_state", {"race_id": MONZA, "cut_lap": 6})  # same server
    assert again["cut_lap"] == 6
    laps = [r["lap"]["figure"]["value"] for r in state["timing_tower"]["rows"]]
    assert max(laps) <= 5  # nothing after the cut crosses the wire


def test_structured_tool_errors_cross_the_wire_as_tool_call_errors(mcp_client):
    with pytest.raises(ToolCallError) as e:
        mcp_client.call("get_race_state", {"race_id": MONZA, "cut_lap": 500})
    assert e.value.code == "INVALID_ARGUMENT" and e.value.hint
    with pytest.raises(ToolCallError) as e:
        mcp_client.call("get_race_state", {"race_id": "2024_wet_fixture", "cut_lap": 5})
    assert e.value.code == "UNSUPPORTED_RACE_CONDITION"
    with pytest.raises(ToolCallError) as e:
        mcp_client.call(
            "compare_laps",
            {"race_id": MONZA, "selections": [{"driver": "LEC", "lap": 90}] * 2},
        )
    assert e.value.code == "FUTURE_LAP_BLOCKED"
    with pytest.raises(ToolCallError) as e:
        mcp_client.call("approve", {})
    assert e.value.code == "INVALID_ARGUMENT"  # there is no approve tool
    with pytest.raises(ToolCallError) as e:
        mcp_client.call("get_race_state", {"race_id": MONZA})  # an argument missing
    assert e.value.code == "INVALID_ARGUMENT"


def test_rules_answer_passes_the_number_guard_over_the_wire(mcp_client):
    out = mcp_client.call("get_rules", {"query": "How many compounds?", "season": 2023})
    assert out["status"] == "ok" and out["citations"]


def test_ask_end_to_end_over_the_real_server(mcp_client, models_config):
    from parc_agent_fakes import CLEAN_REPLY, SCOPE

    from parc.agent.ask import ask
    from parc.agent.policy import number_guard

    llm = ScriptedLLM([CLEAN_REPLY])
    r = ask(
        "Who led at lap 5?", MONZA, 5, tools=mcp_client, llm=llm, race=SCOPE, config=models_config
    )
    assert r.status == "ok" and [t["tool"] for t in r.tool_trace] == ["get_race_state"]
    assert number_guard(r.answer, r.tool_trace) == []
    blocked = ask(
        "Compare lap 45", MONZA, 5, tools=mcp_client, llm=llm, race=SCOPE, config=models_config
    )
    assert blocked.code == "FUTURE_LAP_BLOCKED" and len(blocked.tool_trace) == 0
    refused = ask("Who led at lap 3?", "2024_wet_fixture", 5, tools=mcp_client, llm=llm,
                  race=SCOPE.__class__("2024_wet_fixture", 2024), config=models_config)  # fmt: skip
    assert refused.status == "refused" and refused.refusal.value == "UNSUPPORTED_RACE_CONDITION"
    assert refused.tool_trace[0]["error"]["code"] == "UNSUPPORTED_RACE_CONDITION"


def test_the_client_can_be_closed_and_restarted(strategy_clean_root):
    client = McpToolClient(["--data-root", str(strategy_clean_root)], cwd=ROOT)
    assert client.call("get_race_state", {"race_id": MONZA, "cut_lap": 2})["cut_lap"] == 2
    client.close()
    assert client._thread is None
    assert client.call("get_race_state", {"race_id": MONZA, "cut_lap": 3})["cut_lap"] == 3
    client.close()


def test_the_tool_server_inherits_the_openai_key_and_nothing_else_from_outside_parc(monkeypatch):
    from parc.agent.llm import _PARC_ENV

    assert _PARC_ENV.fullmatch("OPENAI_API_KEY")
    assert _PARC_ENV.fullmatch("PARC_LLM_MODEL")
    assert _PARC_ENV.fullmatch("PYTHONPATH")
    for name in ("OPENAI_BASE_URL", "PATH", "HOME", "AWS_SECRET_ACCESS_KEY", "MY_PARC"):
        assert not _PARC_ENV.fullmatch(name)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-value")
    monkeypatch.setenv("OPENAI_BASE_URL", "synthetic-url")
    monkeypatch.setenv("PARC_LLM_MODEL", "api")
    monkeypatch.setenv("UNRELATED_TOKEN", "synthetic-token")
    client = McpToolClient()  # building the client starts no subprocess
    assert client._env["OPENAI_API_KEY"] == "synthetic-value"
    assert client._env["PARC_LLM_MODEL"] == "api"
    assert "OPENAI_BASE_URL" not in client._env
    assert "UNRELATED_TOKEN" not in client._env


def test_load_api_key_reads_a_tmp_env_file_and_returns_only_a_flag(tmp_path, monkeypatch):
    import os

    from parc.agent.llm import API_KEY_NAME, load_api_key

    assert API_KEY_NAME == "OPENAI_API_KEY"
    monkeypatch.setenv(API_KEY_NAME, "placeholder")
    monkeypatch.delenv(API_KEY_NAME)  # restored to absent at teardown
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# a comment\nOTHER=1\nexport OPENAI_API_KEY="synthetic-value"\n', encoding="utf-8"
    )
    assert load_api_key(env_file) is True
    assert os.environ[API_KEY_NAME] == "synthetic-value"
    monkeypatch.delenv(API_KEY_NAME)
    monkeypatch.setenv("PARC_ENV_FILE", str(env_file))  # the default path follows PARC_ENV_FILE
    assert load_api_key() is True
    monkeypatch.delenv(API_KEY_NAME)
    assert load_api_key(tmp_path / "missing.env") is False
    assert API_KEY_NAME not in os.environ
