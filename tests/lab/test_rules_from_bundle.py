"""RuleSet.from_bundle and load_dry_tyre_rules_from_bundle (W2 T2): the bundle read as rules.

The committed bundle has OPEN values, so a strict read must refuse and name them; reading with
allow_open uses the FIA text candidates recorded in the entry notes and marks the result not rule-correct.
"""

from __future__ import annotations

import copy
from dataclasses import fields
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from parc.lab.rules import (
    BundleDryTyreRules,
    BundleRuleSet,
    OpenRuleError,
    RuleSet,
    load_dry_tyre_rules,
    load_dry_tyre_rules_from_bundle,
)

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"
LEGACY_POWER = REPO / "config/rules/2026/fia-section-c-issue-21.yaml"
LEGACY_TYRES = REPO / "config/rules/2026/fia-section-b-issue-09-dry-tyres.yaml"
ON = date(2026, 11, 26)

# Rules a power RuleSet needs that are still OPEN in the committed bundle. The T12 corrections overlay promoted
# ERSK_DC_POWER_MAX, ES_SOC_SWING and FUEL_FLOW_PARTIAL_LOAD to SOURCED_UNVERIFIED (records C14, C15, C16 in
# config/rules/2026/sources/inventory_corrections_v1.json), so only the restricted-sector cap is left.
NEEDED_OPEN_TODAY = {"ERSK_CAP_RESTRICTED_SECTORS"}
PROMOTED_BY_CORRECTIONS = {"ERSK_DC_POWER_MAX", "ES_SOC_SWING", "FUEL_FLOW_PARTIAL_LOAD"}
# Plain values a promoted entry would carry (written independently of the reader).
PROMOTED: dict[str, Any] = {
    "ERSK_DC_POWER_MAX": {"ers_k_dc_power_max": {"value": 350, "unit": "kW"}},
    "ERSK_CAP_RESTRICTED_SECTORS": {"cap_below_310": {"value": 250, "unit": "kW"}},
    "ES_SOC_SWING": {"max_minus_min_state_of_charge": {"value": 4, "unit": "MJ"}},
    "RECHARGE_REDUCED_7MJ": {"recharge_per_lap_max": {"value": 7, "unit": "MJ"}},
    "FUEL_FLOW_PARTIAL_LOAD": {
        "ef_at_or_below_minus50kW": {"value": 380, "unit": "MJ/h"},
        "ef_above_minus50kW": {"formula": "9.78*P + 869", "unit": "MJ/h, P in kW"},
    },
}


def entries() -> list[dict]:
    return yaml.safe_load(BUNDLE.read_text(encoding="utf-8"))


def write_bundle(tmp: Path, items: list[dict], name: str = "bundle.yaml") -> Path:
    path = tmp / name
    path.write_text(yaml.safe_dump(items, sort_keys=False), encoding="utf-8")
    return path


def promoted_bundle(tmp: Path) -> Path:
    items = entries()
    for e in items:
        if e["rule_id"] in PROMOTED:
            e["value"] = copy.deepcopy(PROMOTED[e["rule_id"]])
            e["status"] = "SOURCED_UNVERIFIED"
            e["open_question"] = None
    return write_bundle(tmp, items)


def test_strict_read_of_the_committed_bundle_refuses_and_names_the_open_rules():
    with pytest.raises(OpenRuleError) as err:
        RuleSet.from_bundle(BUNDLE, on=ON)
    assert NEEDED_OPEN_TODAY <= set(err.value.rule_ids)
    for rid in NEEDED_OPEN_TODAY:
        assert rid in str(err.value)
    assert not PROMOTED_BY_CORRECTIONS & set(err.value.rule_ids), (
        "promoted rules are no longer OPEN"
    )


def test_allow_open_builds_a_result_marked_not_rule_correct():
    rules = RuleSet.from_bundle(BUNDLE, on=ON, allow_open=True)
    assert isinstance(rules, BundleRuleSet)
    assert rules.rule_correct is False
    assert NEEDED_OPEN_TODAY <= set(rules.open_rule_ids)
    assert not PROMOTED_BY_CORRECTIONS & set(rules.open_rule_ids)


def test_a_fully_promoted_bundle_reads_strictly_and_is_rule_correct(tmp_path):
    rules = RuleSet.from_bundle(promoted_bundle(tmp_path), on=ON)
    assert rules.rule_correct is True
    assert rules.open_rule_ids == ()
    assert (
        rules.energy.reduced_recharge_per_lap_mj == 7.0
    )  # promoted; the base limit stays 8.5 unless the event asks
    assert rules.energy.recharge_per_lap_mj == 8.5


