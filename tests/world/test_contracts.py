"""World export contract v1: committed JSON Schemas, Pydantic models, and the drift between them.

The JSON Schemas under contracts/jsonschema/v1 are the cross-language source (D25). The models
are written by hand and checked against them: a schema or model change that is not mirrored
fails here (LLD 15.3, "generated TS/Python model drift check").
"""

from __future__ import annotations

import ast
import copy
import json
import math
from pathlib import Path

import jsonschema
import pytest
import referencing
from pydantic import ValidationError

from parc.world import contracts as C

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "contracts" / "jsonschema" / "v1"
BASE_ID = "https://parc-ferme.invalid/contracts/v1/"

# (schema file, model) for every contract the exporter and the Lab touch.
PAIRS = [
    ("common.schema.json#availability", C.Availability),
    ("common.schema.json#hash_ref", C.HashRef),
    ("manifest.schema.json", C.ExportManifest),
    ("laps_row.schema.json", C.LapRow),
    ("pits_row.schema.json", C.PitRow),
    ("race_control_row.schema.json", C.RaceControlRow),
    ("intervals_row.schema.json", C.IntervalRow),
    ("grid_row.schema.json", C.GridRow),
    ("weather_row.schema.json", C.WeatherRow),
    ("trace_row.schema.json", C.TraceRow),
    ("ggv_capability.schema.json", C.GgvCapability),
    ("resource_channel.schema.json", C.ResourceChannel),
]
ROW_FILES = {
    "laps": "laps_row.schema.json",
    "pits": "pits_row.schema.json",
    "race_control": "race_control_row.schema.json",
    "intervals": "intervals_row.schema.json",
    "grid": "grid_row.schema.json",
    "weather": "weather_row.schema.json",
    "traces": "trace_row.schema.json",
}


def load(name: str) -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def schema_files() -> list[str]:
    return sorted(p.name for p in SCHEMA_DIR.glob("*.schema.json"))


# --- a small structural projection of a JSON Schema, so two spellings compare equal ---------------

_BOUNDS = (
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "pattern",
    "minItems",
)


class Resolver:
    """Resolves $ref in a schema document: local '#/...' and cross-file 'name.schema.json#/...'."""

    def __init__(self, root: dict, here: str):
        self.root = root
        self.here = here

    def follow(self, ref: str):
        file_part, _, pointer = ref.partition("#")
        doc, name = (self.root, self.here) if not file_part else (load(file_part), file_part)
        node = doc
        for key in [k for k in pointer.split("/") if k]:
            node = node[key]
        return node, Resolver(doc, name)


def project(node: dict, res: Resolver) -> dict:
    """Reduce a schema node to what matters: types, nullability, enums, bounds, structure."""
    while "$ref" in node:
        extra = {k: v for k, v in node.items() if k != "$ref"}
        target, res = res.follow(node["$ref"])
        node = {**target, **extra}
    if "anyOf" in node or "oneOf" in node:
        branches = node.get("anyOf") or node.get("oneOf")
        live = [b for b in branches if b != {"type": "null"}]
        rest = {k: v for k, v in node.items() if k not in ("anyOf", "oneOf")}
        if len(live) > 1:
            # A union of plain scalar types, spelled as several branches or as a type list
            assert all(set(b) == {"type"} for b in live), f"unsupported union: {node}"
            kinds = {b["type"] for b in live}
            if "number" in kinds:
                kinds.discard("integer")  # an integer is a number
            return {
                "nullable": len(live) < len(branches) or "null" in kinds,
                "type": sorted(kinds - {"null"}),
                **rest,
            }
        assert len(live) == 1, f"only X-or-null unions are allowed in contracts: {node}"
        out = project({**rest, **live[0]}, res)
        out["nullable"] = True
        return out
    out: dict = {"nullable": False}
    types = node.get("type")
    if isinstance(types, list):
        out["nullable"] = "null" in types
        types = [t for t in types if t != "null"]
        if "number" in types:
            types = [t for t in types if t != "integer"]
        types = types[0] if len(types) == 1 else sorted(types)
    if "const" in node:
        out["enum"] = [node["const"]]
    elif "enum" in node:
        if None in node["enum"]:  # an enum that lists null is a nullable enum
            out["nullable"] = True
        out["enum"] = sorted((v for v in node["enum"] if v is not None), key=str)
    else:
        out["type"] = types
    for key in _BOUNDS:
        if key in node:
            out[key] = node[key]
    for key in sorted(k for k in node if k.startswith("x-")):
        out[key] = node[key]
    if types == "object" or "properties" in node:
        props = node.get("properties", {})
        out["properties"] = {k: project(v, res) for k, v in sorted(props.items())}
        out["required"] = sorted(node.get("required", []))
        out["additional"] = (
            project(node["additionalProperties"], res)
            if isinstance(node.get("additionalProperties"), dict)
            else bool(node.get("additionalProperties", True))
        )
    if types == "array":
        out["items"] = project(node["items"], res)
    return out


