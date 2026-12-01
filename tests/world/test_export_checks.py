"""Export validators: every check has a passing fixture and a negative fixture."""

from __future__ import annotations

import copy
import math

import pytest

from parc.world import export_checks as X

from .conftest import rehash_context  # noqa: E402

OTHER_COMMIT = "fedcba9876543210fedcba9876543210fedcba98"
HASH_D = "sha256:" + "d" * 64


def codes(findings) -> set[str]:
    return {f.code for f in findings}


SETTINGS = X.ExportCheckSettings(distance_backstep_tolerance_m=0.001)


def run(manifest, tables, settings=SETTINGS):
    return X.check_replay_export(manifest, tables, settings)


# --- the happy path ---------------------------------------------------------------------------------


def test_a_clean_replay_export_has_no_findings(manifest, tables):
    assert run(manifest, tables) == []


def test_a_clean_capability_export_has_no_findings(ggv, ggv_2d):
    assert X.check_capability_export(ggv) == []
    assert X.check_capability_export(ggv_2d) == []


def test_assert_valid_raises_with_every_finding(manifest, tables):
    tables["laps"][0]["lap_time_s"] = -1.0
    tables["grid"][1]["driver_id"] = "DRV1"
    with pytest.raises(X.ExportCheckError) as err:
        X.assert_valid(run(manifest, tables))
    assert {f.code for f in err.value.findings} >= {"out_of_range", "duplicate_key"}
    assert "out_of_range" in str(err.value)
    X.assert_valid([])


# --- the two families never mix ---------------------------------------------------------------------


def test_capability_manifest_is_refused_by_the_replay_check(ggv, tables):
    assert "wrong_export_kind" in codes(run(ggv["manifest"], tables))


def test_replay_manifest_is_refused_by_the_capability_check(ggv, manifest):
    ggv["manifest"] = manifest
    assert "wrong_export_kind" in codes(X.check_capability_export(ggv))


# --- manifest ---------------------------------------------------------------------------------------


def test_invalid_manifest_is_reported_not_raised(manifest, tables):
    manifest["provenance"]["label"] = "MEASURED"
    found = run(manifest, tables)
    assert codes(found) == {"manifest_invalid"}
    assert "provenance" in found[0].message


def test_manifest_that_is_not_a_mapping_is_reported(tables):
    assert codes(run("nope", tables)) == {"manifest_invalid"}


# --- table presence, row schema, row counts ---------------------------------------------------------


def test_missing_table_is_reported(manifest, tables):
    del tables["pits"]
    assert "table_missing" in codes(run(manifest, tables))


def test_unknown_table_is_reported(manifest, tables):
    tables["telemetry"] = []
    assert "unknown_table" in codes(run(manifest, tables))


def test_row_count_must_match_the_declaration(manifest, tables):
    tables["laps"].pop()
    found = run(manifest, tables)
    assert "row_count_mismatch" in codes(found)
    assert any(f.table == "laps" for f in found)


def test_missing_column_in_a_row_is_reported_with_its_row(manifest, tables):
    del tables["laps"][2]["tyre_age_laps"]
    found = [f for f in run(manifest, tables) if f.code == "missing_column"]
    assert found and found[0].table == "laps" and found[0].row == 2
    assert found[0].column == "tyre_age_laps"


def test_unknown_column_in_a_row_is_reported(manifest, tables):
    tables["laps"][0]["lap_time_ms"] = 90000
    assert "unknown_column" in codes(run(manifest, tables))


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_number_is_reported(manifest, tables, bad):
    tables["traces"][1]["speed_mps"] = bad
    found = [f for f in run(manifest, tables) if f.code == "not_finite"]
    assert found and found[0].column == "speed_mps"


def test_nan_is_not_null(manifest, tables):
    tables["laps"][0]["fuel_mass_kg"] = math.nan  # unknown must be None, never NaN
    assert "not_finite" in codes(run(manifest, tables))


def test_wrong_type_is_reported(manifest, tables):
    tables["laps"][0]["lap_number"] = "one"
    assert "invalid_value" in codes(run(manifest, tables))


