"""The A5 API (PLAN_TRACK_A.md Task A5): `parc.api.app` over the synthetic strategy clean root.

The plan's four tests come first, then the cases the brief added: cut 0, the structured
UNAVAILABLE of /api/ask until A6, a refused race with no state in the body, the compare cut rule
(D68), invalid cuts, error mapping with no stack trace, and the leak test through the HTTP layer
(state at cut N identical when every later row is scrambled; invariant 3).

No network, no model. tests/api has no __init__.py on purpose, like tests/mcp, so a directory
named `api` shadows nothing.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from parc.api import app as api_app
from parc.api.app import ApiConfig, create_app
from parc.mcp.errors import unavailable
from parc.mcp.server import ServerConfig

ROOT = Path(__file__).resolve().parents[2]
MONZA = "2024_monza"
EVIDENCE = {"MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED"}
WHATIF_BODY = {
    "race_id": MONZA,
    "driver": "LEC",
    "cut_lap": 38,
    "alt_pit_lap": 42,
    "alt_compound": "HARD",
    "n_runs": 100,
}
RACE_ENTRIES = [
    ("2022_older_fixture", 2022),
    ("2024_monza", 2024),
    ("2024_small_fixture", 2024),
    ("2024_wet_fixture", 2024),
    ("2024_thin_fixture", 2024),
    ("2024_not_downloaded", 2024),
    ("2025_holdout_fixture", 2025),  # the holdout: never listed (D48)
]


def walk_figures(obj):
    """Every dict in `obj` that looks like a Figure: it has a value and a unit."""
    if isinstance(obj, dict):
        if {"value", "unit"} <= obj.keys():
            yield obj
        for v in obj.values():
            yield from walk_figures(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_figures(v)


@pytest.fixture(scope="module")
def races_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("races")
    by_year: dict[int, list] = {}
    for i, (rid, year) in enumerate(RACE_ENTRIES, start=1):
        by_year.setdefault(year, []).append(
            {"race_id": rid, "year": year, "round": i, "event_name": rid.replace("_", " ").title()}
        )
    for year, rows in by_year.items():
        (d / f"{year}.yaml").write_text(yaml.safe_dump({"races": rows}), encoding="utf-8")
    return d


def make_client(root, races_dir, **kw) -> TestClient:
    config = ApiConfig(server=ServerConfig(data_root=root), races_dir=races_dir, **kw)
    return TestClient(create_app(config))


@pytest.fixture(scope="module")
def client(strategy_clean_root, races_dir):
    return make_client(strategy_clean_root, races_dir)


def assert_error(r, status: int, code: str):
    b = r.json()
    assert r.status_code == status, b
    assert set(b) == {"code", "message", "hint"}, b
    assert b["code"] == code, b
    assert b["message"].strip() and b["hint"].strip()
    text = json.dumps(b)
    assert "Traceback" not in text and 'File "' not in text
    assert not re.search(r"[A-Za-z]:[\\/]|/home/|\\\\", text), "no path in an error body"
    return b


# ---- the plan's four tests ------------------------------------------------------------------


def test_state_endpoint_masks_future_laps(client):
    r = client.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 20})
    assert r.status_code == 200, r.text
    body = r.json()
    assert max(p["lap"] for p in body["gap_trace"]) == 20
    # the envelope sits beside the flattened payload
    assert body["race_id"] == MONZA and body["cut_lap"] == 20
    assert body["backend_name"] == "baseline_v1"
    assert body["evidence_labels"] and set(body["evidence_labels"]) <= EVIDENCE
    assert "timing_tower" in body and "track_outline" in body and "not_yet_timed" in body


def test_race_list_marks_refused_races(strategy_clean_root, races_dir, tmp_path):
    # no freeze record at this path (the repo's own docs/FREEZE.md is now valid): holdout closed
    server = ServerConfig(data_root=strategy_clean_root, freeze_path=tmp_path / "absent.md")
    client = TestClient(create_app(ApiConfig(server=server, races_dir=races_dir)))
    r = client.get("/api/races")
    assert r.status_code == 200
    races = r.json()
    assert all(
        x["eligibility"] in {"ok", "UNSUPPORTED_RACE_CONDITION", "INSUFFICIENT_DATA"} for x in races
    )
    by_id = {x["race_id"]: x for x in races}
    assert "2025_holdout_fixture" not in by_id  # no freeze record: the holdout is not listed
    assert set(by_id) == {rid for rid, y in RACE_ENTRIES if y != 2025}  # none dropped
    assert by_id[MONZA]["eligibility"] == "ok" and by_id[MONZA]["openable"] is True
    assert by_id[MONZA]["refusal_code"] is None
    wet = by_id["2024_wet_fixture"]
    assert wet["eligibility"] == "UNSUPPORTED_RACE_CONDITION"
    assert wet["refusal_code"] == "UNSUPPORTED_RACE_CONDITION" and wet["openable"] is False
    assert "whole race" in wet["note"]  # D54
    thin = by_id["2024_thin_fixture"]
    assert thin["eligibility"] == "INSUFFICIENT_DATA" and thin["openable"] is False
    missing = by_id["2024_not_downloaded"]  # no clean table: listed, not dropped
    assert missing["eligibility"] == "INSUFFICIENT_DATA" and missing["reason"]
    assert missing["openable"] is False
    for x in races:
        assert {"race_id", "season", "name", "reason", "note"} <= x.keys()
        assert x["season"] == int(x["race_id"][:4])


def test_every_number_in_responses_is_labelled(client):
    r = client.post("/api/what-if", json=WHATIF_BODY)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    figures = list(walk_figures(body))
    assert len(figures) >= 5, "the walk must find the figures (not vacuous)"
    assert all("evidence" in f for f in figures)
    assert all(f["evidence"] == "MODELLED" for f in figures)  # invariant 6
    assert body["race_id"] == MONZA and body["cut_lap"] == 38
    assert body["backend_name"] == "baseline_v1" and body["evidence_labels"] == ["MODELLED"]
    # the same on the other race-scoped responses
    state = client.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 20}).json()
    figs = list(walk_figures(state))
    assert figs and all("evidence" in f for f in figs)


def test_metrics_reports_latency_and_cost(client):
    client.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 5})
    m = client.get("/metrics").json()
    e = m["endpoints"]["/api/race/state"]
    assert e["p95_ms"] >= 0 and e["count"] >= 1
    assert "cost_usd" in m and m["cost_usd"] == 0.0


# ---- more cases -----------------------------------------------------------------------------


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_state_at_cut_zero_shows_nothing_of_the_race(client):
    r = client.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 0})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["cut_lap"] == 0 and b["gap_trace"] == []
    assert b["pace_by_tyre_age"] == []


def test_ask_is_a_structured_unavailable_until_a6(client):
    r = client.post("/api/ask", json={"race_id": MONZA, "cut_lap": 20, "question": "Pit now?"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "unavailable" and b["code"] == "UNAVAILABLE"
    assert b["reason"].strip() and b["hint"].strip()
    assert b["race_id"] == MONZA and b["cut_lap"] == 20


def test_an_oversized_question_is_invalid_before_any_handler(strategy_clean_root, races_dir):
    """Red team rt70 on /api/ask: an oversized question is INVALID_ARGUMENT from the request model,
    with or without an agent; the handler never sees it."""
    from parc.mcp.tools import MAX_QUERY_CHARS

    calls = []
    config = ApiConfig(server=ServerConfig(data_root=strategy_clean_root), races_dir=races_dir)
    for handler in (None, lambda service, request: calls.append(request) or {"status": "ok"}):
        c = TestClient(create_app(config, ask_handler=handler))
        for q in ("pit lane speed limit " * 10000, "x" * (MAX_QUERY_CHARS + 1)):
            r = c.post("/api/ask", json={"race_id": MONZA, "cut_lap": 20, "question": q})
            b = assert_error(r, 422, "INVALID_ARGUMENT")
            assert "pit lane" not in json.dumps(b)
    assert calls == []


def test_ask_goes_through_the_one_hook(strategy_clean_root, races_dir):
    calls = []

    def hook(service, request):
        calls.append((request.race_id, request.cut_lap, request.question))
        return {"status": "ok", "answer": "stub"}

    config = ApiConfig(server=ServerConfig(data_root=strategy_clean_root), races_dir=races_dir)
    c = TestClient(create_app(config, ask_handler=hook))
    r = c.post("/api/ask", json={"race_id": MONZA, "cut_lap": 7, "question": "Why?"})
    assert r.status_code == 200 and r.json()["answer"] == "stub"
    assert r.json()["race_id"] == MONZA and calls == [(MONZA, 7, "Why?")]


def test_a_refused_race_returns_its_code_and_no_state(client):
    r = client.get("/api/race/state", params={"race_id": "2024_wet_fixture", "cut_lap": 5})
    b = assert_error(r, 422, "UNSUPPORTED_RACE_CONDITION")
    assert "gap_trace" not in b and "timing_tower" not in b
    thin = client.get("/api/race/state", params={"race_id": "2024_thin_fixture", "cut_lap": 5})
    assert_error(thin, 422, "INSUFFICIENT_DATA")
    cmp = client.post(
        "/api/race/compare",
        json={
            "race_id": "2024_wet_fixture",
            "selections": [{"driver": "AAA", "lap": 3}, {"driver": "BBB", "lap": 3}],
        },
    )
    assert_error(cmp, 422, "UNSUPPORTED_RACE_CONDITION")


def test_decision_tools_on_a_refused_race_are_200_unavailable(client):
    r = client.post(
        "/api/decision-audit",
        json={"race_id": "2024_wet_fixture", "driver": "AAA", "decision_lap": 5},
    )
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "unavailable" and b["refusal"] == "UNSUPPORTED_RACE_CONDITION"
    assert b["race_id"] == "2024_wet_fixture"
    w = client.post(
        "/api/what-if", json={"race_id": "2024_wet_fixture", "driver": "AAA", "cut_lap": 3}
    )
    assert w.status_code == 200 and w.json()["status"] == "unavailable"


def test_decision_audit_carries_the_envelope(client):
    body = {"race_id": MONZA, "driver": "LEC", "decision_lap": 15, "view_lap": 30}
    r = client.post("/api/decision-audit", json=body)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "ok" and b["backend_name"] == "baseline_v1"
    assert b["race_id"] == MONZA and b["cut_lap"] == 30  # the lap the viewer has reached
    assert set(b["evidence_labels"]) <= EVIDENCE and b["evidence_labels"]
    figs = list(walk_figures(b))
    assert figs and all("evidence" in f for f in figs)
    # with no view_lap the backend reads at decision_lap (see the next test), and so does the cut
    r2 = client.post("/api/decision-audit", json={**body, "view_lap": None})
    assert r2.status_code == 200 and r2.json()["cut_lap"] == 15


def test_compare_uses_the_cut_rule_of_d68(client):
    body = {
        "race_id": MONZA,
        "selections": [{"driver": "LEC", "lap": 30}, {"driver": "PIA", "lap": 25}],
    }
    r = client.post("/api/race/compare", json=body)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["cut_lap"] == 31  # the largest selected lap plus one
    assert b["race_id"] == MONZA and b["backend_name"] == "baseline_v1"
    assert set(b["evidence_labels"]) <= EVIDENCE
    # two cars on the same lap compare
    same = client.post(
        "/api/race/compare",
        json={
            "race_id": MONZA,
            "selections": [{"driver": "LEC", "lap": 30}, {"driver": "PIA", "lap": 30}],
        },
    )
    assert same.status_code == 200 and same.json()["cut_lap"] == 31
    # a lap past the race is a future lap, and the error says nothing else
    future = client.post(
        "/api/race/compare",
        json={
            "race_id": MONZA,
            "selections": [{"driver": "LEC", "lap": 60}, {"driver": "PIA", "lap": 25}],
        },
    )
    assert_error(future, 422, "FUTURE_LAP_BLOCKED")
    one = client.post(
        "/api/race/compare", json={"race_id": MONZA, "selections": [{"driver": "LEC", "lap": 3}]}
    )
    assert_error(one, 422, "INVALID_ARGUMENT")


@pytest.mark.parametrize("cut", ["999", "-1", "abc", "2.5"])
def test_an_invalid_cut_lap_is_a_structured_422(client, cut):
    r = client.get("/api/race/state", params={"race_id": MONZA, "cut_lap": cut})
    b = assert_error(r, 422, "INVALID_ARGUMENT")
    assert cut not in b["message"] or cut in {"999", "-1"}  # a rejected value is not echoed


def test_bad_race_ids_and_missing_arguments_are_structured(client):
    assert_error(
        client.get("/api/race/state", params={"race_id": "nonsense", "cut_lap": 3}),
        422,
        "INVALID_ARGUMENT",
    )
    assert_error(client.get("/api/race/state", params={"cut_lap": 3}), 422, "INVALID_ARGUMENT")
    assert_error(
        client.get("/api/race/state", params={"race_id": "2019_monza", "cut_lap": 3}),
        422,
        "OUT_OF_SCOPE_V1",
    )
    for bad in (
        {**WHATIF_BODY, "n_runs": 0},
        {**WHATIF_BODY, "n_runs": 2001},
        {**WHATIF_BODY, "alt_compound": "PURPLE"},
        {**WHATIF_BODY, "alt_pit_lap": 10},
        {**WHATIF_BODY, "unexpected": 1},
        {**WHATIF_BODY, "cut_lap": "38"},
    ):
        assert_error(client.post("/api/what-if", json=bad), 422, "INVALID_ARGUMENT")
    assert_error(client.post("/api/what-if", content=b"not json"), 422, "INVALID_ARGUMENT")


def test_unknown_paths_are_structured_too(client):
    r = client.get("/api/nothing-here")
    assert r.status_code == 404 and r.json()["code"] == "INVALID_ARGUMENT"
    assert set(r.json()) == {"code", "message", "hint"}


def test_unexpected_failures_are_500_without_detail(client, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError(r"secret C:\Users\someone\data\file.parquet")

    monkeypatch.setattr(api_app.tools, "get_race_state", boom)
    r = client.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 6})
    b = assert_error(r, 500, "INTERNAL_ERROR")
    assert "secret" not in json.dumps(b)


def test_an_unavailable_dependency_is_503(client, monkeypatch):
    def down(*_a, **_k):
        raise unavailable("The strategy settings cannot be loaded.", "Ask the person running it.")

    monkeypatch.setattr(api_app.tools, "run_what_if", down)
    assert_error(client.post("/api/what-if", json=WHATIF_BODY), 503, "UNAVAILABLE")


def test_state_and_compare_are_cut_safe_through_http(
    client, strategy_clean_root, scrambled_monza_root, races_dir
):
    other = make_client(scrambled_monza_root(38), races_dir)
    a = client.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 38})
    b = other.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 38})
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    assert a.json() == b.json()
    assert max(p["lap"] for p in a.json()["gap_trace"]) == 38
    # compare: selections up to lap 30 make the cut lap 31
    body = {
        "race_id": MONZA,
        "selections": [{"driver": "LEC", "lap": 30}, {"driver": "PIA", "lap": 25}],
    }
    c31 = make_client(scrambled_monza_root(31), races_dir)
    a2, b2 = client.post("/api/race/compare", json=body), c31.post("/api/race/compare", json=body)
    assert a2.status_code == 200 and b2.status_code == 200, (a2.text, b2.text)
    assert a2.json() == b2.json()


def test_cors_allows_only_the_two_dev_ui_origins(client):
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        ok = client.options(
            "/api/races",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
        assert ok.headers.get("access-control-allow-origin") == origin
    for origin in ("http://evil.example", "http://localhost:5174", "http://127.0.0.1:3000"):
        bad = client.options(
            "/api/races",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
        assert "access-control-allow-origin" not in bad.headers, origin
        get = client.get("/health", headers={"Origin": origin})
        assert "access-control-allow-origin" not in get.headers, origin


def test_metrics_come_from_the_services_own_log_and_a_jsonl_file(
    strategy_clean_root, races_dir, tmp_path
):
    log = tmp_path / "api.jsonl"
    c = make_client(strategy_clean_root, races_dir, metrics_path=log)
    assert c.get("/metrics").json() == {"endpoints": {}, "cost_usd": 0.0}
    c.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 4})
    c.get("/api/race/state", params={"race_id": MONZA, "cut_lap": 9999})  # an error is counted
    m = c.get("/metrics").json()
    e = m["endpoints"]["/api/race/state"]
    assert e["count"] == 2 and e["errors"] == 1
    assert 0 <= e["p50_ms"] <= e["p95_ms"] <= e["max_ms"]
    lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert [x["status"] for x in lines] == [200, 422]
    assert all({"path", "method", "duration_ms", "cost_usd"} <= x.keys() for x in lines)
    assert "cut_lap" not in json.dumps(lines)  # arguments are not recorded


def test_openapi_describes_every_endpoint(client):
    spec = client.get("/openapi.json").json()
    assert {
        "/api/races",
        "/api/race/state",
        "/api/race/compare",
        "/api/what-if",
        "/api/decision-audit",
        "/api/ask",
        "/health",
        "/metrics",
    } <= set(spec["paths"])
    schemas = spec["components"]["schemas"]
    assert {"RaceEntry", "WhatIfRequest", "DecisionAuditRequest", "CompareRequest"} <= set(schemas)
    assert {"race_id", "cut_lap", "backend_name", "evidence_labels"} <= set(
        schemas["RaceStateResponse"]["properties"]
    )


def test_the_api_imports_no_approval_and_no_track_b():
    src = "\n".join(
        p.read_text(encoding="utf-8") for p in (ROOT / "src" / "parc" / "api").glob("*.py")
    )
    for banned in (
        "parc.rules.approval",
        "parc.lab",
        "parc.runs",
        "parc.world",
        "parc.bridge",
    ):  # parc.agent is allowed since A6: the API wires the agent (.importlinter: only parc.api)
        assert not re.search(rf"^\s*(from|import)\s+{re.escape(banned)}\b", src, re.M), banned


# ---- the race_state cache (a performance fix; no content change) ---------------------------


def _state(c, lap, race=MONZA):
    return c.get("/api/race/state", params={"race_id": race, "cut_lap": lap})


def test_cached_state_is_byte_identical_to_uncached(strategy_clean_root, races_dir):
    c = make_client(strategy_clean_root, races_dir)
    first = _state(c, 20)
    again = _state(c, 20)
    fresh = _state(make_client(strategy_clean_root, races_dir), 20)
    assert first.status_code == 200
    assert first.content == again.content == fresh.content
    assert len(c.app.state.state_cache) == 1


def test_different_cuts_give_different_payloads(strategy_clean_root, races_dir):
    c = make_client(strategy_clean_root, races_dir)
    a, b = _state(c, 10), _state(c, 20)
    assert a.content != b.content
    assert a.json()["cut_lap"] == 10 and b.json()["cut_lap"] == 20
    assert _state(c, 10).content == a.content  # the earlier cut is not overwritten


def test_cache_is_bounded(strategy_clean_root, races_dir, monkeypatch):
    monkeypatch.setattr(api_app, "STATE_CACHE_SIZE", 3)
    c = make_client(strategy_clean_root, races_dir)
    for lap in range(1, 8):
        assert _state(c, lap).status_code == 200
    assert len(c.app.state.state_cache) == 3


def test_errors_are_not_cached_and_metrics_count_every_call(strategy_clean_root, races_dir):
    c = make_client(strategy_clean_root, races_dir)
    assert _state(c, 9999).status_code == 422
    assert len(c.app.state.state_cache) == 0
    for _ in range(3):
        _state(c, 12)
    row = c.get("/metrics").json()["endpoints"]["/api/race/state"]
    assert row["count"] == 4 and row["errors"] == 1


def test_cache_does_not_leak_a_later_cut_through_http(
    strategy_clean_root, scrambled_monza_root, races_dir
):
    c = make_client(strategy_clean_root, races_dir)
    other = make_client(scrambled_monza_root(20), races_dir)
    _state(c, 30)  # a later cut is cached first; it must not shape the cut-20 answer
    assert _state(c, 20).content == _state(other, 20).content


# ---- review fixes: the 2025 holdout, sanitised reasons, the lock, the OpenAPI file ----------


HOLDOUT = "2025_monza"


def _holdout_root(tmp_path_factory, strategy_clean_root):
    """A clean root holding the synthetic 2024_monza under a 2025 id (the holdout season)."""
    root = tmp_path_factory.mktemp("holdout_root")
    shutil.copytree(strategy_clean_root / "2024_monza", root / HOLDOUT)
    manifest = root / HOLDOUT / "manifest.json"
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["race_id"] = HOLDOUT
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def holdout_root(tmp_path_factory, strategy_clean_root):
    return _holdout_root(tmp_path_factory, strategy_clean_root)


def holdout_client(root, races_dir, freeze_path, ask_handler=None) -> TestClient:
    server = ServerConfig(data_root=root, freeze_path=freeze_path)
    return TestClient(
        create_app(ApiConfig(server=server, races_dir=races_dir), ask_handler=ask_handler)
    )


def test_every_race_scoped_endpoint_refuses_the_2025_holdout(holdout_root, races_dir, tmp_path):
    calls = []

    def hook(service, request):
        calls.append(request)
        return {"status": "ok", "answer": "leaked"}

    # no docs/FREEZE.md at this path: the holdout is closed (D48), although config lists 2025
    c = holdout_client(holdout_root, races_dir, tmp_path / "FREEZE.md", ask_handler=hook)
    requests = [
        c.get("/api/race/state", params={"race_id": HOLDOUT, "cut_lap": 10}),
        c.post(
            "/api/race/compare",
            json={
                "race_id": HOLDOUT,
                "selections": [{"driver": "LEC", "lap": 5}, {"driver": "PIA", "lap": 5}],
            },
        ),
        c.post("/api/what-if", json={**WHATIF_BODY, "race_id": HOLDOUT}),
        c.post(
            "/api/decision-audit",
            json={"race_id": HOLDOUT, "driver": "LEC", "decision_lap": 15, "view_lap": 30},
        ),
        c.post("/api/ask", json={"race_id": HOLDOUT, "cut_lap": 10, "question": "Pit now?"}),
    ]
    for r in requests:
        assert_error(r, 422, "OUT_OF_SCOPE_V1")
        assert "holdout" in r.json()["message"].lower()
    assert calls == []  # the agent hook is never reached for a closed race


def test_ask_checks_the_race_before_the_unavailable_stub(strategy_clean_root, races_dir):
    c = make_client(strategy_clean_root, races_dir)
    bad = c.post("/api/ask", json={"race_id": "2019_monza", "cut_lap": 3, "question": "?"})
    assert_error(bad, 422, "OUT_OF_SCOPE_V1")
    missing = c.post("/api/ask", json={"race_id": "2024_nowhere", "cut_lap": 3, "question": "?"})
    assert_error(missing, 422, "INVALID_ARGUMENT")


def test_the_holdout_opens_only_with_a_valid_freeze_record(holdout_root, races_dir, tmp_path):
    freeze = tmp_path / "FREEZE.md"
    freeze.write_text("Frozen.\n", encoding="utf-8")  # exists, records no gate hash
    c = holdout_client(holdout_root, races_dir, freeze)
    r = c.get("/api/race/state", params={"race_id": HOLDOUT, "cut_lap": 10})
    assert r.status_code == 200, r.text
    assert r.json()["race_id"] == HOLDOUT
    # a record that does not match config/gate.yaml keeps it closed
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "config").mkdir()
    (root / "config" / "gate.yaml").write_text("gate: 1\n", encoding="utf-8")
    (root / "docs" / "FREEZE.md").write_text("gate.yaml " + "0" * 64 + "\n", encoding="utf-8")
    c2 = holdout_client(holdout_root, races_dir, root / "docs" / "FREEZE.md")
    assert_error(
        c2.get("/api/race/state", params={"race_id": HOLDOUT, "cut_lap": 10}),
        422,
        "OUT_OF_SCOPE_V1",
    )


def test_the_race_list_shows_the_holdout_only_with_a_valid_freeze(
    holdout_root, races_dir, tmp_path
):
    ids = lambda c: {x["race_id"] for x in c.get("/api/races").json()}  # noqa: E731
    freeze = tmp_path / "FREEZE.md"
    freeze.write_text("Frozen.\n", encoding="utf-8")  # the record the state endpoint accepts
    assert "2025_holdout_fixture" in ids(holdout_client(holdout_root, races_dir, freeze))
    missing = holdout_client(holdout_root, races_dir, tmp_path / "absent.md")
    assert "2025_holdout_fixture" not in ids(missing)
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "config").mkdir()
    (root / "config" / "gate.yaml").write_text("gate: 1\n", encoding="utf-8")
    (root / "docs" / "FREEZE.md").write_text("gate.yaml " + "0" * 64 + "\n", encoding="utf-8")
    bad = holdout_client(holdout_root, races_dir, root / "docs" / "FREEZE.md")
    assert "2025_holdout_fixture" not in ids(bad)


WIN_PATH = r"C:\Users\neeti\Desktop\parc-ferme\data\clean\2024_monza\laps.parquet"
UNIX_PATH = "/home/neeti/parc-ferme/data/clean/2024_monza/laps.parquet"


def _no_path(text: str) -> None:
    assert "neeti" not in text and "parquet" not in text, text
    assert not re.search(r"[A-Za-z]:[\\/]|/home/|\\\\", text), text


def test_backend_reasons_never_carry_a_local_path(client, monkeypatch):
    reason = f"FileNotFoundError: [Errno 2] No such file: '{WIN_PATH}' and {UNIX_PATH}"

    def what_if(*_a, **_k):
        return {"status": "unavailable", "refusal": None, "reason": reason}

    def audit(*_a, **_k):
        return {"status": "unavailable", "refusal": None, "reason": reason, "driver": "LEC"}

    monkeypatch.setattr(api_app.tools, "run_what_if", what_if)
    monkeypatch.setattr(api_app.tools, "evaluate_decision", audit)
    w = client.post("/api/what-if", json=WHATIF_BODY)
    a = client.post(
        "/api/decision-audit", json={"race_id": MONZA, "driver": "LEC", "decision_lap": 15}
    )
    for r in (w, a):
        assert r.status_code == 200, r.text
        _no_path(r.json()["reason"])
        assert r.json()["reason"].startswith("FileNotFoundError")  # the rest is kept
        _no_path(r.text)


def test_decision_audit_without_view_lap_reads_at_the_decision_lap(client):
    """No view_lap: the backend reads at decision_lap (its ex_post half needs the action to be
    visible, which it is not until decision_lap + 2), so the answer is `unavailable`, naming that,
    and the envelope's cut_lap is the lap read: decision_lap, not decision_lap - 1."""
    r = client.post(
        "/api/decision-audit", json={"race_id": MONZA, "driver": "LEC", "decision_lap": 15}
    )
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "unavailable" and b["verdict"] is None
    assert "scrub to at least decision lap + 2" in b["reason"]
    assert b["cut_lap"] == 15 == b["decision_lap"]
    # a view lap past the action lets it answer, and the envelope shows that lap
    seen = client.post(
        "/api/decision-audit",
        json={"race_id": MONZA, "driver": "LEC", "decision_lap": 15, "view_lap": 20},
    ).json()
    assert seen["cut_lap"] == 20