def model_projection(model) -> dict:
    schema = model.model_json_schema()
    # Pydantic puts nested models in $defs and references them as '#/$defs/Name'.
    return project(schema, Resolver(schema, "<model>"))


def schema_projection(name: str) -> dict:
    file_name, _, anchor = name.partition("#")
    doc = load(file_name)
    node = doc["$defs"][anchor] if anchor else doc
    return project(node, Resolver(doc, file_name))


@pytest.mark.parametrize(("name", "model"), PAIRS, ids=[p[0] for p in PAIRS])
def test_model_matches_committed_schema(name, model):
    assert model_projection(model) == schema_projection(name)


def test_the_drift_projection_would_notice_a_change():
    changed = copy.deepcopy(schema_projection("laps_row.schema.json"))
    changed["properties"]["lap_time_s"]["nullable"] = True
    assert changed != model_projection(C.LapRow)
    changed = copy.deepcopy(schema_projection("laps_row.schema.json"))
    changed["required"].remove("lap_time_s")
    assert changed != model_projection(C.LapRow)
    changed = copy.deepcopy(schema_projection("laps_row.schema.json"))
    changed["properties"]["track_state"]["enum"].append("blue")
    assert changed != model_projection(C.LapRow)


# --- the committed files themselves ----------------------------------------------------------------


def test_index_lists_exactly_the_schema_files():
    index = load("INDEX.json") if (SCHEMA_DIR / "INDEX.json").exists() else None
    assert index is not None
    listed = {entry["file"]: entry for entry in index["schemas"]}
    assert sorted(listed) == schema_files()
    assert index["contract_version"] == C.SCHEMA_VERSION
    for name, entry in listed.items():
        doc = load(name)
        assert doc["$id"] == BASE_ID + name == entry["id"]
        assert entry["version"] == C.SCHEMA_VERSION
        assert entry["kind"] in {"common", "row", "document", "extension"}