@pytest.mark.parametrize(
    ("table", "index", "column", "value"),
    [
        ("laps", 0, "lap_time_s", -0.5),
        ("laps", 0, "fuel_mass_kg", -1.0),
        ("laps", 0, "lap_number", 0),
        ("laps", 0, "tyre_age_laps", -1),
        ("traces", 0, "throttle_fraction", 1.01),
        ("traces", 0, "brake_fraction", -0.01),
        ("traces", 0, "elapsed_time_s", -1.0),
        ("traces", 0, "energy_store_mj", -0.1),
        ("pits", 0, "pit_entry_time_s", -1.0),
        ("intervals", 1, "gap_ahead_s", -1.0),
        ("weather", 0, "rain_intensity_fraction", 1.5),
        ("weather", 0, "humidity_fraction", -0.1),
        ("grid", 0, "grid_position", 0),
    ],
)
def test_definitional_range_violations_are_reported(manifest, tables, table, index, column, value):
    tables[table][index][column] = value
    found = [f for f in run(manifest, tables) if f.code == "out_of_range"]
    assert found and found[0].table == table and found[0].column == column


def test_unknown_enum_value_is_reported(manifest, tables):
    tables["race_control"][0]["state"] = "blue"
    assert "invalid_value" in codes(run(manifest, tables))


def test_every_row_must_belong_to_the_manifest_race(manifest, tables):
    tables["laps"][1]["race_id"] = "another-race"
    assert "race_id_mismatch" in codes(run(manifest, tables))


# --- column declarations: completeness, units, availability -----------------------------------------


def test_every_column_must_be_declared(manifest, tables):
    del manifest["tables"]["laps"]["columns"]["position"]
    found = [f for f in run(manifest, tables) if f.code == "missing_column_declaration"]
    assert found and found[0].column == "position"


def test_a_declared_column_the_contract_does_not_define_is_reported(manifest, tables):
    manifest["tables"]["laps"]["columns"]["tyre_grip"] = copy.deepcopy(
        manifest["tables"]["laps"]["columns"]["position"]
    )
    assert "unknown_column_declaration" in codes(run(manifest, tables))


def test_declared_unit_must_match_the_contract(manifest, tables):
    manifest["tables"]["traces"]["columns"]["speed_mps"]["unit"] = "km/h"
    found = [f for f in run(manifest, tables) if f.code == "unit_mismatch"]
    assert found and found[0].column == "speed_mps"


def test_missing_unit_is_rejected(manifest, tables):
    manifest["tables"]["traces"]["columns"]["speed_mps"]["unit"] = ""
    assert codes(run(manifest, tables)) == {"manifest_invalid"}


def test_unavailable_column_with_a_value_is_reported(manifest, tables):
    tables["laps"][0]["tyre_set_id"] = "set-9"  # declared not_yet_exported
    found = [f for f in run(manifest, tables) if f.code == "unavailable_column_has_values"]
    assert found and found[0].column == "tyre_set_id"


def test_unavailable_column_filled_with_zero_is_reported(manifest, tables):
    for row in tables["laps"]:
        row["sector_1_s"] = 0.0  # the classic mistake: 0 standing in for unknown
    assert "unavailable_column_has_values" in codes(run(manifest, tables))


def test_available_column_with_a_null_is_reported(manifest, tables):
    tables["laps"][3]["compound_id"] = None
    found = [f for f in run(manifest, tables) if f.code == "available_column_has_nulls"]
    assert found and found[0].column == "compound_id"


def test_nulls_are_fine_where_the_manifest_allows_them_and_says_why(manifest, tables):
    assert tables["intervals"][0]["gap_ahead_s"] is None
    assert run(manifest, tables) == []


def test_key_and_core_columns_cannot_be_declared_unavailable(manifest, tables):
    manifest["tables"]["laps"]["columns"]["lap_time_s"]["availability"] = {
        "status": "not_yet_exported",
        "reason": "later",
    }
    found = [f for f in run(manifest, tables) if f.code == "required_column_not_available"]
    assert found and found[0].column == "lap_time_s"


def test_key_columns_cannot_be_declared_nulls_allowed(manifest, tables):
    col = manifest["tables"]["traces"]["columns"]["elapsed_time_s"]
    col["null_policy"] = "nulls_allowed"
    col["null_meaning"] = "sometimes missing"
    assert "required_column_not_available" in codes(run(manifest, tables))


