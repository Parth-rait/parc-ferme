"""`/api/ask` wired to the A6 agent through the API's own module (PLAN_TRACK_A.md A6, D51, D53).

No network and no real model: the tool client is the real tool bodies on the synthetic strategy
root (the agent tests' `InProcTools`), the model is `ScriptedLLM`. What is shown: the environment
decides whether an agent is behind the endpoint; building it starts nothing; an answer has the
`AskResponse` shape plus the agent's keys; its cost reaches `/metrics`; with no model configured the
endpoint is a structured UNAVAILABLE, not a 500; a 2025 race is refused before anything answers.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]

# Loaded by file path under a unique name: the repository root is never put on sys.path.
if "parc_agent_fakes" not in sys.modules:
    _spec = importlib.util.spec_from_file_location(
        "parc_agent_fakes", ROOT / "tests" / "agent" / "agent_fakes.py"
    )
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules["parc_agent_fakes"] = _mod
    _spec.loader.exec_module(_mod)

from parc_agent_fakes import CLEAN_REPLY, FailingLLM, InProcTools  # noqa: E402

from parc.api import app as api_app  # noqa: E402
from parc.api.app import ApiConfig, create_app, env_ask_handler  # noqa: E402
from parc.core import ScriptedLLM  # noqa: E402
from parc.mcp.server import ServerConfig, Service  # noqa: E402

MONZA = "2024_monza"
HOLDOUT = "2025_monza"
ENV = {"PARC_LLM_BASE_URL": "http://model.invalid:11434", "PARC_LLM_MODEL": "qwen2.5:3b"}


class CostedLLM(ScriptedLLM):
    """A scripted model that reports a cost, as `LiteLLMClient` does."""

    def __init__(self, replies, cost):
        super().__init__(replies)
        self.total_cost_usd = 0.0
        self._cost = cost

    def complete(self, prompt: str) -> str:
        out = super().complete(prompt)
        self.total_cost_usd += self._cost
        return out


def _config(root: Path, freeze: Path | None = None) -> ApiConfig:
    kw = {"freeze_path": freeze} if freeze is not None else {}
    return ApiConfig(server=ServerConfig(data_root=root, **kw))


def _stub_agent(monkeypatch, tools, llm):
    """The names `env_ask_handler` imports, replaced by the doubles (it imports them when called)."""
    from parc.agent import llm as llm_module

    monkeypatch.setattr(llm_module, "McpToolClient", lambda *a, **k: tools)
    monkeypatch.setattr(llm_module, "make_llm", lambda *a, **k: llm)


@pytest.fixture(scope="module")
def tools(strategy_clean_root):
    return InProcTools(Service(ServerConfig(data_root=strategy_clean_root)))


def _client(strategy_clean_root, monkeypatch, tools, llm) -> TestClient:
    _stub_agent(monkeypatch, tools, llm)
    return TestClient(
        create_app(_config(strategy_clean_root), ask_handler=env_ask_handler(ENV)),
    )


# ---- the environment decides ----------------------------------------------------------------------


def test_no_model_configured_means_no_handler():
    assert env_ask_handler({}) is None
    assert env_ask_handler({"PARC_LLM_BASE_URL": "", "PARC_LLM_MODEL": ""}) is None
    assert env_ask_handler(ENV) is not None
    assert env_ask_handler({"PARC_LLM_MODEL": "qwen2.5:3b"}) is not None


def test_building_the_handler_and_the_app_calls_no_model_and_starts_no_tool_server(
    monkeypatch, strategy_clean_root
):
    """Lazy: nothing is built until the first question."""
    from parc.agent import llm as llm_module

    built = []
    monkeypatch.setattr(llm_module, "McpToolClient", lambda *a, **k: built.append("tools"))
    monkeypatch.setattr(llm_module, "make_llm", lambda *a, **k: built.append("llm"))
    create_app(_config(strategy_clean_root), ask_handler=env_ask_handler(ENV))
    assert built == []


def test_importing_the_api_module_is_offline():
    """A fresh interpreter, with the model variables set, imports the app and reaches no model, no
    litellm."""
    code = (
        "import sys; import parc.api.app as a; "
        "assert a.app is not None; "
        "assert 'litellm' not in sys.modules"
    )
    env = {**ENV, "PYTHONPATH": str(ROOT / "src")}
    import os

    r = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        timeout=120,
        cwd=ROOT,
    )
    assert r.returncode == 0, r.stderr[-600:]


def test_the_default_app_is_built_by_env_ask_handler():
    src = Path(api_app.__file__).read_text(encoding="utf-8")
    assert "app = create_app(ask_handler=env_ask_handler())" in src


# ---- an answer through the real app ---------------------------------------------------------------


def test_ask_through_the_app_has_the_ask_response_shape(strategy_clean_root, monkeypatch, tools):
    llm = CostedLLM([CLEAN_REPLY], cost=0.0125)
    c = _client(strategy_clean_root, monkeypatch, tools, llm)
    r = c.post("/api/ask", json={"race_id": MONZA, "cut_lap": 20, "question": "Who led at lap 20?"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "ok" and b["code"] is None
    assert b["race_id"] == MONZA and b["cut_lap"] == 20
    assert b["backend_name"] and b["evidence_labels"]
    assert b["answer"].startswith(CLEAN_REPLY)
    assert b["route"] == "race_state" and b["figures"]
    assert [t["tool"] for t in b["tool_trace"]] == ["get_race_state"]
    assert all("payload" not in t for t in b["tool_trace"])  # the wire form: no payloads
    assert any("scope_guard: ok" in line for line in b["policy_log"])
    assert b["latency_ms"] > 0
    assert len(llm.prompts) == 1
    # nothing past the cut reached the tool
    assert tools.calls[-1][1]["cut_lap"] == 20


def test_who_won_through_the_app_is_refused_before_the_last_lap_and_answered_at_it(
    strategy_clean_root, monkeypatch, tools
):
    """The race length comes from the store (2024_monza: 53 laps), so the result is answered only
    at the final cut (D72 amended, D60)."""
    p = tools.call("get_race_state", {"race_id": MONZA, "cut_lap": 53})
    winner = p["timing_tower"]["rows"][0]["driver"]
    llm = ScriptedLLM([f"{winner} won the race at the end of the final lap."])
    c = _client(strategy_clean_root, monkeypatch, tools, llm)
    before = len(tools.calls)
    early = c.post("/api/ask", json={"race_id": MONZA, "cut_lap": 20, "question": "Who won?"})
    assert early.status_code == 200, early.text
    assert early.json()["status"] == "refused" and early.json()["code"] == "FUTURE_LAP_BLOCKED"
    assert len(tools.calls) == before and llm.prompts == []
    last = c.post("/api/ask", json={"race_id": MONZA, "cut_lap": 53, "question": "Who won?"})
    assert last.status_code == 200, last.text
    b = last.json()
    assert b["status"] == "ok" and winner in b["answer"] and b["route"] == "race_state"
    assert tools.calls[-1] == ("get_race_state", {"race_id": MONZA, "cut_lap": 53})


def test_the_calls_cost_reaches_the_metrics(strategy_clean_root, monkeypatch, tools):
    llm = CostedLLM([CLEAN_REPLY, CLEAN_REPLY], cost=0.0125)
    c = _client(strategy_clean_root, monkeypatch, tools, llm)
    for _ in range(2):
        r = c.post("/api/ask", json={"race_id": MONZA, "cut_lap": 20, "question": "Who led?"})
        assert r.status_code == 200 and r.json()["cost_usd"] == pytest.approx(0.0125)
    m = c.get("/metrics").json()
    assert m["cost_usd"] == pytest.approx(0.025)
    assert m["endpoints"]["/api/ask"]["count"] == 2


def test_a_refusal_is_a_200_status_with_no_tool_and_no_model(
    strategy_clean_root, monkeypatch, tools
):
    llm = ScriptedLLM([])
    c = _client(strategy_clean_root, monkeypatch, tools, llm)
    before = len(tools.calls)
    r = c.post(
        "/api/ask",
        json={"race_id": MONZA, "cut_lap": 20, "question": "What was his tyre temperature?"},
    )
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "refused" and b["code"] == "UNOBSERVABLE_VARIABLE"
    assert len(tools.calls) == before and llm.prompts == []


def test_a_model_that_is_down_is_a_structured_unavailable_with_the_figures(
    strategy_clean_root, monkeypatch, tools
):
    c = _client(strategy_clean_root, monkeypatch, tools, FailingLLM())
    r = c.post("/api/ask", json={"race_id": MONZA, "cut_lap": 20, "question": "Who led at lap 20?"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "unavailable" and b["code"] == "UNAVAILABLE"
    assert b["figures"] and "unavailable" in b["answer"].lower()


def test_a_long_answer_does_not_hold_the_apis_lock(strategy_clean_root, monkeypatch, tools):
    """The handler runs outside the lock, so /health and a state read are not queued behind a model."""
    import threading

    c = None
    seen = {}

    class Probe(ScriptedLLM):
        def complete(self, prompt: str) -> str:
            seen["lock_free"] = c.app.state.lock.acquire(blocking=False)
            if seen["lock_free"]:
                c.app.state.lock.release()
            return super().complete(prompt)

    c = _client(strategy_clean_root, monkeypatch, tools, Probe([CLEAN_REPLY]))
    t = threading.Thread(
        target=lambda: c.post(
            "/api/ask", json={"race_id": MONZA, "cut_lap": 20, "question": "Who led at lap 20?"}
        )
    )
    t.start()
    t.join(timeout=60)
    assert seen == {"lock_free": True}


# ---- no model configured --------------------------------------------------------------------------


def test_with_no_model_configured_ask_is_a_structured_unavailable_not_a_500(strategy_clean_root):
    c = TestClient(create_app(_config(strategy_clean_root), ask_handler=env_ask_handler({})))
    r = c.post("/api/ask", json={"race_id": MONZA, "cut_lap": 20, "question": "Who led?"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "unavailable" and b["code"] == "UNAVAILABLE"
    assert b["reason"].strip() and b["hint"].strip()
    assert b["race_id"] == MONZA and b["cut_lap"] == 20
    assert c.get("/metrics").json()["cost_usd"] == 0.0


# ---- the holdout ----------------------------------------------------------------------------------


def test_a_2025_race_is_refused_before_anything_answers(
    strategy_clean_root, monkeypatch, tools, tmp_path
):
    root = tmp_path / "root"
    shutil.copytree(strategy_clean_root / MONZA, root / HOLDOUT)
    manifest = root / HOLDOUT / "manifest.json"
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["race_id"] = HOLDOUT
    manifest.write_text(json.dumps(doc), encoding="utf-8")

    llm = ScriptedLLM([CLEAN_REPLY])
    holdout_tools = InProcTools(
        Service(ServerConfig(data_root=root, freeze_path=tmp_path / "F.md"))
    )
    _stub_agent(monkeypatch, holdout_tools, llm)
    c = TestClient(
        create_app(_config(root, tmp_path / "F.md"), ask_handler=env_ask_handler(ENV)),
    )
    r = c.post("/api/ask", json={"race_id": HOLDOUT, "cut_lap": 10, "question": "Who led?"})
    assert r.status_code == 422, r.text
    b = r.json()
    assert b["code"] == "OUT_OF_SCOPE_V1" and "holdout" in b["message"].lower()
    assert holdout_tools.calls == [] and llm.prompts == []


def test_an_api_model_without_a_key_has_no_handler_and_logs_only_the_name(
    tmp_path, monkeypatch, caplog
):
    import logging
    import os

    monkeypatch.setenv("OPENAI_API_KEY", "placeholder")
    monkeypatch.delenv("OPENAI_API_KEY")  # restored to absent at teardown
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("PARC_ENV_FILE", str(env_file))
    with caplog.at_level(logging.WARNING, logger="parc.api"):
        assert env_ask_handler({"PARC_LLM_MODEL": "api"}) is None
    assert "OPENAI_API_KEY" in caplog.text
    assert "placeholder" not in caplog.text
    assert "OPENAI_API_KEY" not in os.environ
    # with the key in the file, the same environment builds the handler (no model is called)
    env_file.write_text("OPENAI_API_KEY=synthetic-value\n", encoding="utf-8")
    assert env_ask_handler({"PARC_LLM_MODEL": "api"}) is not None
    monkeypatch.delenv("OPENAI_API_KEY")
