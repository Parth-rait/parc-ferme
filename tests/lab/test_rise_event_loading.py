"""Loading the bundle with the RISE Motordrome event file (owner decisions, 2026-11-26).

The event's recharge limit is ASSUMED, so the result uses it, is not rule-correct, and names the rule.
"""

import copy
from datetime import date
from pathlib import Path

import yaml

from parc.lab.rules import RuleSet

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"
EVENT_ID = "rise_motordrome_short"
EVENTS = REPO / "config/rules/2026/events"
ON = date(2026, 11, 26)

# Plain values a promoted bundle would carry, so the only non-SOURCED value left is the event's.
PROMOTED = {
    "ERSK_DC_POWER_MAX": {"ers_k_dc_power_max": {"value": 350, "unit": "kW"}},
    "ERSK_CAP_RESTRICTED_SECTORS": {"cap_below_310": {"value": 250, "unit": "kW"}},
    "ES_SOC_SWING": {"max_minus_min_state_of_charge": {"value": 4, "unit": "MJ"}},
    "FUEL_FLOW_PARTIAL_LOAD": {
        "ef_at_or_below_minus50kW": {"value": 380, "unit": "MJ/h"},
        "ef_above_minus50kW": {"formula": "9.78*P + 869", "unit": "MJ/h, P in kW"},
    },
}


def _promoted_bundle(tmp: Path) -> Path:
    items = yaml.safe_load(BUNDLE.read_text(encoding="utf-8"))
    for e in items:
        if e["rule_id"] in PROMOTED:
            e["value"] = copy.deepcopy(PROMOTED[e["rule_id"]])
            e["status"] = "SOURCED_UNVERIFIED"
            e["open_question"] = None
    path = tmp / "bundle.yaml"
    path.write_text(yaml.safe_dump(items, sort_keys=False), encoding="utf-8")
    return path


def test_event_gives_the_8_5_mj_recharge_limit(tmp_path):
    rules = RuleSet.from_bundle(
        _promoted_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=EVENTS
    )
    assert rules.energy.recharge_per_lap_mj == 8.5
    assert rules.energy.reduced_recharge_per_lap_mj is None


def test_result_with_an_assumed_event_value_is_not_rule_correct(tmp_path):
    rules = RuleSet.from_bundle(
        _promoted_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=EVENTS
    )
    assert rules.rule_correct is False
    assert "RECHARGE_LAP_LIMIT" in rules.assumed_rule_ids
    assert rules.provenance["energy.recharge_per_lap_mj"] == ("RECHARGE_LAP_LIMIT", "ASSUMED")


def test_assumed_rule_ids_list_exactly_the_assumed_values_the_loader_reads(tmp_path):
    rules = RuleSet.from_bundle(
        _promoted_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=EVENTS
    )
    # The event's three ASSUMED values are all read by the loader now (rules_bundle.build_rule_set): the recharge
    # limit, the empty restricted-sector list (so the 250 kW cap is not applied) and the 1 s detection gap
    assert rules.assumed_rule_ids == (
        "EVENT_RESTRICTED_SECTORS",
        "OVERTAKE_DETECTION_GAP",
        "RECHARGE_LAP_LIMIT",
    )
    # and each one is used, not just listed
    assert rules.restricted_sectors == ()
    assert rules.restricted_sector_cap_applies is False
    assert rules.overtake_detection_gap_s == 1.0
    assert rules.provenance["overtake_detection_gap_s"] == ("OVERTAKE_DETECTION_GAP", "ASSUMED")
    assert rules.provenance["ers.restricted_sector_cap_kw"] == (
        "EVENT_RESTRICTED_SECTORS",
        "ASSUMED",
    )


def test_without_the_event_the_bundle_value_is_rule_correct(tmp_path):
    rules = RuleSet.from_bundle(_promoted_bundle(tmp_path), on=ON)
    assert rules.energy.recharge_per_lap_mj == 8.5
    assert rules.rule_correct is True
    assert rules.assumed_rule_ids == ()