def test_unavailable_table_must_be_empty_with_every_column_unavailable(manifest, tables):
    decl = manifest["tables"]["pits"]
    decl["availability"] = {"status": "unavailable_in_world", "reason": "no pit model exported"}
    found = codes(run(manifest, tables))
    assert "table_unavailable_has_rows" in found
    assert "table_unavailable_has_available_columns" in found


def test_a_wholly_unavailable_pits_table_is_valid(manifest, tables):
    decl = manifest["tables"]["pits"]
    decl["availability"] = {"status": "not_yet_exported", "reason": "pit export arrives at W3"}
    decl["row_count"] = 0
    for column in decl["columns"].values():
        column["availability"] = {
            "status": "not_yet_exported",
            "reason": "pit export arrives at W3",
        }
    tables["pits"] = []
    assert run(manifest, tables) == []


# --- keys -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("table", "copy_from", "copy_to", "column"),
    [
        ("laps", 0, 1, "lap_number"),  # same driver, same lap
        ("traces", 0, 1, "sample_index"),
        ("pits", 0, 0, None),
        ("race_control", 0, 1, "event_index"),
        ("intervals", 0, 1, None),
        ("grid", 0, 1, "driver_id"),
        ("weather", 0, 0, None),
    ],
)
def test_duplicate_keys_are_reported(manifest, tables, table, copy_from, copy_to, column):
    rows = tables[table]
    if column is None:
        rows.append(copy.deepcopy(rows[copy_from]))
        manifest["tables"][table]["row_count"] += 1
    else:
        rows[copy_to][column] = rows[copy_from][column]
    found = [f for f in run(manifest, tables) if f.code == "duplicate_key"]
    assert found and found[0].table == table


def test_duplicate_grid_position_is_reported(manifest, tables):
    tables["grid"][1]["grid_position"] = 1
    assert "duplicate_grid_position" in codes(run(manifest, tables))


def test_same_lap_for_two_drivers_is_not_a_duplicate(manifest, tables):
    assert [f for f in run(manifest, tables) if f.code == "duplicate_key"] == []


# --- order: time and distance -----------------------------------------------------------------------


def test_trace_time_must_increase_within_a_driver(manifest, tables):
    tables["traces"][2]["elapsed_time_s"] = tables["traces"][1]["elapsed_time_s"]
    found = [f for f in run(manifest, tables) if f.code == "time_not_increasing"]
    assert found and found[0].table == "traces"


def test_trace_time_going_backwards_is_reported(manifest, tables):
    tables["traces"][3]["elapsed_time_s"] = 0.5
    assert "time_not_increasing" in codes(run(manifest, tables))


def test_trace_order_is_by_sample_index_not_by_file_order(manifest, tables):
    tables["traces"] = list(reversed(tables["traces"]))
    assert run(manifest, tables) == []


def test_time_may_restart_for_a_different_driver(manifest, tables):
    assert tables["traces"][4]["elapsed_time_s"] < tables["traces"][3]["elapsed_time_s"]
    assert [f for f in run(manifest, tables) if f.code == "time_not_increasing"] == []


def test_distance_must_not_decrease_within_a_lap(manifest, tables):
    tables["traces"][2]["distance_m"] = 10.0  # 50 m -> 10 m on the same lap
    assert "distance_decreasing" in codes(run(manifest, tables))


def test_distance_may_reset_when_the_lap_number_advances(manifest, tables):
    # sample 3 is lap 2 at 5 m after sample 2 at 100 m on lap 1: the timing line was crossed
    assert tables["traces"][3]["distance_m"] < tables["traces"][2]["distance_m"]
    assert run(manifest, tables) == []


def test_distance_may_stand_still_but_not_go_back(manifest, tables):
    tables["traces"][1]["distance_m"] = tables["traces"][0]["distance_m"]  # stationary start
    assert [f for f in run(manifest, tables) if f.code == "distance_decreasing"] == []


def test_distance_may_creep_back_within_the_configured_tolerance(manifest, tables):
    # the World holds cars on the grid and they drift backward by about half a millimetre
    tables["traces"][1]["distance_m"] = tables["traces"][0]["distance_m"] - 0.0005
    tables["traces"][1]["cumulative_distance_m"] = (
        tables["traces"][0]["cumulative_distance_m"] - 0.0005
    )
    assert run(manifest, tables) == []


