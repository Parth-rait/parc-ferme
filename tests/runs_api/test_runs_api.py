"""The read-only run API over a fixture outputs tree (no real outputs are read)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from parc.runs_api.app import MAX_JSON_BYTES, create_app


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


@pytest.fixture
def outputs(tmp_path: Path) -> Path:
    root = tmp_path / "outputs"
    _write(
        root / "w6" / "pilot" / "w6-abc" / "w6_run.json",
        {
            "argv": ["node", "race-export.ts", "--seed", "9001", "--cars", "12"],
            "cars": 12,
            "caveat": "World simulation of fictional drivers (ASSUMED settings). Not real data.",
            "provenance": {"label": "MODELLED", "origin": "world"},
            "world_commit": "70b4bf7",
        },
    )
    _write(root / "w6" / "pilot" / "w6-abc" / "timing.json", {"wall_s": 478.55, "exit_code": 0})
    _write(
        root / "learn" / "pit_x" / "summary.json",
        {"label": "EXPERIMENTAL / MODELLED: the simplified Lab toy race model, not the World."},
    )
    _write(root / "w5" / "small.json", {"status": "ok"})
    _write(root / "w5" / "big.json", {"rows": ["x" * 100] * (MAX_JSON_BYTES // 50)})
    return root


@pytest.fixture
def client(outputs: Path) -> TestClient:
    return TestClient(create_app(outputs))


def test_list_covers_all_three_kinds_with_sources(client):
    body = client.get("/runs").json()
    assert body["total"] == 4
    ids = {r["id"] for r in body["runs"]}
    assert "w6__pilot__w6-abc__w6_run" in ids and "learn__pit_x__summary" in ids
    w6 = next(r for r in body["runs"] if r["kind"] == "w6_corpus")
    assert w6["fidelity"] == {"value": "World", "source": "outputs/w6/pilot/w6-abc/w6_run.json/caveat"}
    assert w6["seed"] == {"value": "9001", "source": "outputs/w6/pilot/w6-abc/w6_run.json/argv/2"}
    assert w6["config_hash"] == {"value": None, "source": None}  # not recorded: never inferred
    rl = next(r for r in body["runs"] if r["kind"] == "rl_lab")
    assert rl["fidelity"]["value"] == "Lab"
    assert rl["seed"]["value"] is None


def test_list_pages_and_caps(client):
    body = client.get("/runs", params={"limit": 2, "offset": 1}).json()
    assert body["total"] == 4 and len(body["runs"]) == 2 and body["offset"] == 1
    assert client.get("/runs", params={"limit": 201}).status_code == 422


def test_get_run_returns_manifest_and_summary_with_sources(client):
    body = client.get("/runs/w6__pilot__w6-abc__w6_run").json()
    assert body["manifest"]["source"] == "outputs/w6/pilot/w6-abc/w6_run.json"
    assert body["manifest"]["data"]["cars"] == 12
    assert body["summary"] == {
        "source": "outputs/w6/pilot/w6-abc/timing.json",
        "truncated": False,
        "data": {"wall_s": 478.55, "exit_code": 0},
    }


def test_oversized_file_is_truncated_not_parsed(client):
    body = client.get("/runs/w5__big").json()
    assert body["manifest"]["truncated"] is True and "data" not in body["manifest"]
    assert body["manifest"]["bytes"] > MAX_JSON_BYTES


def test_provenance_lists_each_key_with_its_source(client):
    body = client.get("/runs/w6__pilot__w6-abc__w6_run/provenance").json()
    prov = body["provenance"]
    assert prov["world_commit"] == {
        "value": "70b4bf7",
        "source": "outputs/w6/pilot/w6-abc/w6_run.json/world_commit",
    }
    assert "caveat" in prov and prov["caveat"]["source"].endswith("/caveat")


def test_unknown_or_path_like_ids_are_404(client):
    assert client.get("/runs/nope").status_code == 404
    assert client.get("/runs/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/runs/nope/provenance").status_code == 404


def test_read_only(client):
    assert client.post("/runs").status_code == 405
    assert client.delete("/runs/w5__big").status_code == 405