@pytest.mark.parametrize("name", schema_files())
def test_every_schema_is_draft_2020_12_and_documented(name):
    doc = load(name)
    assert doc["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert doc["$id"] == BASE_ID + name
    assert doc["title"] and len(doc["description"]) > 40


@pytest.mark.parametrize("table", ROW_FILES)
def test_row_schemas_are_closed_and_make_every_column_explicit(table):
    doc = load(ROW_FILES[table])
    assert doc["type"] == "object" and doc["additionalProperties"] is False
    # Every column is a required key: an unknown value is an explicit null, never an absent key.
    assert sorted(doc["required"]) == sorted(doc["properties"])


@pytest.mark.parametrize("table", ROW_FILES)
def test_every_numeric_column_declares_a_unit_consistent_with_its_name(table):
    props = load(ROW_FILES[table])["properties"]
    for name, prop in props.items():
        flat = json.dumps(prop)
        numeric = '"number"' in flat or '"integer"' in flat
        if "x-unit" not in prop:
            assert not numeric, f"{table}.{name} is numeric and has no x-unit"
            continue
        for suffix, unit in C.UNIT_SUFFIXES.items():
            if name.endswith(suffix):
                assert prop["x-unit"] == unit, f"{table}.{name}: unit must be {unit}"


def test_kw_and_mj_appear_only_in_named_fields():
    for table, file in ROW_FILES.items():
        for name, prop in load(file)["properties"].items():
            unit = prop.get("x-unit")
            if unit in ("kW", "MJ"):
                assert name.endswith(("_kw", "_mj")), f"{table}.{name}"


def test_world_conventions_unit_exceptions_are_the_documented_ones():
    # SI everywhere except: degrees Celsius (aligned with the archived race-table schema, D20) and
    # engine speed in rev/min (the LLD 5.3 column name). Nothing else may leave SI.
    non_si = set()
    for file in ROW_FILES.values():
        for prop in load(file)["properties"].values():
            if "x-unit" in prop:
                non_si.add(prop["x-unit"])
    assert non_si <= {
        "s", "m", "m/s", "m/s^2", "kg", "MJ", "kW", "rad", "1", "none", "degC", "rpm", "laps",
    }  # fmt: skip


# --- LLD 5.2 / 5.3 and the archived race-table schema (D20) ----------------------------------------

LLD_52 = (
    "race_id driver_id lap_number lap_time_s sector_1_s sector_2_s sector_3_s compound_id "
    "tyre_set_id tyre_age_laps fuel_mass_kg energy_start_mj energy_end_mj position track_state "
    "pit_in pit_out damage_state_hash weather_state_id"
).split()
LLD_53 = (
    "race_id driver_id sample_index elapsed_time_s lap_number distance_m speed_mps x_m y_m z_m "
    "yaw_rad roll_rad pitch_rad longitudinal_accel_mps2 lateral_accel_mps2 vertical_accel_mps2 "
    "throttle_fraction brake_fraction steering_input gear engine_rpm ers_deploy_kw ers_harvest_kw "
    "energy_store_mj"
).split()


def test_laps_and_traces_carry_every_lld_column():
    assert set(LLD_52) <= set(C.LapRow.model_fields)
    assert set(LLD_53) <= set(C.TraceRow.model_fields)


# The archived Task 5 columns, typed in by hand from docs/archive/PLAN-2026-11-25.md.
ARCHIVE = {
    "laps": "event session driver team lap lap_time_s compound tyre_age stint pit_in pit_out "
    "track_status is_wet position cum_time_s",
    "pits": "event session driver lap pit_lane_s",
    "intervals": "event session driver lap gap_ahead_s gap_leader_s",
    "race_control": "event session lap track_status",  # the archive calls this table `status`
    "weather": "event session lap rainfall track_temp_c air_temp_c",
    "grid": "event session lap driver team position compound",
}


@pytest.mark.parametrize("table", ARCHIVE)
def test_every_archived_column_is_carried_or_mapped_or_explicitly_dropped(table):
    doc = load(ROW_FILES[table])
    props = doc["properties"]
    mapping = doc["x-archive-column-map"]
    dropped = doc.get("x-archive-not-carried", {})
    for column in ARCHIVE[table].split():
        if column in props:
            continue
        if column in dropped:
            assert dropped[column].strip(), "a dropped archive column needs its reason"
            continue
        target = mapping[column]
        owner, _, name = target.rpartition(".")
        owner_props = load(ROW_FILES[owner])["properties"] if owner else props
        assert name in owner_props, f"{table}: {column} -> {target} is not a column"


def test_mappings_are_also_written_in_the_schema_description():
    for file in ROW_FILES.values():
        doc = load(file)
        assert "archive" in doc["description"].lower()
        for archive_name, target in doc["x-archive-column-map"].items():
            assert archive_name in doc["description"]
            assert target.rpartition(".")[2] in doc["description"]


# --- Pydantic models -------------------------------------------------------------------------------


def test_models_are_frozen_and_forbid_extra_fields(tables):
    row = C.LapRow.model_validate(tables["laps"][0])
    with pytest.raises(ValidationError):
        row.lap_time_s = 1.0
    with pytest.raises(ValidationError):
        C.LapRow.model_validate({**tables["laps"][0], "surprise": 1})


@pytest.mark.parametrize("table", ROW_FILES)
def test_fixture_rows_parse_and_every_missing_key_is_rejected(table, tables):
    model = C.ROW_MODELS[table]
    row = tables[table][0]
    model.model_validate(row)
    for key in row:
        broken = {k: v for k, v in row.items() if k != key}
        with pytest.raises(ValidationError):
            model.model_validate(broken)


def test_non_finite_numbers_are_rejected_not_treated_as_null(tables):
    for bad in (math.nan, math.inf):
        with pytest.raises(ValidationError):
            C.LapRow.model_validate({**tables["laps"][0], "lap_time_s": bad})


def test_unknown_values_are_null_never_zero_and_the_row_says_so(tables):
    row = C.LapRow.model_validate(tables["laps"][0])
    assert row.tyre_set_id is None and row.sector_1_s is None
    with pytest.raises(ValidationError):
        C.LapRow.model_validate({k: v for k, v in tables["laps"][0].items() if k != "tyre_set_id"})


def test_definitional_ranges_are_in_the_models(tables):
    with pytest.raises(ValidationError):
        C.LapRow.model_validate({**tables["laps"][0], "lap_time_s": -1.0})
    with pytest.raises(ValidationError):
        C.TraceRow.model_validate({**tables["traces"][0], "throttle_fraction": 1.2})
    with pytest.raises(ValidationError):
        C.TraceRow.model_validate({**tables["traces"][0], "brake_fraction": -0.1})
    with pytest.raises(ValidationError):
        C.LapRow.model_validate({**tables["laps"][0], "track_state": "blue"})


def test_trace_channels_hold_finite_numbers_or_null(tables):
    row = {**tables["traces"][0], "channels": {"wear": None}}
    C.TraceRow.model_validate(row)
    with pytest.raises(ValidationError):
        C.TraceRow.model_validate({**row, "channels": {"wear": math.nan}})
    with pytest.raises(ValidationError):
        C.TraceRow.model_validate({**row, "channels": {"wear": "high"}})


# manifest ----------------------------------------------------------------------------------------


def test_replay_manifest_parses_and_round_trips(manifest):
    parsed = C.ExportManifest.model_validate(manifest)
    assert parsed.export_kind == "replay" and parsed.provenance.label == "MODELLED"
    assert parsed.model_dump(mode="json") == manifest


def test_capability_manifest_parses_and_has_no_tables(ggv):
    parsed = C.ExportManifest.model_validate(ggv["manifest"])
    assert parsed.export_kind == "capability" and parsed.tables is None


def edit(manifest, path, value):
    node = manifest
    *head, last = path.split(".")
    for key in head:
        node = node[int(key)] if key.isdigit() else node[key]
    node[last] = value
    return manifest


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("provenance.label", "MEASURED"),
        ("provenance.label", "INFERRED"),
        ("provenance.origin", "openf1"),
        ("provenance.caveat", ""),
        ("schema_version", "2.0"),
        ("export_kind", "mixed"),
        ("world_commit", "abc1234"),
        ("world_commit", "unknown"),
        ("conventions_version", "v1"),
        ("conventions_version", "draft-1"),
        ("replay", None),
        ("seed", None),
        ("timestep_s", None),
        ("timestep_s", 0.0),
        ("race_id", None),
        ("tables", None),
        ("exporter.id", ""),
        ("config_hashes.car.hash", "deadbeef"),
    ],
)
def test_replay_manifest_rejects(manifest, path, value):
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(edit(manifest, path, value))