def test_distance_creeping_back_beyond_the_tolerance_is_reported(manifest, tables):
    tables["traces"][1]["distance_m"] = tables["traces"][0]["distance_m"] - 0.01
    assert "distance_decreasing" in codes(run(manifest, tables))


def test_the_tolerance_comes_from_the_settings_not_from_code(manifest, tables):
    tables["traces"][1]["distance_m"] = tables["traces"][0]["distance_m"] - 0.0005
    strict = X.ExportCheckSettings(distance_backstep_tolerance_m=0.0001)
    assert "distance_decreasing" in codes(run(manifest, tables, strict))


def test_cumulative_distance_must_not_decrease_beyond_the_tolerance(manifest, tables):
    tables["traces"][2]["cumulative_distance_m"] = 10.0  # after 44 m
    found = [f for f in run(manifest, tables) if f.code == "cumulative_distance_decreasing"]
    assert found and found[0].column == "cumulative_distance_m"


def test_cumulative_distance_may_be_null_when_declared_so(manifest, tables):
    manifest["tables"]["traces"]["columns"]["cumulative_distance_m"]["availability"] = {
        "status": "not_yet_exported",
        "reason": "later",
    }
    manifest["tables"]["traces"]["columns"]["cumulative_distance_m"]["source"] = None
    for row in tables["traces"]:
        row["cumulative_distance_m"] = None
    assert run(manifest, tables) == []


def test_negative_speed_and_negative_distance_are_not_errors(manifest, tables):
    assert tables["traces"][0]["speed_mps"] < 0 and tables["traces"][0]["distance_m"] < 0
    assert run(manifest, tables) == []


def test_lap_number_must_not_go_backwards_within_a_driver(manifest, tables):
    tables["traces"][3]["lap_number"] = 1
    tables["traces"][3]["distance_m"] = 150.0
    tables["traces"][2]["lap_number"] = 2
    assert "lap_number_decreasing" in codes(run(manifest, tables))


def test_cumulative_race_time_must_increase_over_a_drivers_laps(manifest, tables):
    tables["laps"][2]["lap_end_elapsed_s"] = 100.0  # lap 3 ends before lap 2
    assert "lap_end_time_not_increasing" in codes(run(manifest, tables))


def test_pit_exit_cannot_precede_entry(manifest, tables):
    tables["pits"][0]["pit_exit_time_s"] = 100.0
    assert "pit_exit_before_entry" in codes(run(manifest, tables))


# --- resource channels ------------------------------------------------------------------------------


def test_channel_values_must_be_declared_in_the_manifest(manifest, tables):
    tables["traces"][0]["channels"]["tyre_temp_c_fr"] = 80.0
    found = [f for f in run(manifest, tables) if f.code == "undeclared_channel"]
    assert found and found[0].column == "tyre_temp_c_fr"


def test_unavailable_channel_must_be_null(manifest, tables):
    manifest["resource_channels"][0]["availability"] = {
        "status": "not_yet_exported",
        "reason": "tyre thermal state arrives at W7",
    }
    found = [f for f in run(manifest, tables) if f.code == "unavailable_channel_has_values"]
    assert found
    for row in tables["traces"]:
        row["channels"]["tyre_temp_c_fl"] = None
    assert run(manifest, tables) == []


def test_available_channel_with_a_null_is_reported(manifest, tables):
    tables["traces"][1]["channels"]["tyre_temp_c_fl"] = None
    assert "available_channel_has_nulls" in codes(run(manifest, tables))


def test_available_channel_missing_from_a_row_is_reported(manifest, tables):
    del tables["traces"][1]["channels"]["tyre_temp_c_fl"]
    assert "available_channel_has_nulls" in codes(run(manifest, tables))


def test_channel_value_outside_its_declared_validity_is_reported(manifest, tables):
    tables["traces"][1]["channels"]["tyre_temp_c_fl"] = 999.0
    assert "channel_out_of_validity" in codes(run(manifest, tables))


# --- g-g-v capability -------------------------------------------------------------------------------


