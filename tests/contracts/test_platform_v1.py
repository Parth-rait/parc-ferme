"""Platform contract v1: schemas, golden fixtures, negative cases and the label mapping.

Reads only contracts/platform/v1 (no outputs/, no network). Runs on the HPC, where jsonschema 4.26
and referencing are installed in ~/envs/parc-full. Every fixture is validated against its schema;
the negative cases check that the contract rejects a missing evidence_class, a merged or missing
status, and an invalid mode, hash or ID.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "contracts" / "platform" / "v1"
FIXTURES = V1 / "fixtures"

FIXTURE_SCHEMA = {
    "run_manifest_world_w6_catalunya.json": "run_manifest",
    "run_manifest_lab_rl_pit_2026-12-04_long.json": "run_manifest",
    "run_manifest_lab_w5_monza_infeasible.json": "run_manifest",
    "session_track_a_2024_monza.json": "session",
    "run_request_world_w6_catalunya.json": "run_request",
}

EXPECTED_SCHEMAS = {
    "common", "team", "vehicle", "vehicle_config", "track_version", "session", "dataset",
    "run_request", "run_manifest", "artifact_manifest", "physics_variable", "variable_value",
    "validation_result", "compute_job",
}
EVIDENCE_CLASSES = {
    "MEASURED", "INFERRED", "MODELLED", "ASSUMED", "CITED", "DOCUMENTED", "ILLUSTRATIVE",
    "SCREENSHOT", "SYNTHETIC",
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


SCHEMAS = {p.name.removesuffix(".schema.json"): _load(p) for p in sorted(V1.glob("*.schema.json"))}
REGISTRY = Registry().with_resources(
    (s["$id"], Resource.from_contents(s, default_specification=DRAFT202012)) for s in SCHEMAS.values()
)
COMMON = SCHEMAS["common"]["$defs"]


def _errors(schema_name: str, doc: dict) -> list:
    validator = Draft202012Validator(SCHEMAS[schema_name], registry=REGISTRY)
    return list(validator.iter_errors(doc))


def _w5() -> dict:
    return _load(FIXTURES / "run_manifest_lab_w5_monza_infeasible.json")


def _w6() -> dict:
    return _load(FIXTURES / "run_manifest_world_w6_catalunya.json")


# --- schemas -----------------------------------------------------------------------------------

def test_schema_set_is_complete():
    assert set(SCHEMAS) == EXPECTED_SCHEMAS


@pytest.mark.parametrize("name", sorted(EXPECTED_SCHEMAS))
def test_schema_is_valid_draft_2020_12(name):
    schema = SCHEMAS[name]
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == f"https://parc-ferme.invalid/contracts/platform/v1/{name}.schema.json"


def test_evidence_class_union_is_exactly_the_nine_labels():
    assert set(COMMON["evidence_class"]["enum"]) == EVIDENCE_CLASSES


def test_three_status_enums_are_separate_and_disjoint():
    execution = set(COMMON["execution_status"]["enum"])
    assessment = set(COMMON["assessment"]["enum"])
    verdict = set(COMMON["verdict"]["enum"])
    assert execution == {"CREATED", "QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED", "PARTIAL"}
    assert assessment == {"UNKNOWN", "FEASIBLE", "INFEASIBLE", "NOT_APPLICABLE"}
    assert verdict == {"NOT_REVIEWED", "ACCEPTED", "REJECTED", "ACCEPTED_WITH_CAVEAT"}
    assert not (execution & assessment) and not (execution & verdict) and not (assessment & verdict)


def test_mode_is_separate_enum():
    assert set(COMMON["mode"]["enum"]) == {"EX_ANTE", "EX_POST", "NOT_APPLICABLE"}


def test_unit_enum_is_si_only():
    units = set(COMMON["unit_si"]["enum"])
    assert not units & {"MJ", "degC", "km/h", "psi", "mm", "kW", "percent"}
    assert {"s", "m", "m/s", "1/m", "K", "kg"} <= units


# --- golden fixtures ---------------------------------------------------------------------------

@pytest.mark.parametrize("fixture", sorted(FIXTURE_SCHEMA))
def test_golden_fixture_validates_against_its_schema(fixture):
    doc = _load(FIXTURES / fixture)
    errors = _errors(FIXTURE_SCHEMA[fixture], doc)
    assert not errors, [e.message for e in errors]


@pytest.mark.parametrize("fixture", sorted(FIXTURE_SCHEMA))
def test_golden_fixture_names_its_source(fixture):
    doc = _load(FIXTURES / fixture)
    assert doc["notes"].startswith("Source:"), fixture


def test_every_fixture_has_a_schema_entry_and_exists():
    # Hidden names are editor or rsync temp files, not fixtures.
    on_disk = {p.name for p in FIXTURES.glob("*.json") if not p.name.startswith(".")}
    assert on_disk == set(FIXTURE_SCHEMA)


def test_w5_fixture_keeps_three_statuses_separate():
    doc = _w5()
    assert doc["status"] == {"execution": "SUCCEEDED", "assessment": "INFEASIBLE", "verdict": "NOT_REVIEWED"}
    failed = [c for c in doc["checks"] if c["passed"] is False]
    assert len(failed) == 3


def test_w5_fixture_checks_agree_with_feasible_flag():
    doc = _w5()
    assert doc["status"]["assessment"] == "INFEASIBLE"
    assert any(c["passed"] is False for c in doc["checks"])


# --- negative cases ----------------------------------------------------------------------------

def test_missing_evidence_class_fails():
    doc = _w5()
    del doc["provenance"]["evidence_class"]
    errors = _errors("run_manifest", doc)
    assert any("'evidence_class' is a required property" in e.message for e in errors)


def test_empty_evidence_class_fails():
    doc = _w5()
    doc["provenance"]["evidence_class"] = []
    assert _errors("run_manifest", doc)


def test_unknown_evidence_class_fails():
    doc = _w5()
    doc["provenance"]["evidence_class"] = ["MEASURED_ISH"]
    assert _errors("run_manifest", doc)


def test_merged_status_key_fails():
    doc = _w5()
    doc["status_merged"] = "SUCCEEDED_INFEASIBLE"
    assert _errors("run_manifest", doc)


def test_flat_status_string_fails():
    doc = _w5()
    doc["status"] = "INFEASIBLE"
    assert _errors("run_manifest", doc)


def test_status_missing_one_axis_fails():
    doc = _w5()
    del doc["status"]["verdict"]
    assert _errors("run_manifest", doc)


def test_feasible_in_execution_fails():
    doc = _w5()
    doc["status"]["execution"] = "FEASIBLE"
    assert _errors("run_manifest", doc)


def test_succeeded_in_assessment_fails():
    doc = _w5()
    doc["status"]["assessment"] = "SUCCEEDED"
    assert _errors("run_manifest", doc)


def test_verdict_accepted_in_execution_fails():
    doc = _w5()
    doc["status"]["execution"] = "ACCEPTED"
    assert _errors("run_manifest", doc)


def test_lowercase_mode_fails():
    doc = _w5()
    doc["mode"] = "ex_ante"
    assert _errors("run_manifest", doc)


def test_hash_without_prefix_fails():
    doc = _w6()
    doc["config_inputs"]["track"]["hash"] = "250dd66b59f1cd8038e7b402e1389da5fc97219b53b70468a719347e9300f13d"
    assert _errors("run_manifest", doc)


def test_null_hash_marked_available_fails():
    doc = _w6()
    doc["config_inputs"]["track"]["hash"] = None
    assert _errors("run_manifest", doc)


def test_null_value_without_reason_fails():
    doc = _w6()
    doc["seed"] = {"value": None, "reason": None}
    assert _errors("run_manifest", doc)


def test_run_id_with_wrong_prefix_or_invalid_crockford_char_fails():
    doc = _w5()
    doc["run_id"] = "ses_" + "01M92FPNH0DQ0T8T9SPC5601GB"
    assert _errors("run_manifest", doc)
    doc = _w5()
    doc["run_id"] = "run_" + "I" * 26
    assert _errors("run_manifest", doc)


def test_status_rejected_is_not_a_verdict():
    doc = _w5()
    doc["status"]["verdict"] = "REJECTED"
    assert not _errors("run_manifest", doc)
    doc["status"]["execution"] = "REJECTED"
    assert _errors("run_manifest", doc)


# --- label mapping -----------------------------------------------------------------------------

MAPPING = _load(V1 / "label_mapping.json")
ROW_KEYS = {"system", "source", "field", "native_value", "platform_axis", "platform_value", "preserved_as", "notes"}
AXIS_ENUMS = {
    "evidence_class": set(COMMON["evidence_class"]["enum"]),
    "mode": set(COMMON["mode"]["enum"]),
    "execution": set(COMMON["execution_status"]["enum"]),
    "assessment": set(COMMON["assessment"]["enum"]),
    "verdict": set(COMMON["verdict"]["enum"]),
    "run.kind": set(SCHEMAS["run_manifest"]["properties"]["kind"]["enum"]),
    "fidelity": set(SCHEMAS["run_manifest"]["properties"]["fidelity"]["enum"]) - {None},
    "availability.status": set(COMMON["availability_status"]["enum"]),
}
SOURCE_SYSTEMS = {"track_a", "w8", "runs_api", "site", "world", "learn", "w5", "platform"}


def test_every_mapping_row_has_the_full_shape():
    assert MAPPING["rows"]
    for row in MAPPING["rows"]:
        assert set(row) == ROW_KEYS, row
        assert row["native_value"] and row["preserved_as"], row


def test_every_platform_value_is_in_its_axis_enum():
    for row in MAPPING["rows"]:
        axis, value = row["platform_axis"], row["platform_value"]
        if axis == "none":
            assert value is None, row
        elif axis == "engine.name":
            assert value == row["native_value"], row
        else:
            assert axis in AXIS_ENUMS, row
            assert value in AXIS_ENUMS[axis], row


def test_mapping_covers_every_source_system():
    systems = {row["system"] for row in MAPPING["rows"]}
    assert SOURCE_SYSTEMS <= systems


def test_every_evidence_class_is_reachable_from_a_native_label():
    reached = {row["platform_value"] for row in MAPPING["rows"] if row["platform_axis"] == "evidence_class"}
    assert reached == EVIDENCE_CLASSES


def test_only_the_platform_system_sets_a_verdict():
    for row in MAPPING["rows"]:
        if row["platform_axis"] == "verdict":
            assert row["system"] == "platform", row


def test_w8_rejected_maps_to_failed_execution_not_verdict():
    rows = [r for r in MAPPING["rows"] if r["system"] == "w8" and r["native_value"] == "REJECTED"]
    assert len(rows) == 1
    assert rows[0]["platform_axis"] == "execution"
    assert rows[0]["platform_value"] == "FAILED"


def test_w8_run_status_has_every_native_value_once():
    native = [r["native_value"] for r in MAPPING["rows"] if r["system"] == "w8" and r["field"] == "RunStatus"]
    assert sorted(native) == sorted(
        ["QUEUED", "VALIDATING", "RUNNING", "EXPORTING", "VERIFYING", "COMPLETED", "FAILED", "REJECTED", "CANCELLED"]
    )


# --- optional native fields (examples/, not golden fixtures: the platform seeder reads fixtures/ only) ----------

def test_variable_value_native_fields_validate_and_are_optional():
    doc = _load(V1 / "examples" / "variable_value_native_fields.json")
    errors = _errors("variable_value", doc)
    assert not errors, [e.message for e in errors]
    assert doc["native_value"] == 1049.4 and doc["native_unit"] == "km/h"
    without = {k: v for k, v in doc.items() if k not in ("native_value", "native_unit")}
    assert not _errors("variable_value", without)