def test_provenance_label_origin_and_caveat_are_all_required(manifest):
    for key in ("label", "origin", "caveat"):
        broken = copy.deepcopy(manifest)
        del broken["provenance"][key]
        with pytest.raises(ValidationError):
            C.ExportManifest.model_validate(broken)


def test_a_config_hash_is_null_only_with_an_availability_reason(manifest):
    manifest["config_hashes"]["car"] = {
        "hash": None,
        "availability": {"status": "not_yet_exported", "reason": "no car config file yet"},
    }
    C.ExportManifest.model_validate(manifest)
    manifest["config_hashes"]["car"]["availability"]["reason"] = None
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)
    manifest["config_hashes"]["car"] = {
        "hash": None,
        "availability": {"status": "available", "reason": None},
    }
    with pytest.raises(ValidationError):  # available means there is a hash
        C.ExportManifest.model_validate(manifest)
    manifest["config_hashes"]["car"] = {
        "hash": "sha256:" + "e" * 64,
        "availability": {"status": "unavailable_in_world", "reason": "n/a"},
    }
    with pytest.raises(ValidationError):  # a hash and "unavailable" contradict each other
        C.ExportManifest.model_validate(manifest)


def test_every_config_hash_slot_is_present(manifest):
    for slot in ("car", "track", "rules", "compound", "driver_style"):
        broken = copy.deepcopy(manifest)
        del broken["config_hashes"][slot]
        with pytest.raises(ValidationError):
            C.ExportManifest.model_validate(broken)


def test_run_linkage_nulls_need_a_reason(manifest):
    manifest["run_linkage"] = {"run_id": None, "request_hash": None, "reason": "standalone CLI run"}
    C.ExportManifest.model_validate(manifest)
    manifest["run_linkage"]["reason"] = None
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


def test_availability_needs_a_reason_unless_available():
    C.Availability(status="available", reason=None)
    C.Availability(status="not_yet_exported", reason="arrives at W3")
    with pytest.raises(ValidationError):
        C.Availability(status="unavailable_in_world", reason=None)
    with pytest.raises(ValidationError):
        C.Availability(status="available", reason="why?")
    with pytest.raises(ValidationError):
        C.Availability(status="partly", reason="x")


def test_nulls_allowed_columns_must_say_what_null_means(manifest):
    col = manifest["tables"]["intervals"]["columns"]["gap_ahead_s"]
    assert col["null_policy"] == "nulls_allowed" and col["null_meaning"]
    col["null_meaning"] = None
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


def test_every_table_is_declared_with_all_seven_names(manifest):
    assert set(C.TABLE_NAMES) == {
        "laps", "pits", "race_control", "intervals", "grid", "weather", "traces",
    }  # fmt: skip
    del manifest["tables"]["pits"]
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


