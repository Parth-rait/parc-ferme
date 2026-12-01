"""The rules loader reads the owner's assumptions and the event's restricted sectors and detection gap (W2 T2b).

Everything the owner decided on 2026-11-26 is ASSUMED. A result that used any of it is never rule-correct, names
the rule ids, and carries the values. Bundles here are copies with the four OPEN values the loader needs promoted,
so the tests do not depend on how the committed bundle is regenerated.
"""

import copy
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml

from parc.lab.rules import RuleSet, ers_k_cap_kw

REPO = Path(__file__).resolve().parents[2]
RULES = REPO / "config/rules/2026"
BUNDLE = RULES / "fia-2026-rules-bundle.yaml"
EVENTS = RULES / "events"
ASSUMPTIONS = RULES / "assumptions.yaml"
EVENT_ID = "rise_motordrome_short"
ON = date(2026, 11, 26)

PROMOTED = {
    "ERSK_DC_POWER_MAX": {"ers_k_dc_power_max": {"value": 350, "unit": "kW"}},
    "ES_SOC_SWING": {"max_minus_min_state_of_charge": {"value": 4, "unit": "MJ"}},
    "FUEL_FLOW_PARTIAL_LOAD": {
        "ef_at_or_below_minus50kW": {"value": 380, "unit": "MJ/h"},
        "ef_above_minus50kW": {"formula": "9.78*P + 869", "unit": "MJ/h, P in kW"},
    },
}
RESTRICTED = {"cap_below_310": {"value": 250, "unit": "kW"}}
ASSUMPTION_IDS = (
    "ASSUMED_ERS_SPLIT_DEPLOY",
    "ASSUMED_ERS_SPLIT_HARVEST",
    "ASSUMED_COMPOUND_PROFILES",
    "ASSUMED_FUEL_ETA_THERMAL",
    "ASSUMED_RACE_START_FUEL",
    "ASSUMED_FUEL_LHV",
    "ASSUMED_OVERTAKE_EXTRA_IS_RECHARGE",
    "ASSUMED_VEHICLE_MASS",
    "DEPLOY_PER_LAP_CAP",
)


def _bundle(tmp: Path, *, restricted: bool = True, with_assumptions: bool = False) -> Path:
    """A copy of the bundle with the needed values promoted (the restricted-sector cap only if asked)."""
    items = yaml.safe_load(BUNDLE.read_text(encoding="utf-8"))
    for e in items:
        value = PROMOTED.get(e["rule_id"])
        if e["rule_id"] == "ERSK_CAP_RESTRICTED_SECTORS" and restricted:
            value = RESTRICTED
        if value is not None:
            e["value"] = copy.deepcopy(value)
            e["status"] = "SOURCED_UNVERIFIED"
            e["open_question"] = None
    path = tmp / "bundle.yaml"
    path.write_text(yaml.safe_dump(items, sort_keys=False), encoding="utf-8")
    if with_assumptions:
        shutil.copy(ASSUMPTIONS, tmp / "assumptions.yaml")
    return path


DROP = object()


def _event(tmp: Path, **changes) -> Path:
    """The RISE event file with some entries replaced: {rule_id: new value, or DROP to remove the entry}."""
    doc = yaml.safe_load((EVENTS / f"{EVENT_ID}.yaml").read_text(encoding="utf-8"))
    kept = []
    for e in doc["entries"]:
        if e["rule_id"] in changes:
            if changes[e["rule_id"]] is DROP:
                continue
            e = {**e, "value": changes[e["rule_id"]]}
        kept.append(e)
    doc["entries"] = kept
    out = tmp / "events"
    out.mkdir(exist_ok=True)
    (out / f"{EVENT_ID}.yaml").write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return out


# --- the owner's assumptions file -------------------------------------------------------------------------


def test_an_assumptions_file_beside_the_bundle_is_read_and_its_values_exposed(tmp_path):
    rules = RuleSet.from_bundle(_bundle(tmp_path, with_assumptions=True), on=ON)
    got = rules.owner_assumptions
    assert set(got) == set(ASSUMPTION_IDS)
    assert got["ASSUMED_FUEL_LHV"]["value"] == {"lhv_mj_per_kg": 39.5}
    assert got["ASSUMED_VEHICLE_MASS"]["value"] == {"car_mass_kg": 769}
    assert got["DEPLOY_PER_LAP_CAP"]["value"]["per_lap_deploy_cap"]["value"] == "none"
    extra = got["ASSUMED_OVERTAKE_EXTRA_IS_RECHARGE"]["value"]["extra_recharge_per_lap_mj"]
    assert extra == {"value": 0.5, "unit": "MJ", "counted_as": "recharge"}
    deploy = got["ASSUMED_ERS_SPLIT_DEPLOY"]["value"]
    assert deploy["round_trip_product"] == 0.95
    assert got["ASSUMED_ERS_SPLIT_HARVEST"]["value"]["round_trip_product"] == 0.92