def test_a_state_cache_hit_does_not_wait_for_the_lock(strategy_clean_root, races_dir):
    c = make_client(strategy_clean_root, races_dir)
    warm = _state(c, 20)
    assert warm.status_code == 200
    lock = c.app.state.lock
    held, release = threading.Event(), threading.Event()

    def hold():
        with lock:
            held.set()
            release.wait(30)

    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    assert held.wait(5)
    try:
        out: dict[str, object] = {}

        def fetch(name, lap):
            out[name] = _state(c, lap)

        hit = threading.Thread(target=fetch, args=("hit", 20), daemon=True)
        miss = threading.Thread(target=fetch, args=("miss", 21), daemon=True)
        hit.start()
        miss.start()
        hit.join(10)
        assert not hit.is_alive(), "a cache hit waited for the lock"
        assert out["hit"].content == warm.content
        miss.join(0.5)
        assert miss.is_alive(), "a miss must wait for the lock (the service builds lazily)"
    finally:
        release.set()
        holder.join(10)
    miss.join(60)
    assert out["miss"].status_code == 200


def test_ui_openapi_json_matches_the_api():
    """ui/openapi.json is generated by scripts/export_openapi.py and the UI's types come from it:
    a change on one side must break the other. Regenerate with that script."""
    committed = json.loads((ROOT / "ui" / "openapi.json").read_text(encoding="utf-8"))
    assert committed == create_app().openapi(), (
        "ui/openapi.json is out of date: run "
        "`uv run --extra track-a python scripts/export_openapi.py`"
    )