def test_capability_manifest_forbids_tables_and_replay_requires_them(manifest, ggv):
    ggv["manifest"]["tables"] = manifest["tables"]
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(ggv["manifest"])


def test_the_two_families_never_mix(manifest, ggv):
    ggv["manifest"] = manifest  # a replay manifest inside a capability document
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv)


def test_channel_names_may_not_shadow_fixed_trace_columns(manifest):
    manifest["resource_channels"][0]["name"] = "speed_mps"
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


def test_channel_names_are_unique(manifest):
    manifest["resource_channels"].append(copy.deepcopy(manifest["resource_channels"][0]))
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


# resource channel --------------------------------------------------------------------------------


def test_resource_channel_declares_all_eight_properties_and_more(channel):
    parsed = C.ResourceChannel.model_validate(channel)
    for key in (
        "name", "scope", "unit", "sign_convention", "physical_definition", "time_basis",
        "validity", "source", "sampling",
    ):  # fmt: skip
        assert getattr(parsed, key) not in (None, "")


@pytest.mark.parametrize(
    "key", ["name", "scope", "unit", "sign_convention", "physical_definition", "time_basis",
            "validity", "source", "sampling"],
)  # fmt: skip
def test_resource_channel_rejects_a_missing_declaration(channel, key):
    del channel[key]
    with pytest.raises(ValidationError):
        C.ResourceChannel.model_validate(channel)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("scope", "axle"),
        ("time_basis", "whenever"),
        ("name", "Tyre Temp"),
        ("unit", ""),
        ("sign_convention", ""),
        ("physical_definition", ""),
        ("source", ""),
        ("sampling", ""),
        ("wheel", None),  # a tyre channel names its wheel
    ],
)
def test_resource_channel_rejects(channel, key, value):
    channel[key] = value
    with pytest.raises(ValidationError):
        C.ResourceChannel.model_validate(channel)


def test_vehicle_channel_has_no_wheel_and_kw_units_need_kw_names(channel):
    vehicle = {**channel, "name": "battery_energy_mj", "scope": "vehicle", "wheel": None,
               "zone": None, "unit": "MJ"}  # fmt: skip
    C.ResourceChannel.model_validate(vehicle)
    with pytest.raises(ValidationError):
        C.ResourceChannel.model_validate({**vehicle, "wheel": "fl"})
    with pytest.raises(ValidationError):
        C.ResourceChannel.model_validate({**vehicle, "name": "battery_energy"})  # MJ, unnamed
    with pytest.raises(ValidationError):
        C.ResourceChannel.model_validate({**vehicle, "name": "deploy_power", "unit": "kW"})


def test_channel_validity_range_is_ordered(channel):
    channel["validity"] = {"min": 5.0, "max": 1.0, "condition": None}
    with pytest.raises(ValidationError):
        C.ResourceChannel.model_validate(channel)


# g-g-v capability -------------------------------------------------------------------------------


def test_one_dimensional_envelope_parses_and_says_so(ggv):
    doc = C.GgvCapability.model_validate(ggv)
    assert doc.envelope.dimensionality == "lateral_per_speed_only"
    assert doc.envelope.drive_ax_mps2 is None and doc.envelope.lateral_fraction is None
    assert doc.envelope.components.drive_ax_mps2.status == "unavailable_in_world"


def test_two_dimensional_envelope_parses(ggv_2d):
    doc = C.GgvCapability.model_validate(ggv_2d)
    assert doc.envelope.dimensionality == "speed_by_lateral_fraction"


def test_a_one_dimensional_envelope_cannot_pretend_to_be_two_dimensional(ggv):
    ggv["envelope"]["dimensionality"] = "speed_by_lateral_fraction"
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv)


def test_a_two_dimensional_envelope_needs_all_its_tables(ggv_2d):
    ggv_2d["envelope"]["drive_ax_mps2"] = None
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_2d)


def test_unavailable_component_may_not_carry_values_and_available_must(ggv, ggv_2d):
    ggv["envelope"]["drive_ax_mps2"] = [[1.0, 1.0]] * 3
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv)
    ggv_2d["envelope"]["components"]["brake_ax_mps2"] = {
        "status": "not_yet_exported", "reason": "later",
    }  # fmt: skip
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_2d)


def test_lateral_max_must_be_available(ggv):
    ggv["envelope"]["components"]["lateral_max_mps2"] = {
        "status": "not_yet_exported", "reason": "later",
    }  # fmt: skip
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv)