def test_bundle_equals_legacy_field_by_field_and_reports_open_provenance(record_property):
    legacy = RuleSet.from_yaml(LEGACY_POWER)
    bundle = RuleSet.from_bundle(BUNDLE, on=ON, allow_open=True)
    mismatches: list[str] = []
    for top in fields(RuleSet):
        a, b = getattr(legacy, top.name), getattr(bundle, top.name)
        for f in fields(a):
            if getattr(a, f.name) != getattr(b, f.name):
                mismatches.append(
                    f"{top.name}.{f.name}: legacy {getattr(a, f.name)!r} bundle {getattr(b, f.name)!r}"
                )
    assert mismatches == []
    # Fields whose bundle value came from an OPEN entry: reported, never silent.
    from_open = sorted(k for k, (rid, status) in bundle.provenance.items() if status == "OPEN")
    record_property("fields_from_open_entries", ", ".join(from_open))
    print("fields the bundle holds only as OPEN candidates:", from_open)
    assert from_open, "the committed bundle is expected to hold some OPEN-sourced fields today"
    assert {bundle.provenance[k][0] for k in from_open} >= NEEDED_OPEN_TODAY
    # the promoted rules are read as sourced values, never as OPEN candidates
    promoted_status = {
        status for k, (rid, status) in bundle.provenance.items() if rid in PROMOTED_BY_CORRECTIONS
    }
    assert promoted_status == {"SOURCED_UNVERIFIED"}
    # The 7 MJ value is OPEN in the bundle and the legacy file has it: that difference must be visible.
    assert bundle.provenance["energy.reduced_recharge_per_lap_mj"][1] == "OPEN"


def test_effective_date_picks_the_entry_in_force(tmp_path):
    items = entries()
    base = next(e for e in items if e["rule_id"] == "RECHARGE_LAP_LIMIT")
    old = copy.deepcopy(base)
    old["effective_to"] = "2026-06-01"
    old["value"]["recharge_per_lap_max"]["value"] = 9.0
    new = copy.deepcopy(base)
    new["effective_from"] = "2026-06-01"
    items = [e for e in items if e["rule_id"] != "RECHARGE_LAP_LIMIT"] + [old, new]
    path = write_bundle(tmp_path, items)
    early = RuleSet.from_bundle(path, on=date(2026, 3, 1), allow_open=True)
    late = RuleSet.from_bundle(path, on=date(2026, 7, 1), allow_open=True)
    assert early.energy.recharge_per_lap_mj == 9.0
    assert late.energy.recharge_per_lap_mj == 8.5


def test_no_entry_in_force_names_the_rule(tmp_path):
    items = entries()
    for e in items:
        if e["rule_id"] == "RECHARGE_LAP_LIMIT":
            e["effective_from"] = "2027-01-01"
    with pytest.raises(OpenRuleError) as err:
        RuleSet.from_bundle(write_bundle(tmp_path, items), on=ON, allow_open=True)
    assert "RECHARGE_LAP_LIMIT" in str(err.value)


def test_two_entries_in_force_for_one_rule_is_an_error(tmp_path):
    items = entries()
    items.append(copy.deepcopy(next(e for e in items if e["rule_id"] == "RECHARGE_LAP_LIMIT")))
    with pytest.raises(ValueError, match="RECHARGE_LAP_LIMIT"):
        RuleSet.from_bundle(write_bundle(tmp_path, items), on=ON, allow_open=True)


def test_qualifying_scope_entries_are_not_used_for_a_race(tmp_path):
    items = entries()
    q = copy.deepcopy(next(e for e in items if e["rule_id"] == "RECHARGE_LAP_LIMIT"))
    q["scope"] = "qualifying"
    q["value"]["recharge_per_lap_max"]["value"] = 4.0
    items = [e for e in items if e["rule_id"] != "RECHARGE_LAP_LIMIT"]
    items += [q, next(e for e in entries() if e["rule_id"] == "RECHARGE_LAP_LIMIT")]
    rules = RuleSet.from_bundle(write_bundle(tmp_path, items), on=ON, allow_open=True)
    assert rules.energy.recharge_per_lap_mj == 8.5


