"""The one-lap Lab-World agreement harness (W2 T11), on a small synthetic export. No World run.

The synthetic lap is a circle of radius 200 m driven at a constant speed with a constant DC-bus power, so every expected
number below is worked out by hand and not taken from the code under test."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import yaml

from parc.lab.envelope import GGVEnvelope
from parc.world import agreement as AG

ROOT = Path(__file__).resolve().parents[2]
TOLERANCES = ROOT / "config/world/agreement_tolerances_w2.yaml"
HZ = 120.0
R = 200.0
LAP_M = 2 * math.pi * R
SQ_D, SQ_H = math.sqrt(0.95), math.sqrt(0.92)


def envelope():
    """Lateral limit 18 m/s^2 at every speed: the circle's corner speed is sqrt(18 * 200) = 60 m/s."""
    return GGVEnvelope(
        speed_mps=np.array([0.0, 40.0, 80.0]),
        lateral_fraction=np.array([0.0, 0.5, 1.0]),
        lateral_max_mps2=np.array([18.0, 18.0, 18.0]),
        drive_ax_mps2=np.array([[8.0, 6.0, 0.0]] * 3),
        brake_ax_mps2=np.array([[12.0, 9.0, 0.0]] * 3),
        source="synthetic-circle-test",
        world_commit="test-only",
    )


def manifest():
    return {
        "conventions_version": "0.2",
        "replay": {
            "world_parameters": {
                "energy_counting_point": "dc_bus",
                "ers_motor_deploy_efficiency_fraction": SQ_D,
                "ers_store_deploy_efficiency_fraction": SQ_D,
                "ers_motor_harvest_efficiency_fraction": SQ_H,
                "ers_store_harvest_efficiency_fraction": SQ_H,
                "ers_store_capacity_mj": 4.0,
            },
            "trace": {"steps_per_sample": 1},
        },
    }


def synthetic_rows(speed=55.0, n_laps=2, deploy_kw=100.0, harvest_kw=50.0, store_drift_mj=0.0):
    """Lap 1 and lap 2 on a circle at `speed`; bus power +deploy_kw for the first 1000 samples of a lap, then -harvest_kw."""
    per_lap = round(LAP_M / speed * HZ)
    rows, energy = [], 2.0
    for lap in range(1, n_laps + 1):
        for k in range(per_lap):
            theta = 2 * math.pi * k / per_lap
            i = len(rows)
            p = deploy_kw if k < 1000 else -harvest_kw
            if i > 0:  # the sample's bus power moved the store into this sample
                if p > 0:
                    energy -= p * (1 / HZ) / 1000.0 / SQ_D
                else:
                    energy += SQ_H * (-p) * (1 / HZ) / 1000.0
            rows.append(
                {
                    "driver_id": "KIG",
                    "sample_index": i,
                    "elapsed_time_s": i / HZ,
                    "lap_number": lap,
                    "distance_m": LAP_M * k / per_lap,
                    "speed_mps": speed,
                    "x_m": R * math.cos(theta),
                    "y_m": 40.0
                    + 30.0
                    * math.sin(
                        theta
                    ),  # the World frame has y up: the height, not a horizontal axis
                    "z_m": R * math.sin(theta),
                    "energy_store_mj": energy + (store_drift_mj * k / per_lap if lap == 2 else 0.0),
                    "channels": {
                        "ers_dc_bus_power_kw": p,
                        "lap_deploy_mj": k * 1e-3,
                        "lap_harvest_mj": 0.0,
                    },
                }
            )
    return rows


@pytest.fixture(scope="module")
def tolerances():
    return AG.load_tolerances(TOLERANCES)


def test_the_accepted_tolerances_are_registered_with_a_reason_each():
    raw = yaml.safe_load(TOLERANCES.read_text())
    assert raw["status"] == "ACCEPTED"
    assert raw["tolerances"]["lap_time_relative_error"]["value"] == 0.02
    for name, entry in raw["tolerances"].items():
        assert entry["value"] > 0 and entry["unit"] and len(entry["reason"]) > 20, name