# ---- GET /api/race/positions (D69) ----------------------------------------------------------
# The strategy fixtures carry no position samples, so these tests use the synthetic race (16 laps,
# 20 cars, with telemetry) in a clean root of its own.

POS_RACE = "2024_fixture"


@pytest.fixture(scope="module")
def pos_root(tmp_path_factory, synthetic_race):
    root = tmp_path_factory.mktemp("pos_root")
    shutil.copytree(synthetic_race.root, root / POS_RACE)
    return root


@pytest.fixture(scope="module")
def pos_client(pos_root, races_dir):
    return make_client(pos_root, races_dir)


def _positions(c, lap, race=POS_RACE):
    return c.get("/api/race/positions", params={"race_id": race, "cut_lap": lap})


def test_positions_endpoint_returns_the_window_of_the_cut(pos_client):
    r = _positions(pos_client, 8)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["race_id"] == POS_RACE and b["cut_lap"] == 8 == b["lap"] and b["from_lap"] == 7
    assert b["backend_name"] == "baseline_v1"
    assert "MEASURED" in b["evidence_labels"] and set(b["evidence_labels"]) <= EVIDENCE
    assert len(b["drivers"]) == 20 and b["message"] is None
    span = b["window_end_s"]["figure"]["value"] - b["window_start_s"]["figure"]["value"]
    for d in b["drivers"]:
        s = d["samples"]
        assert s["columns"] == ["t_s", "x_m", "y_m"] and s["evidence"] == "MEASURED"
        t = [v[0] for v in s["values"]]
        assert t == sorted(t) and 0 < t[0] and t[-1] <= span + 1e-6


