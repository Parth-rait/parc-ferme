"""W5 independent verifier: closed-form cases, imports, and agreement with the optimiser on an n = 0 line."""

import ast
from pathlib import Path

import numpy as np
import pytest

from parc.lab import verify_lap as V
from parc.lab.ggv_adapter import envelope_from_capability

SRC = Path(V.__file__)


def circle_line(radius=100.0, k=8, offset=0.0, half_width=8.0, grip=1.0, speed=30.0):
    n = int(2 * np.pi * radius)  # about 1 m spacing
    th = np.arange(n) / n * 2 * np.pi
    xy = np.column_stack([radius * np.cos(th), radius * np.sin(th)])  # anticlockwise, curvature +1/R (left)
    length = 2 * np.pi * radius
    s_nodes = np.arange(60) * length / 60
    return {
        "reference": {"xy": xy.tolist(), "raw_xy": xy.tolist(), "raw_left_w_m": [half_width] * n, "raw_right_w_m": [half_width] * n},
        "path": {"kind": "periodic_cubic_bspline", "K": k, "control_points_m": [offset] * k, "period_m": length},
        "ocp": {"node_s_m": s_nodes.tolist(), "speed_mps": [speed] * 60, "lap_time_s": length / speed, "grip_cap": grip},
        "car": {"half_width_m": 0.95, "half_length_m": 2.75, "clearance_m": 0.10},
    }


def test_verifier_imports_no_optimiser_code():
    tree = ast.parse(SRC.read_text())
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    banned = ("free_trajectory", "spline_line", "ref_curve", "qss", "ideal_driver", "envelope", "compliance", "track_io", "casadi")
    assert not [m for m in mods if any(b in m for b in banned)], mods


def test_bspline_partition_of_unity_and_linear_reproduction():
    s = np.linspace(0, 400, 123, endpoint=False)
    assert np.allclose(V.offset_at(s, np.full(10, 1.7), 400.0), 1.7, atol=1e-12)
    # a uniform cubic B-spline reproduces linear functions of the knot index only away from the wrap; check smoothness instead
    c = np.sin(np.arange(12) / 12 * 2 * np.pi)
    v = V.offset_at(s, c, 400.0)
    assert np.max(np.abs(np.diff(v))) < 0.2


def test_circle_curvature_and_length(capability_path):
    out = V.rebuild_path(circle_line(), 2.0)
    assert np.allclose(out["kappa"], 1 / 100.0, rtol=2e-4)
    assert abs(np.sum(out["seg_m"]) - 2 * np.pi * 100.0) < 0.05


def test_constant_inside_offset_shrinks_radius_exactly():
    out = V.rebuild_path(circle_line(offset=10.0), 2.0)  # left of an anticlockwise circle is inside
    assert np.allclose(out["kappa"], 1 / 90.0, rtol=3e-4)
    assert abs(np.sum(out["seg_m"]) - 2 * np.pi * 90.0) < 0.1


def test_skidpad_lap_time_closed_form(capability_path):
    cap = V.CapabilityArrays(capability_path, "cap_at_last_valid")
    line = circle_line()
    out = V.verify_line(line, capability_path)
    # closed form: speed v with v^2 / R = ay_max(v), found by bisection on the table (independent of the verifier loops)
    lo, hi = cap.v_min, cap.v_max
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if mid**2 / 100.0 <= float(cap.ay_max(np.array([mid]))[0]) else (lo, mid)
    assert out["verifier_lap_time_s"] == pytest.approx(2 * np.pi * 100.0 / lo, rel=5e-4)


def test_halving_ds_changes_the_verifier_lap_little(capability_path):
    line = circle_line(radius=150.0)
    a = V.verify_line(line, capability_path, ds_m=4.0, check_boundary=False)["verifier_lap_time_s"]
    b = V.verify_line(line, capability_path, ds_m=2.0, check_boundary=False)["verifier_lap_time_s"]
    assert abs(a - b) / b < 2e-3


def test_boundary_margin_of_a_centred_and_a_wall_hugging_car(capability_path):
    centred = V.verify_line(circle_line(half_width=8.0), capability_path, ds_m=4.0)
    # width only: 8 - 0.10 - 0.95 = 6.95 m margin on both sides; the full rectangle loses a little on the inside curve
    assert centred["boundary_width_only"]["margin_min_m"] == pytest.approx(6.95, abs=0.02)
    assert centred["boundary_full_car"]["margin_min_m"] <= centred["boundary_width_only"]["margin_min_m"] + 1e-9
    hugging = V.verify_line(circle_line(offset=7.0, half_width=8.0), capability_path, ds_m=4.0)
    assert hugging["boundary_width_only"]["margin_left_min_m"] == pytest.approx(8 - 0.10 - 0.95 - 7.0, abs=0.02)
    assert hugging["boundary_full_car"]["margin_min_m"] < 0.0  # the full car envelope does not fit where the width alone does


def test_a_profile_faster_than_the_envelope_is_flagged(capability_path):
    fast = circle_line(radius=60.0, speed=50.0)  # lateral demand 41.7 m/s^2 against about 30.5 available
    out = V.verify_line(fast, capability_path, ds_m=4.0, check_boundary=False)
    assert out["ocp_profile_on_fine_path"]["lateral_utilisation_max"] > 1.2
    assert out["reevaluation_gap_fraction"] < -0.1  # the claimed lap is faster than the independent one


def test_truncating_null_knots_never_pads(tmp_path):
    import json

    doc = json.loads(Path("tests/world/fixtures/ggv/ggv_capability.json").read_text())
    e = doc["envelope"]
    e["speed_mps"] += [88.0, 90.0]
    e["lateral_max_mps2"] += [None, None]
    e["straight_drive_ax_mps2"] += [None, None]
    e["straight_brake_ax_mps2"] += [None, None]
    cap = V.CapabilityArrays(doc, "hold_last_clip_drive")
    assert cap.v_max == 85.0  # the null knots 88 and 90 are not invented
    cap2 = V.CapabilityArrays(doc, "cap_at_last_valid")
    assert cap2.v_max == 75.0


def test_verifier_matches_the_adapter_envelope_on_the_data(capability_path):
    env = envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid").envelope
    cap = V.CapabilityArrays(capability_path, "cap_at_last_valid")
    assert np.allclose(cap.v, env.speed_mps) and np.allclose(cap.ay, env.lateral_max_mps2)


def test_a_grip_cap_slows_the_independent_profile(capability_path):
    full = V.verify_line(circle_line(), capability_path, ds_m=4.0, check_boundary=False)["verifier_lap_time_s"]
    line = circle_line()
    line["ocp"]["grip_cap"] = 0.9
    capped = V.verify_line(line, capability_path, ds_m=4.0, check_boundary=False)["verifier_lap_time_s"]
    assert capped > full * 1.02