def test_each_assumption_carries_who_when_why_and_the_article(tmp_path):
    rules = RuleSet.from_bundle(_bundle(tmp_path, with_assumptions=True), on=ON)
    for rid, item in rules.owner_assumptions.items():
        assert item["decided_by"] == "owner", rid
        assert str(item["decided_on"]) == (
            "2026-12-01"
            if rid
            in ("ASSUMED_FUEL_ETA_THERMAL", "ASSUMED_COMPOUND_PROFILES", "ASSUMED_RACE_START_FUEL")
            else "2026-11-26"
        ), rid
        assert item["reason"].strip() and item["article"].strip(), rid


def test_a_run_using_the_assumptions_is_never_rule_correct(tmp_path):
    rules = RuleSet.from_bundle(
        _bundle(tmp_path, with_assumptions=True), on=ON, uses_assumptions=ASSUMPTION_IDS
    )
    assert rules.rule_correct is False
    assert set(ASSUMPTION_IDS) <= set(rules.assumed_rule_ids)
    assert rules.assumed_rule_ids == tuple(sorted(rules.assumed_rule_ids))


def test_assumptions_the_run_does_not_use_are_exposed_but_not_counted(tmp_path):
    # The file is read and its values are available, but only the ids the caller says the run consumes make the
    # result not rule-correct (W2 T6: an assumption counts as used only when the run actually uses it)
    rules = RuleSet.from_bundle(_bundle(tmp_path, with_assumptions=True), on=ON)
    assert set(rules.owner_assumptions) == set(ASSUMPTION_IDS)
    assert rules.assumed_rule_ids == ()
    assert rules.rule_correct is True


def test_only_the_named_assumptions_are_counted(tmp_path):
    used = ("ASSUMED_ERS_SPLIT_DEPLOY", "DEPLOY_PER_LAP_CAP")
    rules = RuleSet.from_bundle(
        _bundle(tmp_path, with_assumptions=True), on=ON, uses_assumptions=used
    )
    assert rules.assumed_rule_ids == tuple(sorted(used))
    assert rules.rule_correct is False
    assert "ASSUMED_FUEL_LHV" in rules.owner_assumptions  # still exposed


def _mk(path):
    path.mkdir()
    return path


def test_using_an_assumption_the_file_does_not_hold_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="ASSUMED_NOT_THERE"):
        RuleSet.from_bundle(
            _bundle(tmp_path, with_assumptions=True), on=ON, uses_assumptions=("ASSUMED_NOT_THERE",)
        )
    # and with no assumptions file at all, naming one is an error too, never silently ignored
    with pytest.raises(ValueError, match="ASSUMED_FUEL_LHV"):
        RuleSet.from_bundle(
            _bundle(_mk(tmp_path / "none")), on=ON, uses_assumptions=("ASSUMED_FUEL_LHV",)
        )


def test_an_explicit_assumptions_path_is_used(tmp_path):
    bundle = _bundle(tmp_path)  # no assumptions.yaml beside it
    assert RuleSet.from_bundle(bundle, on=ON).rule_correct is True
    rules = RuleSet.from_bundle(
        bundle, on=ON, assumptions_path=ASSUMPTIONS, uses_assumptions=ASSUMPTION_IDS
    )
    assert rules.rule_correct is False
    assert set(rules.owner_assumptions) == set(ASSUMPTION_IDS)


def test_without_an_assumptions_file_nothing_changes(tmp_path):
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON)
    assert rules.owner_assumptions == {}
    assert rules.assumed_rule_ids == ()
    assert rules.rule_correct is True
    assert rules.overtake_detection_gap_s is None
    assert rules.restricted_sector_cap_applies is True
    assert rules.restricted_sectors is None


def test_an_explicit_path_that_does_not_exist_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="assumptions"):
        RuleSet.from_bundle(_bundle(tmp_path), on=ON, assumptions_path=tmp_path / "nope.yaml")