def test_invalid_capability_document_is_reported_not_raised(ggv):
    ggv["envelope"]["dimensionality"] = "plane"
    assert codes(X.check_capability_export(ggv)) == {"ggv_invalid"}


def test_capability_context_incomplete_is_reported(ggv):
    ggv["context"]["compound_id"] = None
    assert codes(X.check_capability_export(ggv)) == {"ggv_invalid"}


def test_conservative_context_free_envelope_is_accepted_when_stated(ggv):
    ggv["context"]["setup_id"] = None
    ggv["conservative_context_free"] = True
    ggv["context_free_statement"] = "Envelope is the minimum over setups; safe to reuse."
    rehash_context(ggv)
    assert X.check_capability_export(ggv) == []


def test_speed_knots_must_strictly_increase(ggv):
    ggv["envelope"]["speed_mps"][1] = ggv["envelope"]["speed_mps"][0]
    found = X.check_capability_export(ggv)
    assert "ggv_axis_not_increasing" in codes(found)


def test_speed_knots_going_backwards_are_reported(ggv):
    ggv["envelope"]["speed_mps"] = [10.0, 80.0, 40.0]
    assert "ggv_axis_not_increasing" in codes(X.check_capability_export(ggv))


def test_lateral_fraction_knots_must_strictly_increase(ggv_2d):
    ggv_2d["envelope"]["lateral_fraction"] = [0.0, 0.5, 0.5]
    assert "ggv_axis_not_increasing" in codes(X.check_capability_export(ggv_2d))


def test_lateral_fraction_must_lie_in_the_unit_interval(ggv_2d):
    ggv_2d["envelope"]["lateral_fraction"] = [0.0, 0.5, 1.5]
    assert "out_of_range" in codes(X.check_capability_export(ggv_2d))


def test_lateral_max_length_must_match_the_speed_axis(ggv):
    ggv["envelope"]["lateral_max_mps2"].append(36.0)
    assert "ggv_shape_mismatch" in codes(X.check_capability_export(ggv))


def test_table_shape_must_be_speed_by_lateral_fraction(ggv_2d):
    ggv_2d["envelope"]["drive_ax_mps2"][0].append(1.0)  # ragged row
    assert "ggv_shape_mismatch" in codes(X.check_capability_export(ggv_2d))
    ggv_2d["envelope"]["drive_ax_mps2"][0].pop()
    ggv_2d["envelope"]["brake_ax_mps2"].pop()  # too few speed rows
    assert "ggv_shape_mismatch" in codes(X.check_capability_export(ggv_2d))


def test_negative_capacity_is_reported(ggv, ggv_2d):
    ggv["envelope"]["lateral_max_mps2"][0] = -1.0
    assert "out_of_range" in codes(X.check_capability_export(ggv))
    ggv_2d["envelope"]["brake_ax_mps2"][1][1] = -1.0
    assert "out_of_range" in codes(X.check_capability_export(ggv_2d))


def test_non_finite_capacity_is_reported(ggv):
    ggv["envelope"]["lateral_max_mps2"][0] = math.inf
    assert "not_finite" in codes(X.check_capability_export(ggv))


def test_authority_may_not_rise_with_lateral_demand_unless_explained(ggv_2d):
    ggv_2d["envelope"]["drive_ax_mps2"][1] = [7.0, 9.0, 0.0]  # more drive at higher lateral
    found = X.check_capability_export(ggv_2d)
    assert "ggv_authority_increases_with_lateral" in codes(found)
    ggv_2d["envelope"]["lateral_load_trend_note"] = "rear-axle load transfer raises drive grip"
    assert X.check_capability_export(ggv_2d) == []


def test_brake_authority_rising_with_lateral_demand_is_reported(ggv_2d):
    ggv_2d["envelope"]["brake_ax_mps2"][2] = [20.0, 25.0, 0.0]
    assert "ggv_authority_increases_with_lateral" in codes(X.check_capability_export(ggv_2d))


def test_a_one_dimensional_envelope_is_valid_and_needs_no_trend_check(ggv):
    assert X.check_capability_export(ggv) == []


def test_capability_manifest_needs_a_world_commit(ggv):
    ggv["manifest"]["world_commit"] = "unknown"
    assert "ggv_invalid" in codes(X.check_capability_export(ggv))