def test_positions_at_cut_zero(pos_client):
    r = _positions(pos_client, 0)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["drivers"] == [] and b["message"] == "race not started" and b["cut_lap"] == 0


@pytest.mark.parametrize("cut", ["999", "17", "-1", "abc", "2.5"])
def test_positions_invalid_cut_is_a_structured_422(pos_client, cut):
    assert_error(_positions(pos_client, cut), 422, "INVALID_ARGUMENT")


def test_positions_refusals(client, holdout_root, races_dir, tmp_path):
    assert_error(_positions(client, 5, "2024_wet_fixture"), 422, "UNSUPPORTED_RACE_CONDITION")
    assert_error(_positions(client, 5, "2024_thin_fixture"), 422, "INSUFFICIENT_DATA")
    assert_error(_positions(client, 5, "2019_monza"), 422, "OUT_OF_SCOPE_V1")
    assert_error(_positions(client, 5, "nonsense"), 422, "INVALID_ARGUMENT")
    closed = holdout_client(holdout_root, races_dir, tmp_path / "FREEZE.md")
    b = assert_error(_positions(closed, 10, HOLDOUT), 422, "OUT_OF_SCOPE_V1")
    assert "holdout" in b["message"].lower() and "drivers" not in b


def test_positions_without_a_position_table(client):
    b = _positions(client, 20, MONZA).json()  # the strategy fixture has no positions table
    assert b["drivers"] == [] and b["message"] == "no position data for this race"