def _write_assumptions(tmp: Path, mutate) -> Path:
    doc = yaml.safe_load(ASSUMPTIONS.read_text(encoding="utf-8"))
    mutate(doc)
    path = tmp / "assumptions.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["entries"][0].update(status="SOURCED_UNVERIFIED"),
        lambda d: d["entries"][1].update(status="OPEN"),
        lambda d: d["entries"][2].pop("value"),
        lambda d: d["entries"][2].pop("rule_id"),
        lambda d: d["entries"].append(copy.deepcopy(d["entries"][0])),  # a duplicate id
        lambda d: d.pop("entries"),
        lambda d: d.update(entries="not a list"),
    ],
    ids=["sourced", "open", "no_value", "no_id", "duplicate", "no_entries", "bad_entries"],
)
def test_an_assumptions_file_must_be_all_assumed_and_well_formed(tmp_path, mutate):
    (tmp_path / "x").mkdir()
    bad = _write_assumptions(tmp_path / "x", mutate)
    with pytest.raises(ValueError, match="assumptions"):
        RuleSet.from_bundle(_bundle(tmp_path), on=ON, assumptions_path=bad)


def test_the_assumptions_are_not_confused_with_the_bundles_own_open_entry(tmp_path):
    # DEPLOY_PER_LAP_CAP is OPEN in the bundle and ASSUMED 'none' in the owner's file: recorded, not read as a bundle value
    rules = RuleSet.from_bundle(
        _bundle(tmp_path, with_assumptions=True), on=ON, uses_assumptions=ASSUMPTION_IDS
    )
    assert "DEPLOY_PER_LAP_CAP" in rules.assumed_rule_ids
    assert rules.provenance.get("energy.recharge_per_lap_mj") == (
        "RECHARGE_LAP_LIMIT",
        "SOURCED_UNVERIFIED",
    )


# --- restricted sectors ---------------------------------------------------------------------------------


def test_an_event_with_no_restricted_sectors_means_the_250_kw_cap_does_not_apply(tmp_path):
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=EVENTS)
    assert rules.restricted_sectors == ()
    assert rules.restricted_sector_cap_applies is False
    # asking for the restricted cap changes nothing: no sector is restricted at this event
    for speed in (100.0, 250.0, 305.0, 330.0):
        assert ers_k_cap_kw(speed, restricted_race_sector=True, rules=rules) == ers_k_cap_kw(
            speed, rules=rules
        )
    assert ers_k_cap_kw(250.0, restricted_race_sector=True, rules=rules) == pytest.approx(350.0)
    assert ers_k_cap_kw(250.0, restricted_race_sector=True, overtake=True, rules=rules) == (
        pytest.approx(350.0)
    )


def test_that_is_recorded_as_assumed_and_makes_the_result_not_rule_correct(tmp_path):
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=EVENTS)
    assert "EVENT_RESTRICTED_SECTORS" in rules.assumed_rule_ids
    assert rules.rule_correct is False
    for name in ("restricted_sector_cap_kw", "restricted_sector_apply_below_kph"):
        assert rules.provenance[f"ers.{name}"] == ("EVENT_RESTRICTED_SECTORS", "ASSUMED")


def test_with_no_restricted_sectors_the_bundles_open_cap_is_not_needed(tmp_path):
    # ERSK_CAP_RESTRICTED_SECTORS stays OPEN in this bundle; a strict read still works because no sector is restricted
    bundle = _bundle(tmp_path, restricted=False)
    rules = RuleSet.from_bundle(bundle, on=ON, event=EVENT_ID, events_dir=EVENTS)
    assert rules.restricted_sector_cap_applies is False
    assert "ERSK_CAP_RESTRICTED_SECTORS" not in rules.open_rule_ids


def test_without_the_event_the_cap_is_needed_and_applies(tmp_path):
    from parc.lab.rules import OpenRuleError

    with pytest.raises(OpenRuleError) as err:
        RuleSet.from_bundle(_bundle(tmp_path, restricted=False), on=ON)
    assert "ERSK_CAP_RESTRICTED_SECTORS" in err.value.rule_ids
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON)
    assert rules.restricted_sector_cap_applies is True
    assert ers_k_cap_kw(250.0, restricted_race_sector=True, rules=rules) == pytest.approx(250.0)
    assert ers_k_cap_kw(250.0, rules=rules) == pytest.approx(350.0)


def test_an_event_that_lists_restricted_sectors_keeps_the_cap(tmp_path):
    events = _event(tmp_path, EVENT_RESTRICTED_SECTORS={"sectors": ["S2", "S5"]})
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=events)
    assert rules.restricted_sectors == ("S2", "S5")
    assert rules.restricted_sector_cap_applies is True
    assert ers_k_cap_kw(250.0, restricted_race_sector=True, rules=rules) == pytest.approx(250.0)
    assert "EVENT_RESTRICTED_SECTORS" in rules.assumed_rule_ids
    assert rules.provenance["ers.restricted_sector_cap_kw"][0] == "ERSK_CAP_RESTRICTED_SECTORS"