# --- sets of exports: mixed commits and configuration hashes ----------------------------------------


def test_exports_from_one_world_and_one_configuration_may_be_used_together(manifest, ggv):
    assert X.check_export_set([manifest, ggv["manifest"]]) == []


def test_mixed_world_commits_are_rejected(manifest, ggv):
    ggv["manifest"]["world_commit"] = OTHER_COMMIT
    assert "mixed_world_commit" in codes(X.check_export_set([manifest, ggv["manifest"]]))


@pytest.mark.parametrize("slot", ["car", "track", "rules"])
def test_mixed_config_hashes_are_rejected(manifest, ggv, slot):
    ggv["manifest"]["config_hashes"][slot]["hash"] = "sha256:" + "9" * 64
    found = [
        f for f in X.check_export_set([manifest, ggv["manifest"]]) if f.code == "mixed_config_hash"
    ]
    assert found and slot in found[0].message


def test_mixed_world_manifest_hash_is_rejected(manifest, ggv):
    ggv["manifest"]["world_manifest_hash"]["hash"] = HASH_D
    assert "mixed_world_manifest_hash" in codes(X.check_export_set([manifest, ggv["manifest"]]))


def test_mixed_conventions_versions_are_rejected(manifest, ggv):
    ggv["manifest"]["conventions_version"] = "2.0"
    assert "mixed_conventions_version" in codes(X.check_export_set([manifest, ggv["manifest"]]))


def test_a_hash_known_on_one_side_only_cannot_establish_identity(manifest, ggv):
    ggv["manifest"]["config_hashes"]["car"] = {
        "hash": None,
        "availability": {"status": "not_yet_exported", "reason": "no car config yet"},
    }
    assert "config_hash_unverifiable" in codes(X.check_export_set([manifest, ggv["manifest"]]))


def test_two_unavailable_hashes_are_not_a_mismatch(manifest, ggv):
    # compound and driver_style are unavailable in both fixtures
    assert X.check_export_set([manifest, ggv["manifest"]]) == []


def test_a_malformed_manifest_in_a_set_is_reported(manifest, ggv):
    ggv["manifest"]["world_commit"] = "abc"
    assert "manifest_invalid" in codes(X.check_export_set([manifest, ggv["manifest"]]))


def test_an_empty_set_is_vacuously_consistent():
    assert X.check_export_set([]) == []


# --- settings (a numerical tolerance lives in config, not in code) -------------------------------------


def write_settings(tmp_path, text):
    path = tmp_path / "export_checks.yaml"
    path.write_text(text)
    return path


GOOD_SETTINGS = (
    "status: 'ASSUMED: a numerical tolerance, not a physics value'\n"
    "distance_backstep_tolerance_m: 0.001\n"
)


def test_the_committed_settings_load_and_are_labelled():
    settings = X.load_settings()
    assert settings.distance_backstep_tolerance_m > 0
    assert settings.status.startswith("ASSUMED")


def test_settings_load_from_a_file(tmp_path):
    settings = X.load_settings(write_settings(tmp_path, GOOD_SETTINGS))
    assert settings.distance_backstep_tolerance_m == 0.001


@pytest.mark.parametrize(
    "text",
    [
        "distance_backstep_tolerance_m: 0.001\n",  # no status line
        "status: ''\ndistance_backstep_tolerance_m: 0.001\n",
        "status: 'ASSUMED: x'\n",  # missing value
        "status: 'ASSUMED: x'\ndistance_backstep_tolerance_m: 0\n",
        "status: 'ASSUMED: x'\ndistance_backstep_tolerance_m: -1\n",
        "status: 'ASSUMED: x'\ndistance_backstep_tolerance_m: .nan\n",
        "status: 'ASSUMED: x'\ndistance_backstep_tolerance_m: '1 mm'\n",
        "status: 'ASSUMED: x'\ndistance_backstep_tolerance_m: 0.001\nextra: 1\n",
        "- not a mapping\n",
    ],
)
def test_bad_settings_are_refused(tmp_path, text):
    with pytest.raises(ValueError):
        X.load_settings(write_settings(tmp_path, text))


def test_check_replay_export_has_no_default_tolerance(manifest, tables):
    with pytest.raises(TypeError):
        X.check_replay_export(manifest, tables)  # type: ignore[call-arg]


