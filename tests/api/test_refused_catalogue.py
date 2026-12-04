"""A refused catalogue race with no clean folder answers its refusal code, never "not available"
(D54, D73). A refused race is built nowhere, so its verdict comes from the pipeline's status file,
its eligibility file or the coverage run's report; `Service.store` reads the same source as the race
picker. A race in no source stays INVALID_ARGUMENT. No network, no model.
"""

from __future__ import annotations

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from parc.api.app import ApiConfig, create_app
from parc.mcp.errors import ToolFailure
from parc.mcp.server import ServerConfig, Service

MONZA = "2024_monza"
BY_COVERAGE = "2024_refused_cov"
BY_STATUS = "2024_refused_status"
BY_ELIGIBILITY = "2024_refused_elig"
THIN_BY_COVERAGE = "2024_thin_cov"
UNKNOWN = "2024_not_in_any_source"
HOLDOUT_REFUSED = "2025_refused_cov"


@pytest.fixture
def layout(tmp_path, strategy_clean_root):
    """tmp/data/clean (a copy of the strategy root) beside tmp/data/eligibility and
    tmp/reports/coverage.json, the three places a refusal is read from."""
    clean = tmp_path / "data" / "clean"
    shutil.copytree(strategy_clean_root, clean)
    (tmp_path / "data" / "eligibility").mkdir()
    (tmp_path / "reports").mkdir()
    rows = [
        {
            "race_id": BY_COVERAGE,
            "status": "refused",
            "code": "UNSUPPORTED_RACE_CONDITION",
            "reasons": ["wet_tyres_used"],
        },
        {"race_id": THIN_BY_COVERAGE, "status": "refused", "code": "INSUFFICIENT_DATA"},
        {"race_id": HOLDOUT_REFUSED, "status": "refused", "code": "UNSUPPORTED_RACE_CONDITION"},
        {"race_id": "2024_built_cov", "status": "built", "code": "ok", "reasons": []},
    ]
    (tmp_path / "reports" / "coverage.json").write_text(
        json.dumps({"races": rows}), encoding="utf-8"
    )
    (clean / f"{BY_STATUS}.status.json").write_text(
        json.dumps(
            {
                "race_id": BY_STATUS,
                "status": "refused",
                "code": "UNSUPPORTED_RACE_CONDITION",
                "reasons": ["red_flag"],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "data" / "eligibility" / f"{BY_ELIGIBILITY}.json").write_text(
        json.dumps({"race": "INSUFFICIENT_DATA", "race_id": BY_ELIGIBILITY, "reasons": ["thin"]}),
        encoding="utf-8",
    )
    return clean


@pytest.fixture
def calls():
    return []


@pytest.fixture
def client(layout, calls):
    def hook(service, request):
        calls.append(request.race_id)
        return {"status": "ok", "answer": "stub"}

    config = ApiConfig(server=ServerConfig(data_root=layout), races_dir=layout.parent / "races")
    return TestClient(create_app(config, ask_handler=hook))


CASES = [
    (BY_COVERAGE, "UNSUPPORTED_RACE_CONDITION"),
    (THIN_BY_COVERAGE, "INSUFFICIENT_DATA"),
    (BY_STATUS, "UNSUPPORTED_RACE_CONDITION"),
    (BY_ELIGIBILITY, "INSUFFICIENT_DATA"),
]


def _requests(c: TestClient, race: str) -> dict:
    return {
        "state": c.get("/api/race/state", params={"race_id": race, "cut_lap": 20}),
        "state0": c.get("/api/race/state", params={"race_id": race, "cut_lap": 0}),
        "positions": c.get("/api/race/positions", params={"race_id": race, "cut_lap": 20}),
        "compare": c.post(
            "/api/race/compare",
            json={
                "race_id": race,
                "selections": [{"driver": "LEC", "lap": 5}, {"driver": "PIA", "lap": 5}],
            },
        ),
        "what_if": c.post(
            "/api/what-if",
            json={"race_id": race, "driver": "LEC", "cut_lap": 20, "alt_pit_lap": 25},
        ),
        "audit": c.post(
            "/api/decision-audit",
            json={"race_id": race, "driver": "LEC", "decision_lap": 15, "view_lap": 30},
        ),
        "ask": c.post("/api/ask", json={"race_id": race, "cut_lap": 20, "question": "Pit now?"}),
    }


@pytest.mark.parametrize(("race", "code"), CASES)
def test_every_endpoint_answers_the_refusal_code(client, calls, race, code):
    for name, r in _requests(client, race).items():
        b = r.json()
        assert r.status_code == 422, (name, b)
        assert b["code"] == code, (name, b)
        assert "not available" not in b["message"], (name, b)
        assert "gap_trace" not in b and "timing_tower" not in b
    assert calls == []  # ask refuses before the agent: no tool call, no model


@pytest.mark.parametrize(("race", "code"), CASES)
def test_the_service_raises_the_refusal_for_every_tool(layout, race, code):
    from parc.data.models import RaceNotEligible
    from parc.mcp import tools

    service = Service(ServerConfig(data_root=layout))
    with pytest.raises(RaceNotEligible) as e:
        service.store(race)
    assert str(e.value.code.value) == code
    with pytest.raises(RaceNotEligible):
        tools.get_race_state(service, race, 5)


def test_the_race_list_uses_the_same_source(layout, tmp_path):
    import yaml

    from parc.api.app import RaceList

    races_dir = tmp_path / "races"
    races_dir.mkdir()
    rows = [
        {"race_id": r, "year": 2024, "round": i, "event_name": r}
        for i, r in enumerate([BY_COVERAGE, BY_STATUS, BY_ELIGIBILITY, UNKNOWN, MONZA], start=1)
    ]
    (races_dir / "2024.yaml").write_text(yaml.safe_dump({"races": rows}), encoding="utf-8")
    config = ApiConfig(server=ServerConfig(data_root=layout), races_dir=races_dir)
    service = Service(config.server)
    by_id = {e.race_id: e for e in RaceList(config, service).entries()}
    assert by_id[BY_COVERAGE].eligibility == "UNSUPPORTED_RACE_CONDITION"
    assert by_id[BY_COVERAGE].reason == "wet_tyres_used" and by_id[BY_COVERAGE].openable is False
    assert by_id[BY_STATUS].refusal_code == "UNSUPPORTED_RACE_CONDITION"
    assert by_id[BY_ELIGIBILITY].eligibility == "INSUFFICIENT_DATA"
    assert by_id[UNKNOWN].eligibility == "INSUFFICIENT_DATA"  # in no source: as before
    assert by_id[MONZA].eligibility == "ok" and by_id[MONZA].openable is True


def test_a_race_in_no_source_stays_invalid_argument(client, calls):
    for name, r in _requests(client, UNKNOWN).items():
        b = r.json()
        assert r.status_code == 422 and b["code"] == "INVALID_ARGUMENT", (name, b)
        assert "not available" in b["message"], (name, b)
    assert calls == []


def test_a_built_race_in_the_report_is_not_refused(layout):
    service = Service(ServerConfig(data_root=layout))
    assert service.catalogue_verdict("2024_built_cov") is None
    with pytest.raises(ToolFailure):  # no folder, no refusal: not available, as before
        service.store("2024_built_cov")
    assert service.store(MONZA).eligibility == "ok"  # an eligible race is unchanged


def test_a_missing_or_broken_source_changes_nothing(layout):
    (layout.parent.parent / "reports" / "coverage.json").write_text("{not json", encoding="utf-8")
    service = Service(ServerConfig(data_root=layout))
    assert service.catalogue_verdict(BY_COVERAGE) is None
    assert service.catalogue_verdict(BY_STATUS) is not None  # the other sources still answer
    (layout.parent.parent / "reports" / "coverage.json").unlink()
    assert Service(ServerConfig(data_root=layout)).catalogue_verdict(BY_COVERAGE) is None


def test_a_closed_holdout_is_still_out_of_scope_not_the_catalogue_refusal(layout, tmp_path, calls):
    config = ApiConfig(
        server=ServerConfig(data_root=layout, freeze_path=tmp_path / "FREEZE.md"),
        races_dir=tmp_path / "races",
    )
    c = TestClient(create_app(config))
    r = c.get("/api/race/state", params={"race_id": HOLDOUT_REFUSED, "cut_lap": 5})
    assert r.status_code == 422 and r.json()["code"] == "OUT_OF_SCOPE_V1", r.json()