@pytest.mark.parametrize("key", list(C.GgvContext.model_fields))
def test_unpinned_context_key_requires_conservative_flag_and_statement(ggv, key):
    ggv["context"][key] = None
    with pytest.raises(ValidationError):  # context-free without saying so
        C.GgvCapability.model_validate(ggv)
    ggv["conservative_context_free"] = True
    with pytest.raises(ValidationError):  # says so without the statement
        C.GgvCapability.model_validate(ggv)
    ggv["context_free_statement"] = "Lowest-grip combination over the unpinned key; reuse allowed."
    C.GgvCapability.model_validate(ggv)


def test_conservative_flag_without_statement_is_rejected_even_when_fully_pinned(ggv):
    ggv["conservative_context_free"] = True
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv)


def test_extraction_metadata_is_required(ggv):
    for key in ("method", "test_protocol", "uncertainty_coverage_note"):
        broken = copy.deepcopy(ggv)
        broken["extraction"][key] = ""
        with pytest.raises(ValidationError):
            C.GgvCapability.model_validate(broken)


def test_envelope_values_must_be_finite_and_non_negative(ggv):
    ggv["envelope"]["lateral_max_mps2"][1] = math.nan
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv)
    ggv["envelope"]["lateral_max_mps2"][1] = -1.0
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv)


# --- the measured capability form (W1-h) -----------------------------------------------------------------

NEW_CONTEXT_KEYS = {
    "fuel_mass_kg", "vehicle_mass_kg", "tyre_wear_fraction", "tyre_initial_surface_temperature_c",
    "tyre_initial_core_temperature_c", "ers_mode", "ers_store_start_mj", "driver_aid_lateral",
    "driver_aid_straight", "wake", "straight_mode",
}  # fmt: skip


def test_the_three_dimensionalities_are_exactly_these():
    from typing import get_args

    field = C.GgvEnvelope.model_fields["dimensionality"]
    assert set(get_args(field.annotation)) == set(GGV_FORMS_UNDER_TEST)


GGV_FORMS_UNDER_TEST = ("lateral_per_speed_only", "speed_by_lateral_fraction", "per_speed_pure")


def test_the_context_names_what_the_sweep_ran_under():
    assert NEW_CONTEXT_KEYS <= set(C.GgvContext.model_fields)
    # the original context keys stay
    assert {"track_id", "car_id", "compound_id", "setup_id", "aero_mode", "dry"} <= set(
        C.GgvContext.model_fields
    )


def test_per_speed_pure_parses_with_a_dropped_lateral_knot(ggv_pure):
    doc = C.GgvCapability.model_validate(ggv_pure)
    env = doc.envelope
    assert env.dimensionality == "per_speed_pure"
    assert env.lateral_max_mps2 == [20.0, 30.0, None]
    assert env.straight_drive_ax_mps2 == [10.0, 8.0, -0.1]
    assert env.drive_ax_mps2 is None and env.lateral_fraction is None
    assert env.combined_demand is not None and env.combined_demand.status == "ASSUMED"
    dropped = [p for p in env.points if p.status == "dropped"]
    assert [(p.component, p.speed_mps) for p in dropped] == [("lateral_max_mps2", 80.0)]
    assert dropped[0].reason and dropped[0].achieved_mean_speed_mps is None


def test_drive_may_be_negative_where_drag_exceeds_drive_but_brake_may_not(ggv_pure):
    ggv_pure["envelope"]["straight_drive_ax_mps2"][2] = -5.0
    C.GgvCapability.model_validate(ggv_pure)
    ggv_pure["envelope"]["straight_brake_ax_mps2"][0] = -1.0
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)


def test_per_speed_pure_must_declare_the_combined_demand_assumption(ggv_pure):
    ggv_pure["envelope"]["combined_demand"] = None
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)


@pytest.mark.parametrize("form", ["lateral_per_speed_only", "speed_by_lateral_fraction"])
def test_the_other_forms_do_not_declare_a_combined_demand(form):
    from .conftest import make_ggv

    doc = make_ggv(form)
    doc["envelope"]["combined_demand"] = {
        "kind": "friction_ellipse", "exponent": 2.0, "status": "ASSUMED", "note": "x",
    }  # fmt: skip
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(doc)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("kind", "diamond"),
        ("exponent", 0.0),
        ("exponent", -2.0),
        ("status", "MEASURED"),
        ("note", ""),
    ],
)
def test_combined_demand_is_a_declared_assumption(ggv_pure, key, value):
    ggv_pure["envelope"]["combined_demand"][key] = value
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)


def test_per_speed_pure_needs_its_straight_arrays_available(ggv_pure):
    ggv_pure["envelope"]["straight_brake_ax_mps2"] = None
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)
    ggv_pure["envelope"]["components"]["straight_brake_ax_mps2"] = {
        "status": "not_yet_exported", "reason": "later",
    }  # fmt: skip
    with pytest.raises(ValidationError):  # still not honest: the form promises them
        C.GgvCapability.model_validate(ggv_pure)


