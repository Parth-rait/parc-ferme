from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from parc.lab.contracts import parse_world_export


def minimal_export():
    return {
        "meta": {
            "schema_version": "1.0",
            "origin": "world",
            "world_name": "Parc Ferme World",
            "world_commit": "70b4bf7",
            "car_config_hash": "car-sha-0001",
            "rule_config_hash": "rules-sha-01",
            "track_id": "RISE",
            "race_id": "race-1",
            "event_id": "sim-2026-01",
            "session_id": "R",
            "seed": 42,
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "time_step_hz": 500,
            "trace_sample_rate_hz": 3.7,
        },
        "laps": [
            {
                "race_id": "race-1",
                "driver_id": "SIM-01",
                "lap_number": 1,
                "lap_time_s": 92.5,
                "compound": "C3",
                "tyre_age_laps": 0,
                "fuel_mass_kg": 70,
                "position": 1,
                "track_state": "green",
            }
        ],
        "grid": [{"race_id": "race-1", "driver_id": "SIM-01", "grid_position": 1}],
        "traces": [
            {
                "race_id": "race-1",
                "driver_id": "SIM-01",
                "sample_index": 0,
                "elapsed_time_s": 0.0,
                "lap_number": 1,
                "distance_m": 0,
                "speed_kph": 0,
                "throttle_pct": 0,
                "brake_pct": 100,
                "rpm": 0,
                "energy_store_mj": 2.1,
            },
            {
                "race_id": "race-1",
                "driver_id": "SIM-01",
                "sample_index": 1,
                "elapsed_time_s": 0.25,
                "lap_number": 1,
                "distance_m": 3,
                "speed_kph": 43.2,
                "throttle_pct": 100,
                "brake_pct": 0,
                "rpm": 9000,
                "lateral_g": 0.2,
                "longitudinal_g": 0.7,
            },
        ],
        "ggv": {
            "schema_version": "1.0",
            "origin": "world",
            "world_commit": "70b4bf7",
            "car_config_hash": "car-sha-0001",
            "rule_config_hash": "rules-sha-01",
            "track_id": "RISE",
            "speed_mps": [0, 20],
            "lateral_fraction": [0, 1],
            "lateral_max_mps2": [15, 15],
            "drive_ax_mps2": [[10, 0], [5, 0]],
            "brake_ax_mps2": [[12, 0], [8, 0]],
        },
    }


def test_world_export_schema_validates_all_world_products():
    parsed = parse_world_export(minimal_export())
    assert parsed.meta.origin == "world"
    assert parsed.laps[0].driver_id == "SIM-01"
    assert parsed.traces[1].lateral_g == pytest.approx(0.2)
    assert parsed.ggv is not None and parsed.ggv.world_commit == "70b4bf7"


def test_world_and_ggv_commit_must_match():
    payload = minimal_export()
    payload["ggv"]["world_commit"] = "different-commit"
    with pytest.raises(ValidationError, match="same World commit"):
        parse_world_export(payload)


def test_world_and_ggv_car_and_rule_hashes_must_match():
    payload = minimal_export()
    payload["ggv"]["rule_config_hash"] = "different-rules"
    with pytest.raises(ValidationError, match="same rule configuration"):
        parse_world_export(payload)


def test_world_export_rejects_unmodelled_extra_fields():
    payload = minimal_export()
    payload["meta"]["mystery"] = 3
    with pytest.raises(ValidationError):
        parse_world_export(payload)


def test_world_export_rejects_cross_race_rows():
    payload = minimal_export()
    payload["laps"][0]["race_id"] = "another-race"
    with pytest.raises(ValidationError, match="meta.race_id"):
        parse_world_export(payload)


def test_world_export_rejects_non_monotonic_trace():
    payload = minimal_export()
    payload["traces"][1]["elapsed_time_s"] = 0.0
    with pytest.raises(ValidationError, match="trace time must increase"):
        parse_world_export(payload)


def test_world_export_rejects_bad_ggv_surface():
    payload = minimal_export()
    payload["ggv"]["drive_ax_mps2"] = [[10, 12], [5, 0]]
    with pytest.raises(ValidationError, match="must not rise"):
        parse_world_export(payload)