def test_a_tolerance_file_without_a_status_or_with_an_unknown_key_is_refused(tmp_path):
    raw = yaml.safe_load(TOLERANCES.read_text())
    bad = {k: v for k, v in raw.items() if k != "status"}
    p = tmp_path / "t.yaml"
    p.write_text(yaml.safe_dump(bad))
    with pytest.raises(ValueError, match="status"):
        AG.load_tolerances(p)
    raw["tolerances"]["made_up"] = {"value": 1.0, "unit": "m", "reason": "x" * 30}
    p.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match="made_up"):
        AG.load_tolerances(p)


def test_the_lap_is_selected_and_its_length_comes_from_the_distance_channel():
    lap = AG.select_lap(synthetic_rows(), "KIG", 2)
    assert {r["lap_number"] for r in lap} == {2}
    assert AG.lap_length_m(lap) == pytest.approx(LAP_M, rel=2e-3)
    with pytest.raises(ValueError, match="lap 3"):
        AG.select_lap(synthetic_rows(), "KIG", 3)


def test_the_driven_line_curvature_is_one_over_the_radius():
    lap = AG.select_lap(synthetic_rows(), "KIG", 2)
    track = AG.driven_line(lap, ds_m=10.0)
    assert np.allclose(np.abs(track.curvature_inv_m), 1 / R, rtol=1e-3)
    assert track.length_m == pytest.approx(LAP_M, rel=2e-3)


def test_the_ledger_replay_reproduces_a_store_trace_made_by_the_same_convention():
    lap = AG.select_lap(synthetic_rows(), "KIG", 2)
    out = AG.replay_store_trace(lap, manifest())
    assert out.max_abs_error_mj < 1e-9


def test_a_world_store_that_drifts_is_reported_as_the_drift_not_adjusted():
    lap = AG.select_lap(synthetic_rows(store_drift_mj=0.02), "KIG", 2)
    out = AG.replay_store_trace(lap, manifest())
    assert out.final_error_mj == pytest.approx(0.02, abs=2e-3)  # world minus lab, signed
    assert out.max_abs_error_mj > 0.01


def test_the_lab_qss_lap_time_and_speed_error_on_a_circle_are_the_hand_values():
    result = AG.compare_lap(synthetic_rows(speed=55.0), manifest(), envelope(), driver="KIG", lap=2)
    world_t = LAP_M / 55.0
    lab_t = LAP_M / 60.0  # the corner speed
    assert result.world_lap_time_s == pytest.approx(world_t, rel=2e-3)
    assert result.lab_lap_time_s == pytest.approx(lab_t, rel=5e-3)
    assert result.lap_time_error_s == pytest.approx(lab_t - world_t, abs=0.06)  # lab minus world
    assert result.speed_rms_mps == pytest.approx(5.0, abs=0.15)
    assert result.lab_runtime_s >= 0 and result.ledger_runtime_s >= 0
    assert result.lap_length_m == pytest.approx(LAP_M, rel=2e-3)


def test_a_result_is_judged_against_the_tolerances_and_a_miss_is_a_miss(tolerances):
    result = AG.compare_lap(synthetic_rows(speed=52.0), manifest(), envelope(), driver="KIG", lap=2)
    verdict = AG.judge(result, tolerances)
    assert verdict["lap_length_m"] is True
    assert verdict["speed_rms_mps"] is False  # 8 m/s below the corner speed
    assert verdict["lap_time_relative_error"] is False  # about 13 percent
    assert set(verdict) >= {
        "lap_length_m",
        "lap_time_relative_error",
        "speed_rms_mps",
        "ledger_replay_max_mj",
    }


def test_a_perfect_match_passes_every_tolerance(tolerances):
    result = AG.compare_lap(synthetic_rows(speed=59.9), manifest(), envelope(), driver="KIG", lap=2)
    assert all(AG.judge(result, tolerances).values()), AG.judge(result, tolerances)