# --- severity ------------------------------------------------------------------------------------------


def test_every_code_has_a_severity_and_findings_carry_it(manifest, tables):
    assert set(X.SEVERITY.values()) <= {"error", "warning"}
    assert len(X.CODES) == len(set(X.CODES))
    tables["laps"][0]["lap_time_s"] = -1.0
    tables["race_control"][0]["state"] = "blue"
    tables["traces"][1]["channels"]["tyre_temp_c_fl"] = 999.0
    found = run(manifest, tables)
    assert found and all(f.severity == X.SEVERITY[f.code] for f in found)


def test_an_unregistered_code_cannot_be_emitted():
    with pytest.raises(KeyError):
        X._Findings().add("made_up_code", "nope")


def test_a_warning_alone_does_not_fail_an_export(manifest, ggv):
    ggv["manifest"]["config_hashes"]["car"] = {
        "hash": None,
        "availability": {"status": "not_yet_exported", "reason": "no car config yet"},
    }
    found = X.check_export_set([manifest, ggv["manifest"]])
    assert [f.code for f in found] == ["config_hash_unverifiable"]
    assert found[0].severity == "warning"
    assert X.errors(found) == []
    X.assert_valid(found)


def test_a_warning_beside_an_error_still_fails(manifest, tables):
    tables["traces"][1]["channels"]["tyre_temp_c_fl"] = 999.0  # warning
    tables["laps"][0]["lap_time_s"] = -1.0  # error
    found = run(manifest, tables)
    assert {f.severity for f in found} == {"error", "warning"}
    with pytest.raises(X.ExportCheckError):
        X.assert_valid(found)


def test_unknown_table_and_out_of_validity_channel_are_warnings(manifest, tables):
    tables["telemetry"] = []
    tables["traces"][1]["channels"]["tyre_temp_c_fl"] = 999.0
    found = {f.code: f.severity for f in run(manifest, tables)}
    assert found == {"unknown_table": "warning", "channel_out_of_validity": "warning"}


# --- sampling declarations -----------------------------------------------------------------------------


def test_every_available_trace_column_declares_its_sampling(manifest, tables):
    manifest["tables"]["traces"]["columns"]["speed_mps"]["sampling"] = None
    found = [f for f in run(manifest, tables) if f.code == "missing_sampling_declaration"]
    assert found and found[0].column == "speed_mps"


def test_other_tables_need_no_sampling_declaration(manifest, tables):
    assert manifest["tables"]["laps"]["columns"]["lap_time_s"]["sampling"] is None
    assert run(manifest, tables) == []


# --- the backstep report -------------------------------------------------------------------------------


def test_largest_backsteps_reports_the_worst_reversal_per_quantity(tables):
    rows = tables["traces"]
    assert X.largest_backsteps(rows) == {"distance_m": 0.0, "cumulative_distance_m": 0.0}
    rows[1]["distance_m"] = rows[0]["distance_m"] - 0.0004
    rows[1]["cumulative_distance_m"] = rows[0]["cumulative_distance_m"] - 0.0007
    worst = X.largest_backsteps(rows)
    assert worst["distance_m"] == pytest.approx(0.0004)
    assert worst["cumulative_distance_m"] == pytest.approx(0.0007)


def test_a_reset_at_the_line_is_not_a_backstep(tables):
    assert tables["traces"][3]["distance_m"] < tables["traces"][2]["distance_m"]
    assert X.largest_backsteps(tables["traces"])["distance_m"] == 0.0


# --- the measured capability form (W1-h) ---------------------------------------------------------------


def test_a_clean_per_speed_pure_export_has_no_findings(ggv_pure):
    assert X.check_capability_export(ggv_pure) == []