def test_event_file_overrides_a_rule_and_an_assumed_override_is_not_rule_correct(tmp_path):
    bundle = promoted_bundle(tmp_path)
    events = tmp_path / "events"
    events.mkdir()
    (events / "ev1.yaml").write_text(
        yaml.safe_dump(
            {
                "event_id": "ev1",
                "applies_reduced_recharge": False,
                "entries": [
                    {
                        "rule_id": "RECHARGE_LAP_LIMIT",
                        "article": "C5.2.10",
                        "effective_from": "2026-01-01",
                        "effective_to": None,
                        "scope": "race",
                        "value": {"recharge_per_lap_max": {"value": 7.5, "unit": "MJ"}},
                        "status": "ASSUMED",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    plain = RuleSet.from_bundle(bundle, on=ON)
    event = RuleSet.from_bundle(bundle, on=ON, event="ev1", events_dir=events)
    assert plain.energy.recharge_per_lap_mj == 8.5 and plain.rule_correct
    assert event.energy.recharge_per_lap_mj == 7.5
    assert event.rule_correct is False and "RECHARGE_LAP_LIMIT" in event.assumed_rule_ids


def test_event_asking_for_the_reduced_limit_needs_the_7mj_rule(tmp_path):
    items = entries()
    for e in items:
        if e["rule_id"] in PROMOTED and e["rule_id"] != "RECHARGE_REDUCED_7MJ":
            e["value"] = copy.deepcopy(PROMOTED[e["rule_id"]])
            e["status"] = "SOURCED_UNVERIFIED"
    bundle = write_bundle(tmp_path, items)  # 7 MJ still OPEN
    events = tmp_path / "events"
    events.mkdir()
    (events / "ev7.yaml").write_text(
        yaml.safe_dump({"event_id": "ev7", "applies_reduced_recharge": True, "entries": []}),
        encoding="utf-8",
    )
    with pytest.raises(OpenRuleError) as err:
        RuleSet.from_bundle(bundle, on=ON, event="ev7", events_dir=events)
    assert "RECHARGE_REDUCED_7MJ" in str(err.value)


def test_unknown_event_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        RuleSet.from_bundle(promoted_bundle(tmp_path), on=ON, event="nope", events_dir=tmp_path)


def test_existing_loaders_are_untouched():
    legacy = RuleSet.from_yaml(LEGACY_POWER)
    assert not isinstance(legacy, BundleRuleSet)
    assert legacy.for_event(reduced_recharge_applies=True).energy.recharge_per_lap_mj == 7.0


def test_dry_tyres_strict_read_succeeds_now_that_the_two_specification_rule_is_sourced():
    # C17-TYRE_TWO_SPECIFICATIONS_RULE promoted the rule to SOURCED_UNVERIFIED (inventory_corrections_v1.json)
    rules = load_dry_tyre_rules_from_bundle(BUNDLE, on=ON)
    assert rules.rule_correct is True
    assert rules.open_rule_ids == () and rules.assumed_rule_ids == ()
    assert rules.require_two_dry_compounds is True and rules.maximum_dry_sets == 13


def test_dry_tyres_strict_refuses_and_names_the_rule_when_it_is_open(tmp_path):
    items = entries()
    for e in items:
        if e["rule_id"] == "TYRE_TWO_SPECIFICATIONS_RULE":
            e["status"], e["value"] = "OPEN", None
    bundle = write_bundle(tmp_path, items)
    with pytest.raises(OpenRuleError) as err:
        load_dry_tyre_rules_from_bundle(bundle, on=ON)
    assert "TYRE_TWO_SPECIFICATIONS_RULE" in str(err.value)
    # with allow_open there is no candidate to use either, so the refusal stands
    with pytest.raises(OpenRuleError):
        load_dry_tyre_rules_from_bundle(bundle, on=ON, allow_open=True)


def test_dry_tyres_bundle_equals_legacy_and_reports_open_provenance():
    legacy = load_dry_tyre_rules(LEGACY_TYRES)
    bundle = load_dry_tyre_rules_from_bundle(BUNDLE, on=ON, allow_open=True)
    assert isinstance(bundle, BundleDryTyreRules)
    assert bundle.maximum_dry_sets == legacy.maximum_dry_sets
    assert bundle.require_two_dry_compounds == legacy.require_two_dry_compounds
    assert bundle.rule_correct is True
    assert bundle.open_rule_ids == ()
    assert bundle.provenance["require_two_dry_compounds"][1] == "SOURCED_UNVERIFIED"
    assert bundle.provenance["maximum_dry_sets"][1] == "SOURCED_UNVERIFIED"
    assert (
        bundle.status != legacy.status
    )  # the bundle states its own provenance, not the legacy sentence


def test_dry_tyres_alternative_format_uses_its_own_cap():
    alt = load_dry_tyre_rules_from_bundle(
        BUNDLE, on=ON, allow_open=True, competition_format="alternative"
    )
    assert alt.maximum_dry_sets == 12


def test_strict_read_with_the_7mj_rule_open_leaves_the_reduced_limit_unset(tmp_path):
    items = entries()
    for e in items:
        if e["rule_id"] in PROMOTED and e["rule_id"] != "RECHARGE_REDUCED_7MJ":
            e["value"] = copy.deepcopy(PROMOTED[e["rule_id"]])
            e["status"] = "SOURCED_UNVERIFIED"
    rules = RuleSet.from_bundle(write_bundle(tmp_path, items), on=ON)
    assert rules.energy.reduced_recharge_per_lap_mj is None
    with pytest.raises(ValueError):
        rules.for_event(reduced_recharge_applies=True)