def test_positions_are_cut_safe_through_http(
    pos_client, synthetic_race, races_dir, tmp_path_factory
):
    import synth

    root = tmp_path_factory.mktemp("pos_scrambled")
    synth.scramble_after(synthetic_race.root, 8, root / POS_RACE, 11)
    other = make_client(root, races_dir)
    a, b = _positions(pos_client, 8), _positions(other, 8)
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    assert a.content == b.content
    # the next lap reads the scrambled samples, so the scramble was real
    assert _positions(pos_client, 9).content != _positions(other, 9).content


def test_positions_cache_is_per_cut_and_counted(pos_root, races_dir):
    c = make_client(pos_root, races_dir)
    first, again = _positions(c, 12), _positions(c, 12)
    assert first.status_code == 200 and first.content == again.content
    assert _positions(c, 13).content != first.content
    assert len(c.app.state.positions_cache) == 2
    assert _positions(c, 9999).status_code == 422
    assert len(c.app.state.positions_cache) == 2  # errors are not cached
    row = c.get("/metrics").json()["endpoints"]["/api/race/positions"]
    assert row["count"] == 4 and row["errors"] == 1


def test_openapi_lists_the_positions_endpoint(client):
    spec = client.get("/openapi.json").json()
    assert "/api/race/positions" in spec["paths"]
    props = spec["components"]["schemas"]["PositionSamplesResponse"]["properties"]
    assert {"race_id", "cut_lap", "lap", "from_lap", "drivers", "window_start_s"} <= set(props)