def test_per_speed_pure_carries_no_two_dimensional_tables(ggv_pure):
    ggv_pure["envelope"]["lateral_fraction"] = [0.0, 1.0]
    ggv_pure["envelope"]["drive_ax_mps2"] = [[1.0, 1.0]] * 3
    ggv_pure["envelope"]["brake_ax_mps2"] = [[1.0, 1.0]] * 3
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)


def test_the_one_dimensional_form_has_no_straight_arrays(ggv):
    ggv["envelope"]["straight_drive_ax_mps2"] = [1.0, 1.0, 1.0]
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv)


def test_a_two_dimensional_envelope_has_no_straight_arrays(ggv_2d):
    ggv_2d["envelope"]["straight_brake_ax_mps2"] = [1.0, 1.0, 1.0]
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_2d)


@pytest.mark.parametrize("name", ["lateral_max_mps2", "straight_drive_ax_mps2"])
def test_a_null_entry_is_not_a_zero(ggv_pure, name):
    """Unknown is null, and the type refuses the usual stand-in."""
    ggv_pure["envelope"][name][0] = None
    C.GgvCapability.model_validate(
        ggv_pure
    )  # a null is allowed by the type; the checker needs its reason
    ggv_pure["envelope"][name][0] = "unknown"
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)


def test_a_measured_point_names_its_achieved_mean_speed(ggv_pure):
    point = ggv_pure["envelope"]["points"][0]
    point["achieved_mean_speed_mps"] = None
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)


def test_a_dropped_point_names_its_reason_and_has_no_mean_speed(ggv_pure):
    point = next(p for p in ggv_pure["envelope"]["points"] if p["status"] == "dropped")
    point["reason"] = None
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)
    point["reason"] = "no steady point"
    point["achieved_mean_speed_mps"] = 79.0
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)


def test_a_combined_point_may_carry_its_achieved_lateral_fraction(ggv_pure):
    ggv_pure["envelope"]["points"].append(
        {
            "component": "straight_drive_ax_mps2",
            "speed_mps": 40.0,
            "target_lateral_fraction": 0.5,
            "achieved_lateral_fraction": 0.43,
            "achieved_mean_speed_mps": 39.8,
            "status": "measured",
            "reason": None,
        }
    )
    C.GgvCapability.model_validate(ggv_pure)
    ggv_pure["envelope"]["points"][-1]["achieved_lateral_fraction"] = 1.5
    with pytest.raises(ValidationError):
        C.GgvCapability.model_validate(ggv_pure)


# --- reconciliation with the real World exporter (W1-d) -------------------------------------------


def test_the_manifest_carries_no_wall_clock(manifest):
    """Same inputs must give byte-identical files, so no timestamp is part of the contract; the run
    store records when a run happened."""
    assert "generated_at_utc" not in C.ExportManifest.model_fields
    assert "generated_at" not in (SCHEMA_DIR / "manifest.schema.json").read_text()
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate({**manifest, "generated_at_utc": "2026-11-26T10:00:00Z"})


def test_versions_are_the_agreed_ones():
    assert C.SCHEMA_VERSION == "1.0"
    assert C.CONVENTIONS_VERSION == "0.1"


def test_world_extension_columns_are_declared_contract_columns():
    assert {"lap_end_elapsed_s", "fuel_end_kg"} <= set(C.LapRow.model_fields)
    assert {"start_distance_m", "start_lateral_offset_m"} <= set(C.GridRow.model_fields)
    assert "source" in C.RaceControlRow.model_fields
    assert {"cumulative_distance_m", "mguk_power_kw"} <= set(C.TraceRow.model_fields)
    # the split stays alongside the signed value
    assert {"ers_deploy_kw", "ers_harvest_kw", "mguk_power_kw"} <= set(C.TraceRow.model_fields)


def test_per_tyre_state_is_a_channel_not_a_fixed_column():
    assert not [
        c for c in C.TraceRow.model_fields if c.startswith(("tyre_", "wheel_", "suspension"))
    ]


def test_speed_and_distance_are_signed(tables):
    # the World holds cars on the grid behind the line (negative distance) and they creep backward
    row = {**tables["traces"][0], "speed_mps": -0.005, "distance_m": -6.0}
    row["cumulative_distance_m"] = -6.0
    C.TraceRow.model_validate(row)
    C.GridRow.model_validate({**tables["grid"][0], "start_distance_m": -14.0})


