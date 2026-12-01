"""The T12 independent review's corrections, applied to the bundle through a corrections overlay (W2-T1b).

The inventory stays unchanged; config/rules/2026/sources/inventory_corrections_v1.json holds one record per
correction and the builder applies it before writing the bundle. Each record cites the review entry it answers.
"""

import json
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"
INVENTORY = REPO / "config/rules/2026/sources/rule_inventory_v1.json"
OVERLAY = REPO / "config/rules/2026/sources/inventory_corrections_v1.json"
REVIEW = REPO / "config/rules/2026/sources/t12_review_v1.json"

KINDS = {"WRONG", "IMPRECISE", "STATUS_CHANGE", "LEAD_DECISION", "NOTE"}
ALLOWED_CHANGES = {
    "bundle_status",
    "values",
    "pdf_page",
    "conditions_scope",
    "scope",
    "note",
    "question",
    "application_question",
    "append_note",
}
PROMOTED_TO_SOURCED = {
    "ERSK_DC_POWER_MAX",
    "ES_SOC_SWING",
    "FUEL_FLOW_PARTIAL_LOAD",
    "TYRE_TWO_SPECIFICATIONS_RULE",
    "RECHARGE_QUALIFYING_FLOOR",
}


def entries() -> dict[str, dict]:
    items = yaml.safe_load(BUNDLE.read_text(encoding="utf-8"))
    return {e["rule_id"]: e for e in items}


def all_entries() -> list[dict]:
    return yaml.safe_load(BUNDLE.read_text(encoding="utf-8"))


def notes_text(entry: dict) -> str:
    return " | ".join(entry["notes"])


def test_overlay_and_review_copy_exist():
    assert OVERLAY.is_file(), "corrections overlay is missing"
    assert REVIEW.is_file(), "T12 review copy is missing"


def test_each_overlay_record_is_well_formed_and_cites_the_review():
    records = json.loads(OVERLAY.read_text(encoding="utf-8"))
    assert records, "overlay is empty"
    inventory_ids = {r["rule_id"] for r in json.loads(INVENTORY.read_text())["entries"]}
    ids = [r["id"] for r in records]
    assert len(set(ids)) == len(ids), "overlay record ids must be unique"
    for r in records:
        assert r["kind"] in KINDS, r["id"]
        assert r["reason"].strip() and r["evidence"].strip(), r["id"]
        assert set(r["changes"]) <= ALLOWED_CHANGES, f"{r['id']}: unknown change field"
        if "rule_id" in r:
            assert r["rule_id"] in inventory_ids, f"{r['id']}: unknown rule_id"
        else:
            assert "article_prefix" in r, f"{r['id']}: needs rule_id or article_prefix"


def test_status_counts_after_the_corrections():
    counts: dict[str, int] = {}
    for e in all_entries():
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    assert counts == {"SOURCED_UNVERIFIED": 17, "OPEN": 28}


def test_lead_promotions_are_sourced_unverified_with_transcribed_values():
    e = entries()
    assert e["ERSK_DC_POWER_MAX"]["value"]["ers_k_dc_power_max"]["value"] == 350
    assert e["ES_SOC_SWING"]["value"]["max_minus_min_state_of_charge"]["value"] == 4
    assert "formula" in e["FUEL_FLOW_PARTIAL_LOAD"]["value"]["ef_above_minus50kW"]
    # unit-bearing shape like every other transcribed value (C17-TYRE_TWO_SPECIFICATIONS_RULE); the loader reads ["value"]
    spec = e["TYRE_TWO_SPECIFICATIONS_RULE"]["value"]["min_different_dry_specifications"]
    assert spec == {"value": 2, "unit": "dry specifications"}
    for rid in PROMOTED_TO_SOURCED:
        assert e[rid]["status"] == "SOURCED_UNVERIFIED", rid
        assert e[rid]["open_question"] is None, rid


def test_former_questions_moved_to_application_question():
    e = entries()
    assert "C5.2.21" in e["ERSK_DC_POWER_MAX"]["application_question"] or (
        "0.97" in e["ERSK_DC_POWER_MAX"]["application_question"]
    )
    assert "start at" in e["ES_SOC_SWING"]["application_question"]
    assert "engine power" in e["FUEL_FLOW_PARTIAL_LOAD"]["application_question"]
    assert "B6.1.2b" in e["TYRE_TWO_SPECIFICATIONS_RULE"]["application_question"]


def test_every_entry_has_the_application_question_key():
    for e in all_entries():
        assert "application_question" in e, e["rule_id"]


def test_qualifying_floor_is_4_mj_with_the_markup_note():
    e = entries()["RECHARGE_QUALIFYING_FLOOR"]
    assert e["status"] == "SOURCED_UNVERIFIED"
    assert e["value"] == {"recharge_per_lap_min_reduction": {"value": 4, "unit": "MJ"}}
    assert "tracked-change" in notes_text(e)
    assert "cannot show strike-through" not in notes_text(e)


def test_deploy_cap_note_records_the_p63_diagram():
    e = entries()["DEPLOY_PER_LAP_CAP"]
    assert e["status"] == "OPEN" and e["value"] is None
    assert e["source"]["pdf_page"] == 63
    assert "up to 9MJ" in notes_text(e)
    assert "recharge" in notes_text(e).lower()
    assert "no hit" not in notes_text(e)


def test_electrical_dc_and_propulsion_conditions_on_the_normal_and_overtake_caps():
    e = entries()
    for rid in ("ERSK_CAP_NORMAL", "ERSK_CAP_OVERTAKE"):
        assert "electrical DC" in e[rid]["conditions"]["text"], rid
        assert "propulsion only" in e[rid]["conditions"]["text"], rid


def test_imprecise_items_carry_their_application_question_or_note():
    e = entries()
    assert e["ELECTRICAL_TO_MECHANICAL_EFFICIENCY"]["application_question"]
    assert "inverse" in e["ELECTRICAL_TO_MECHANICAL_EFFICIENCY"]["application_question"]
    assert e["MGUK_TORQUE_MAX"]["application_question"]
    assert "C4.7" in e["NOMINAL_TYRE_MASS"]["conditions"]["text"]
    assert "C p193" in notes_text(e["NOMINAL_TYRE_MASS"])
    assert "C5.12.8" in notes_text(e["BOOST_MODE_VS_OVERTAKE"])
    assert "p195" in notes_text(e["BOOST_MODE_VS_OVERTAKE"])
    assert "p65" in notes_text(e["EVENT_SPECIFIC_ADJUSTMENTS"])
    assert "p66" in notes_text(e["OVERTAKE_ENABLE_DISABLE"])
    assert "under braking and in partial load" in e["RECHARGE_DEFINITION"]["open_question"]
    assert "B7.2.1b.iv" in notes_text(e["RECHARGE_REDUCED_7MJ"])


def test_recharge_extra_is_race_scoped():
    assert entries()["RECHARGE_EXTRA_0_5MJ"]["scope"] == "race"


def test_every_c5_entry_carries_the_static_values_note():
    for e in all_entries():
        if e["article"].startswith("C5"):
            assert "C5.1.18" in notes_text(e), e["rule_id"]
            assert "ambient" in notes_text(e), e["rule_id"]


def test_deploy_cap_and_mgu_k_remain_open_or_sourced_as_the_review_says():
    e = entries()
    assert e["DEPLOY_PER_LAP_CAP"]["status"] == "OPEN"
    assert e["MGUK_TORQUE_MAX"]["status"] == "SOURCED_UNVERIFIED"