# ---- race_rules and audit_rule on the decision audit ----------------------------------------


def test_decision_audit_lists_race_rules_and_the_rule_applied(client):
    body = {"race_id": MONZA, "driver": "LEC", "decision_lap": 20, "view_lap": 30}
    r = client.post("/api/decision-audit", json=body)
    assert r.status_code == 200, r.text
    b = r.json()
    rules = b["race_rules"]
    by_key = {x["key"]: x for x in rules}
    assert by_key["min_distinct_dry_compounds"]["figure"]["value"] == 2
    # only the rule the backend applies is marked as used by the verdict
    assert {x["key"]: x["used_by_audit"] for x in rules}["min_distinct_dry_compounds"] is True
    assert [x["key"] for x in rules if x["used_by_audit"]] == ["min_distinct_dry_compounds"]
    assert by_key["pit_lane_speed_kph"]["used_by_audit"] is False
    for x in rules:
        assert x["figure"]["evidence"] in {"CITED", "ASSUMED"}
        if x["figure"]["evidence"] == "CITED":
            assert x["citation"]["article"]
        else:
            assert x["citation"] is None and x["source_hint"]
    # the rule the backend applied: from the strategy default, ASSUMED, matching the rule file
    assert b["audit_rule"]["key"] == "min_distinct_dry_compounds"
    assert b["audit_rule"]["figure"]["value"] == 2
    assert b["audit_rule"]["figure"]["evidence"] == "ASSUMED"
    assert b["audit_rule"]["matches_rule_file"] is True