def test_listed_sectors_still_need_the_bundles_cap(tmp_path):
    from parc.lab.rules import OpenRuleError

    events = _event(tmp_path, EVENT_RESTRICTED_SECTORS={"sectors": ["S2"]})
    with pytest.raises(OpenRuleError) as err:
        RuleSet.from_bundle(
            _bundle(tmp_path, restricted=False), on=ON, event=EVENT_ID, events_dir=events
        )
    assert "ERSK_CAP_RESTRICTED_SECTORS" in err.value.rule_ids


@pytest.mark.parametrize(
    "bad", [None, "none", {"sectors": "S2"}, {"sectors": [1]}, {"nope": []}, {}]
)
def test_a_malformed_restricted_sectors_value_is_refused(tmp_path, bad):
    events = _event(tmp_path, EVENT_RESTRICTED_SECTORS=bad)
    with pytest.raises(ValueError, match="EVENT_RESTRICTED_SECTORS"):
        RuleSet.from_bundle(_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=events)


def test_an_event_that_does_not_mention_sectors_leaves_the_bundle_in_charge(tmp_path):
    events = _event(tmp_path, EVENT_RESTRICTED_SECTORS=DROP)
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=events)
    assert rules.restricted_sector_cap_applies is True
    assert rules.restricted_sectors is None
    assert "EVENT_RESTRICTED_SECTORS" not in rules.assumed_rule_ids


# --- detection gap ------------------------------------------------------------------------------------


def test_the_event_detection_gap_is_a_field_in_seconds(tmp_path):
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=EVENTS)
    assert rules.overtake_detection_gap_s == 1.0
    assert isinstance(rules.overtake_detection_gap_s, float)
    assert "OVERTAKE_DETECTION_GAP" in rules.assumed_rule_ids
    assert rules.provenance["overtake_detection_gap_s"] == ("OVERTAKE_DETECTION_GAP", "ASSUMED")


def test_without_an_event_the_detection_gap_is_unknown_not_invented(tmp_path):
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON)
    assert rules.overtake_detection_gap_s is None
    assert "overtake_detection_gap_s" not in rules.provenance
    assert "OVERTAKE_DETECTION_GAP" not in rules.assumed_rule_ids


def test_an_open_detection_gap_does_not_refuse_the_read(tmp_path):
    # the bundle entry is OPEN with no value; nothing in the RuleSet needs it
    rules = RuleSet.from_bundle(_bundle(tmp_path), on=ON, allow_open=True)
    assert rules.overtake_detection_gap_s is None


@pytest.mark.parametrize(
    "bad",
    [
        {"detection_gap": {"value": 1, "unit": "ms"}},
        {"detection_gap": {"value": -1, "unit": "s"}},
        {"detection_gap": {"value": "1", "unit": "s"}},
        {"detection_gap": {"value": float("nan"), "unit": "s"}},
        {"detection_gap": {"value": 1}},
        {"gap": {"value": 1, "unit": "s"}},
        {"detection_gap": {"value": True, "unit": "s"}},
    ],
)
def test_a_malformed_detection_gap_is_refused(tmp_path, bad):
    events = _event(tmp_path, OVERTAKE_DETECTION_GAP=bad)
    with pytest.raises(ValueError, match="OVERTAKE_DETECTION_GAP"):
        RuleSet.from_bundle(_bundle(tmp_path), on=ON, event=EVENT_ID, events_dir=events)


# --- all together -----------------------------------------------------------------------------------------


def test_event_and_assumptions_together_name_every_assumed_rule(tmp_path):
    rules = RuleSet.from_bundle(
        _bundle(tmp_path, with_assumptions=True),
        on=ON,
        event=EVENT_ID,
        events_dir=EVENTS,
        uses_assumptions=ASSUMPTION_IDS,
    )
    assert rules.assumed_rule_ids == tuple(
        sorted(
            {
                "RECHARGE_LAP_LIMIT",
                "EVENT_RESTRICTED_SECTORS",
                "OVERTAKE_DETECTION_GAP",
                *ASSUMPTION_IDS,
            }
        )
    )
    assert rules.rule_correct is False
    assert rules.energy.recharge_per_lap_mj == 8.5