def test_an_available_column_names_its_source(manifest):
    col = manifest["tables"]["laps"]["columns"]["lap_time_s"]
    assert col["source"]
    col["source"] = None
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


def test_an_unavailable_column_may_have_no_source(manifest):
    col = manifest["tables"]["laps"]["columns"]["tyre_set_id"]
    assert col["source"] is None
    C.ExportManifest.model_validate(manifest)


def test_replay_requires_its_block_and_capability_forbids_it(manifest, ggv):
    replay = manifest["replay"]
    del manifest["replay"]
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)
    ggv["manifest"]["replay"] = copy.deepcopy(replay)
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(ggv["manifest"])


def test_world_parameters_are_required_and_scalar(manifest):
    manifest["replay"]["world_parameters"]["ers_note"] = ["not", "a", "scalar"]
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)
    del manifest["replay"]["world_parameters"]
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


def test_column_order_is_the_same_in_the_schema_and_the_model():
    for table, file in ROW_FILES.items():
        assert list(load(file)["properties"]) == list(C.ROW_MODELS[table].model_fields), table


def test_trace_column_order_is_the_contracts(manifest):
    order = manifest["replay"]["trace"]["columns_order"]
    order[1], order[2] = order[2], order[1]
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


def test_trace_channel_order_is_the_declared_channels(manifest):
    manifest["replay"]["trace"]["channel_order"] = ["something_else"]
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("trace.format", "csv"),
        ("trace.steps_per_sample", 0),
        ("trace.actual_hz", 0.0),
        ("finished", "yes"),
        ("drivers", []),
        ("race_result.sha256", "abc"),
    ],
)
def test_replay_block_rejects(manifest, path, value):
    node = manifest["replay"]
    *head, last = path.split(".")
    for key in head:
        node = node[key]
    node[last] = value
    with pytest.raises(ValidationError):
        C.ExportManifest.model_validate(manifest)


# --- instance validation against the committed schemas (needs the jsonschema package) ------------


def _validator(name: str):
    from referencing.jsonschema import DRAFT202012

    registry = referencing.Registry()
    for file in schema_files():
        doc = load(file)
        registry = registry.with_resource(doc["$id"], DRAFT202012.create_resource(doc))
    return jsonschema.Draft202012Validator(load(name), registry=registry)


@pytest.mark.parametrize("file", schema_files())
def test_committed_schemas_are_valid_2020_12(file):
    jsonschema.Draft202012Validator.check_schema(load(file))


@pytest.mark.parametrize("table", ROW_FILES)
def test_fixture_rows_validate_against_the_committed_row_schemas(table, tables):
    validator = _validator(ROW_FILES[table])
    for row in tables[table]:
        validator.validate(row)
    bad = {**tables[table][0], "surprise": 1}
    assert not validator.is_valid(bad)


def test_fixture_documents_validate_against_the_committed_schemas(manifest, ggv, ggv_2d, ggv_pure):
    _validator("ggv_capability.schema.json").validate(ggv_pure)
    _validator("manifest.schema.json").validate(manifest)
    _validator("ggv_capability.schema.json").validate(ggv)
    _validator("ggv_capability.schema.json").validate(ggv_2d)
    _validator("resource_channel.schema.json").validate(manifest["resource_channels"][0])


def test_committed_schemas_reject_what_the_models_reject(manifest, ggv):
    v = _validator("manifest.schema.json")
    assert not v.is_valid(edit(copy.deepcopy(manifest), "provenance.label", "MEASURED"))
    assert not v.is_valid(edit(copy.deepcopy(manifest), "world_commit", "abc1234"))
    no_tables = edit(copy.deepcopy(manifest), "tables", None)
    assert not v.is_valid(no_tables)  # a replay without tables
    with_tables = copy.deepcopy(ggv["manifest"])
    with_tables["tables"] = manifest["tables"]
    assert not v.is_valid(with_tables)  # a capability with tables
    g = _validator("ggv_capability.schema.json")
    broken = copy.deepcopy(ggv)
    broken["envelope"]["dimensionality"] = "plane"
    assert not g.is_valid(broken)


# --- D25: no rule or physics value in code ---------------------------------------------------------


@pytest.mark.parametrize("module", ["contracts.py", "export_checks.py"])
def test_modules_hold_no_numeric_values_beyond_structural_zero_one_two(module):
    path = ROOT / "src" / "parc" / "world" / module
    if not path.exists():
        pytest.fail(f"{module} does not exist")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    numbers = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, int | float)
        and not isinstance(node.value, bool)
    }
    assert numbers <= {0, 1, 2}, f"unexpected numeric literals in {module}: {sorted(numbers)}"
