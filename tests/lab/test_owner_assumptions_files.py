"""Owner-decided assumptions for W2 (decided 2026-11-26): the event file and the non-event file.

Every entry is ASSUMED, never SOURCED, and carries decided_by, decided_on and a one-line reason.
The loader (parc.lab.rules_bundle) reads only the event file, so the assumptions file is parsed here.
"""

import math
from datetime import date
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
EVENT = REPO / "config/rules/2026/events/rise_motordrome_short.yaml"
ASSUMPTIONS = REPO / "config/rules/2026/assumptions.yaml"
DECIDED_ON = date(2026, 11, 26)
# decided later than the first set
DECIDED_ON_BY_ID = {
    "ASSUMED_FUEL_ETA_THERMAL": date(2026, 12, 1),
    "ASSUMED_COMPOUND_PROFILES": date(2026, 12, 1),
    "ASSUMED_RACE_START_FUEL": date(2026, 12, 1),
}
PROVENANCE = ("decided_by", "decided_on", "reason")

EVENT_RULE_IDS = {"RECHARGE_LAP_LIMIT", "EVENT_RESTRICTED_SECTORS", "OVERTAKE_DETECTION_GAP"}
ASSUMPTION_RULE_IDS = {
    "ASSUMED_ERS_SPLIT_DEPLOY",
    "ASSUMED_ERS_SPLIT_HARVEST",
    "ASSUMED_COMPOUND_PROFILES",
    "ASSUMED_FUEL_ETA_THERMAL",
    "ASSUMED_RACE_START_FUEL",
    "ASSUMED_FUEL_LHV",
    "ASSUMED_VEHICLE_MASS",
    "DEPLOY_PER_LAP_CAP",
    "ASSUMED_OVERTAKE_EXTRA_IS_RECHARGE",
}


def _load(path: Path) -> dict | list:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _check_provenance(entry: dict) -> None:
    rid = entry["rule_id"]
    assert entry["status"] == "ASSUMED", f"{rid}: status must be ASSUMED"
    assert entry["decided_by"] == "owner", f"{rid}: decided_by must be owner"
    assert date.fromisoformat(str(entry["decided_on"])) == DECIDED_ON_BY_ID.get(rid, DECIDED_ON), (
        f"{rid}: decided_on"
    )
    reason = entry["reason"]
    assert isinstance(reason, str) and reason.strip(), f"{rid}: reason is empty"
    assert "\n" not in reason.strip(), f"{rid}: reason must be one line"


def test_event_file_parses_and_names_its_event():
    doc = _load(EVENT)
    assert doc["event_id"] == "rise_motordrome_short"
    assert doc["applies_reduced_recharge"] is False
    assert isinstance(doc["entries"], list)


def test_event_entries_are_the_owner_values_and_all_assumed():
    entries = _load(EVENT)["entries"]
    assert {e["rule_id"] for e in entries} == EVENT_RULE_IDS
    for e in entries:
        _check_provenance(e)
        assert e["effective_from"] is not None
        assert e["scope"] in ("all", "race")


def test_event_recharge_is_8_5_not_the_7_mj_reduction():
    entries = {e["rule_id"]: e for e in _load(EVENT)["entries"]}
    assert entries["RECHARGE_LAP_LIMIT"]["value"]["recharge_per_lap_max"]["value"] == 8.5


def test_event_detection_gap_is_one_second():
    entries = {e["rule_id"]: e for e in _load(EVENT)["entries"]}
    assert entries["OVERTAKE_DETECTION_GAP"]["value"]["detection_gap"]["value"] == 1


def test_event_has_no_restricted_sectors():
    entries = {e["rule_id"]: e for e in _load(EVENT)["entries"]}
    assert entries["EVENT_RESTRICTED_SECTORS"]["value"] == {"sectors": []}


def test_assumptions_file_parses_and_holds_the_non_event_values():
    entries = _load(ASSUMPTIONS)["entries"]
    assert {e["rule_id"] for e in entries} == ASSUMPTION_RULE_IDS
    for e in entries:
        _check_provenance(e)


def test_assumptions_values_match_the_owner_decisions():
    entries = {e["rule_id"]: e for e in _load(ASSUMPTIONS)["entries"]}
    assert entries["ASSUMED_FUEL_LHV"]["value"]["lhv_mj_per_kg"] == 39.5
    assert entries["ASSUMED_FUEL_ETA_THERMAL"]["value"]["eta_thermal"] == 0.50
    assert entries["ASSUMED_VEHICLE_MASS"]["value"]["car_mass_kg"] == 769
    assert entries["DEPLOY_PER_LAP_CAP"]["value"]["per_lap_deploy_cap"]["value"] == "none"
    extra = entries["ASSUMED_OVERTAKE_EXTRA_IS_RECHARGE"]["value"]["extra_recharge_per_lap_mj"]
    assert extra["value"] == 0.5 and extra["counted_as"] == "recharge"


def test_motor_store_split_keeps_the_round_trip_totals():
    entries = {e["rule_id"]: e for e in _load(ASSUMPTIONS)["entries"]}
    deploy = entries["ASSUMED_ERS_SPLIT_DEPLOY"]["value"]
    harvest = entries["ASSUMED_ERS_SPLIT_HARVEST"]["value"]
    # Equal split: motor = store = sqrt(total). Products are today's World totals.
    assert deploy["motor_efficiency"] == deploy["store_efficiency"]
    assert harvest["motor_efficiency"] == harvest["store_efficiency"]
    assert math.isclose(
        deploy["motor_efficiency"] * deploy["store_efficiency"], 0.95, abs_tol=1e-12
    )
    assert math.isclose(
        harvest["motor_efficiency"] * harvest["store_efficiency"], 0.92, abs_tol=1e-12
    )