def test_the_context_hash_must_cover_the_context(ggv_pure):
    ggv_pure["context"]["fuel_mass_kg"] = 36.0  # changed after the hash was taken
    found = X.check_capability_export(ggv_pure)
    assert codes(found) == {"ggv_context_hash_mismatch"}
    rehash_context(ggv_pure)
    assert X.check_capability_export(ggv_pure) == []


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("fuel_mass_kg", 20.0),
        ("tyre_wear_fraction", 0.3),
        ("tyre_initial_surface_temperature_c", 70.0),
        ("tyre_initial_core_temperature_c", 70.0),
        ("ers_mode", "QUAL"),
        ("ers_store_start_mj", 2.0),
        ("driver_aid_lateral", "novice"),
        ("driver_aid_straight", "pro"),
        ("wake", "following_car"),
        ("straight_mode", "on"),
    ],
)
def test_every_context_key_changes_the_hash(ggv_pure, key, value):
    before = ggv_pure["context_hash"]
    ggv_pure["context"][key] = value
    assert rehash_context(ggv_pure)["context_hash"] != before


def test_a_null_context_hash_is_not_a_mismatch(ggv_pure):
    ggv_pure["context_hash"] = None
    assert X.check_capability_export(ggv_pure) == []


def test_a_null_lateral_value_needs_a_dropped_point_with_a_reason(ggv_pure):
    ggv_pure["envelope"]["lateral_max_mps2"][0] = None  # nothing explains this null
    found = X.check_capability_export(ggv_pure)
    assert "ggv_null_without_reason" in codes(found)
    # and the point that exists for it is now a measured point over a null value
    assert "ggv_point_value_mismatch" in codes(found)


def test_a_null_straight_value_needs_a_dropped_point_too(ggv_pure):
    ggv_pure["envelope"]["straight_brake_ax_mps2"][1] = None
    assert "ggv_null_without_reason" in codes(X.check_capability_export(ggv_pure))


def test_a_dropped_point_over_a_value_is_reported(ggv_pure):
    point = next(
        p for p in ggv_pure["envelope"]["points"] if p["component"] == "straight_drive_ax_mps2"
    )
    point["status"] = "dropped"
    point["reason"] = "no steady point"
    point["achieved_mean_speed_mps"] = None
    assert "ggv_point_value_mismatch" in codes(X.check_capability_export(ggv_pure))


def test_every_value_has_a_measured_point(ggv_pure):
    ggv_pure["envelope"]["points"] = [
        p
        for p in ggv_pure["envelope"]["points"]
        if not (p["component"] == "straight_brake_ax_mps2" and p["speed_mps"] == 40.0)
    ]
    assert "ggv_point_missing" in codes(X.check_capability_export(ggv_pure))


def test_a_point_at_a_speed_that_is_not_a_knot_is_reported(ggv_pure):
    ggv_pure["envelope"]["points"][0]["speed_mps"] = 12.5
    found = codes(X.check_capability_export(ggv_pure))
    assert "ggv_point_unknown_speed" in found


def test_a_duplicate_point_is_reported(ggv_pure):
    ggv_pure["envelope"]["points"].append(dict(ggv_pure["envelope"]["points"][0]))
    assert "ggv_duplicate_point" in codes(X.check_capability_export(ggv_pure))


def test_straight_arrays_follow_the_speed_axis(ggv_pure):
    ggv_pure["envelope"]["straight_drive_ax_mps2"].append(1.0)
    found = [f for f in X.check_capability_export(ggv_pure) if f.code == "ggv_shape_mismatch"]
    assert found and found[0].column == "straight_drive_ax_mps2"


def test_a_non_finite_straight_value_is_reported(ggv_pure):
    ggv_pure["envelope"]["straight_drive_ax_mps2"][0] = math.inf
    assert "not_finite" in codes(X.check_capability_export(ggv_pure))


def test_a_negative_straight_brake_is_out_of_range(ggv_pure):
    ggv_pure["envelope"]["straight_brake_ax_mps2"][0] = -1.0
    assert "out_of_range" in codes(X.check_capability_export(ggv_pure))


def test_the_lateral_max_of_a_pure_export_may_rise_or_fall_with_speed(ggv_pure):
    ggv_pure["envelope"]["lateral_max_mps2"] = [30.0, 20.0, None]
    assert X.check_capability_export(ggv_pure) == []


def test_the_new_codes_have_severities():
    for code in (
        "ggv_context_hash_mismatch",
        "ggv_null_without_reason",
        "ggv_point_value_mismatch",
        "ggv_point_missing",
        "ggv_point_unknown_speed",
        "ggv_duplicate_point",
    ):
        assert X.SEVERITY[code] == "error"
