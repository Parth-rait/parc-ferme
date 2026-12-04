"""W5 spline line: basis derivatives, closed-form skidpad, convergence in K, agreement with the independent verifier."""

from pathlib import Path

import numpy as np
import pytest

from parc.lab import verify_lap as V
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.ref_curve import from_loaded
from parc.lab.spline_line import basis_matrices, line_file, solve_spline_line
from parc.lab.track import TrackCorridor
from parc.lab.track_io import LoadedTrack, _resample_closed


@pytest.fixture
def ggv(capability_path):
    return envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid").envelope


def stadium_ref(straight=500.0, radius=90.0, half_width=7.5, sigma=6.0):
    pts = []
    for s in np.arange(0, straight, 1.0):
        pts.append((s, -radius))
    for a in np.arange(-np.pi / 2, np.pi / 2, 1.0 / radius):
        pts.append((straight + radius * np.cos(a), radius * np.sin(a)))
    for s in np.arange(0, straight, 1.0):
        pts.append((straight - s, radius))
    for a in np.arange(np.pi / 2, 3 * np.pi / 2, 1.0 / radius):
        pts.append((radius * np.cos(a), radius * np.sin(a)))
    xy = np.array(pts)
    w = np.full(len(xy), half_width)
    corridor, centre, normal = _resample_closed(xy, w, w, 1.0)
    raw = LoadedTrack(corridor, centre, normal, "test", "", "", None, 1.0)
    return from_loaded(raw, sigma_m=sigma, name="stadium")


def test_basis_derivatives_match_finite_differences():
    s = np.linspace(3.0, 390.0, 40)
    b0, b1, b2 = basis_matrices(s, 400.0, 12)
    c = np.cos(np.arange(12) * 0.7)
    e = 1e-4
    p0, _, _ = basis_matrices(s + e, 400.0, 12)
    m0, _, _ = basis_matrices(s - e, 400.0, 12)
    assert np.allclose((p0 - m0) @ c / (2 * e), b1 @ c, atol=1e-6)
    _, p1, _ = basis_matrices(s + e, 400.0, 12)
    _, m1, _ = basis_matrices(s - e, 400.0, 12)
    assert np.allclose((p1 - m1) @ c / (2 * e), b2 @ c, atol=1e-6)
    assert np.allclose(b0.sum(axis=1), 1.0)


def test_basis_agrees_with_the_verifiers_cox_de_boor():
    s = np.linspace(0, 399.0, 77)
    c = np.sin(np.arange(12) * 0.9) * 2.0
    b0, _, _ = basis_matrices(s, 400.0, 12)
    assert np.allclose(b0 @ c, V.offset_at(s, c, 400.0), atol=1e-12)


CAP = Path(__file__).resolve().parents[2] / "tests" / "world" / "fixtures" / "ggv" / "ggv_capability.json"


@pytest.fixture(scope="module")
def solved():
    env = envelope_from_capability(CAP, top_knot_policy="cap_at_last_valid").envelope
    ref = stadium_ref()
    res = solve_spline_line(ref, env, n_control_points=24, ds_m=15.0, car_half_length_m=2.75)
    return ref, env, res


def test_spline_line_solves_and_is_checked_by_the_independent_verifier(solved, capability_path):
    ref, env, res = solved
    assert res.solver_status in ("Solve_Succeeded", "Solved_To_Acceptable_Level", "Restoration_Failed_at_KKT_point")
    assert res.max_lateral_utilisation <= 1.0 + 1e-6
    out = V.verify_line(line_file(ref, res), capability_path, ds_m=2.0)
    assert abs(out["reevaluation_gap_fraction"]) < 0.01, out["reevaluation_gap_fraction"]
    assert out["boundary_full_car"]["margin_min_m"] > -0.02
    assert out["ocp_profile_on_fine_path"]["lateral_utilisation_max"] < 1.03


def test_free_line_beats_the_centreline(solved):
    ref, env, res = solved
    from parc.lab.qss import TrackLine, solve_qss

    n = len(res.node_s_m)
    centre = solve_qss(TrackLine(np.full(n, ref.length_m / n), ref.at(res.node_s_m, ref.kappa)), env)
    assert res.lap_time_s < centre.lap_time_s - 0.2


def test_oracle_zero_offset_line_matches_the_verifier(solved, capability_path):
    ref, env, res = solved
    line = line_file(ref, res)
    line["path"]["control_points_m"] = [0.0] * res.n_control_points
    from parc.lab.qss import TrackLine, solve_qss

    n = len(res.node_s_m)
    fixed = solve_qss(TrackLine(np.full(n, ref.length_m / n), ref.at(res.node_s_m, ref.kappa)), env).lap_time_s
    ver = V.verify_line(line, capability_path, ds_m=2.0, check_boundary=False)["verifier_lap_time_s"]
    assert abs(ver - fixed) / fixed < 0.004, (ver, fixed)


def test_more_control_points_do_not_get_slower(capability_path, ggv):
    ref = stadium_ref()
    t = [solve_spline_line(ref, ggv, n_control_points=k, ds_m=15.0).lap_time_s for k in (12, 24)]
    assert t[1] <= t[0] + 0.02
