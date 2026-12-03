"""The 2025 holdout is closed to every race-scoped MCP tool (D48): `Service.store` refuses it with
OUT_OF_SCOPE_V1 unless docs/FREEZE.md is valid, although config/strategy.yaml lists 2025.

A synthetic 2025 race is the synthetic 2024_monza copied under a 2025 id. No network, no model.
tests/mcp has no __init__.py on purpose (see conftest.py).
"""

from __future__ import annotations

import asyncio
import json
import shutil

import pytest

from parc.mcp import tools
from parc.mcp.errors import ToolFailure
from parc.mcp.server import ServerConfig, Service, build_server

HOLDOUT = "2025_monza"


@pytest.fixture(scope="module")
def holdout_root(tmp_path_factory, strategy_clean_root):
    root = tmp_path_factory.mktemp("mcp_holdout")
    shutil.copytree(strategy_clean_root / "2024_monza", root / HOLDOUT)
    manifest = root / HOLDOUT / "manifest.json"
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["race_id"] = HOLDOUT
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    return root


def closed(root, tmp_path) -> ServerConfig:
    return ServerConfig(data_root=root, freeze_path=tmp_path / "FREEZE.md")  # no such file


def test_get_race_state_tool_refuses_the_holdout_with_no_data(holdout_root, tmp_path):
    server = build_server(closed(holdout_root, tmp_path))
    result = asyncio.run(server.call_tool("get_race_state", {"race_id": HOLDOUT, "cut_lap": 10}))
    assert result.is_error is True
    body = result.structured_content
    assert set(body) == {"code", "message", "hint"}
    assert body["code"] == "OUT_OF_SCOPE_V1"
    assert "holdout" in body["message"].lower()
    assert "gap_trace" not in json.dumps(result.model_dump(mode="json"))


@pytest.mark.parametrize(
    "call",
    [
        lambda s: tools.get_race_state(s, HOLDOUT, 10),
        lambda s: tools.compare_laps(
            s,
            HOLDOUT,
            [
                type("S", (), {"driver": "LEC", "lap": 5})(),
                type("S", (), {"driver": "PIA", "lap": 5})(),
            ],
        ),
        lambda s: tools.evaluate_decision(s, HOLDOUT, "LEC", 15, 30),
        lambda s: tools.run_what_if(s, HOLDOUT, "LEC", 38, 42, "HARD", None, 100),
    ],
    ids=["state", "compare", "evaluate_decision", "run_what_if"],
)
def test_every_race_scoped_tool_function_refuses_the_holdout(holdout_root, tmp_path, call):
    service = Service(closed(holdout_root, tmp_path))
    with pytest.raises(ToolFailure) as caught:
        call(service)
    assert caught.value.error.code == "OUT_OF_SCOPE_V1"


def test_a_valid_freeze_record_opens_the_holdout(holdout_root, tmp_path):
    freeze = tmp_path / "FREEZE.md"
    freeze.write_text("Frozen.\n", encoding="utf-8")
    service = Service(ServerConfig(data_root=holdout_root, freeze_path=freeze))
    assert tools.get_race_state(service, HOLDOUT, 10)["cut_moment_s"] is not None


def test_a_mismatching_gate_hash_keeps_it_closed(holdout_root, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "gate.yaml").write_text("gate: 1\n", encoding="utf-8")
    freeze = tmp_path / "docs" / "FREEZE.md"
    freeze.write_text("gate.yaml " + "0" * 64 + "\n", encoding="utf-8")
    service = Service(ServerConfig(data_root=holdout_root, freeze_path=freeze))
    with pytest.raises(ToolFailure) as caught:
        tools.get_race_state(service, HOLDOUT, 10)
    assert caught.value.error.code == "OUT_OF_SCOPE_V1"