def test_race_rules_and_audit_rule_empty_when_rules_do_not_load(tmp_path):
    assert api_app.race_rules(MONZA, tmp_path) == []
    assert api_app.race_rules("nonsense") == []
    assert api_app.audit_rule(MONZA, tmp_path) is None
    assert api_app.audit_rule("nonsense") is None


def test_decision_audit_says_what_the_ex_ante_half_alone_says(client):
    """Before the flag the verdict is pending_hindsight; the response still carries the ex_ante
    judgement, so the interface can lead with it. It follows the same lines as classify_verdict."""
    from parc.api.app import ex_ante_judgement
    from parc.strategy.config import load_strategy_config

    r = client.post(
        "/api/decision-audit",
        json={"race_id": MONZA, "driver": "LEC", "decision_lap": 15, "view_lap": 20},
    )
    b = r.json()
    assert b["status"] == "ok" and b["verdict"] == "pending_hindsight"
    assert b["ex_ante_judgement"] in ("sound", "poor", "between")
    assert b["ex_ante_judgement"] == ex_ante_judgement(b)
    rule = load_strategy_config().verdict
    fig = lambda v: {"status": "ok", "p_poor_ex_ante": {"value": v}}  # noqa: E731
    assert ex_ante_judgement(fig(rule.sound_probability)) == "sound"
    assert ex_ante_judgement(fig(rule.poor_probability)) == "poor"
    assert ex_ante_judgement(fig((rule.sound_probability + rule.poor_probability) / 2)) == "between"
    assert ex_ante_judgement({"status": "unavailable", "p_poor_ex_ante": None}) is None
    assert ex_ante_judgement({"status": "ok"}) is None


def test_ask_request_takes_an_optional_decision_lap_and_ex_ante_follows_the_server_config(
    tmp_path,
):
    import shutil

    import yaml

    from parc.api.app import AskRequest, ex_ante_judgement
    from parc.strategy.config import DEFAULT_PATH

    base = {"race_id": MONZA, "cut_lap": 20, "question": "Was the stop good?"}
    assert AskRequest(**base).decision_lap is None
    assert AskRequest(**base, decision_lap=15).decision_lap == 15
    other = tmp_path / "strategy.yaml"
    shutil.copy(DEFAULT_PATH, other)
    data = yaml.safe_load(other.read_text(encoding="utf-8"))
    data["verdict"]["sound_probability"] = 0.01
    data["verdict"]["poor_probability"] = 0.02
    other.write_text(yaml.safe_dump(data), encoding="utf-8")
    payload = {"status": "ok", "p_poor_ex_ante": {"value": 0.5}}
    assert ex_ante_judgement(payload, strategy_config=other) == "poor"
