"""W5 fixed-line solver against closed forms, a mesh-refinement oracle and one envelope-compliance checker."""

import math

import numpy as np
import pytest

from parc.lab.compliance import check_compliance
from parc.lab.envelope import GGVEnvelope
from parc.lab.qss import TrackLine, solve_qss

A_DRIVE, A_BRAKE, V_TOP, V_CAP, AY = 6.0, 10.0, 100.0, 20.0, 20.0


def constant_envelope() -> GGVEnvelope:
    """Constant authorities, nothing left over for traction at full lateral demand (ellipse-free, simple)."""
    return GGVEnvelope(
        speed_mps=np.array([0.0, V_TOP]),
        lateral_fraction=np.array([0.0, 1.0]),
        lateral_max_mps2=np.array([AY, AY]),
        drive_ax_mps2=np.array([[A_DRIVE, 0.0]] * 2),
        brake_ax_mps2=np.array([[A_BRAKE, 0.0]] * 2),
        source="closed-form-test",
        world_commit="test-only",
    )


def straight_with_cap_zone(ds: float, length=3000.0, zone=100.0) -> TrackLine:
    n = round(length / ds)
    cap = np.full(n, V_TOP)
    cap[: round(zone / ds) + 1] = V_CAP  # nodes 0..zone/ds inclusive: a 'zone' metres long
    return TrackLine(np.full(n, ds), np.zeros(n), speed_limit_mps=cap, name="cap zone")


def straight_closed_form_time(length=3000.0, zone=100.0) -> float:
    d_acc = (V_TOP**2 - V_CAP**2) / (2 * A_DRIVE)
    d_brk = (V_TOP**2 - V_CAP**2) / (2 * A_BRAKE)
    cruise = length - zone - d_acc - d_brk
    return (
        zone / V_CAP + (V_TOP - V_CAP) / A_DRIVE + (V_TOP - V_CAP) / A_BRAKE + cruise / V_TOP
    )


@pytest.mark.parametrize("ds", [20.0, 10.0, 5.0])
@pytest.mark.parametrize("integrator", ["implicit_trapezoid", "explicit_heun"])
def test_straight_line_matches_closed_form(ds, integrator):
    result = solve_qss(straight_with_cap_zone(ds), constant_envelope(), integrator=integrator)
    assert result.converged
    assert result.lap_time_s == pytest.approx(straight_closed_form_time(), rel=1e-9)
    assert float(np.max(result.speed_mps)) == pytest.approx(V_TOP)


@pytest.mark.parametrize("radius", [50.0, 200.0])
def test_skidpad_speed_is_lateral_limit(radius):
    n = 90
    track = TrackLine(np.full(n, 2 * math.pi * radius / n), np.full(n, 1 / radius))
    result = solve_qss(track, constant_envelope())
    v = math.sqrt(AY * radius)
    assert np.allclose(result.speed_mps, v, rtol=1e-9)
    assert result.lap_time_s == pytest.approx(2 * math.pi * radius / v, rel=1e-9)


def test_skidpad_with_speed_dependent_limit_solves_v2_over_r_equals_ay_of_v():
    env = GGVEnvelope(
        speed_mps=np.array([0.0, 100.0]),
        lateral_fraction=np.array([0.0, 1.0]),
        lateral_max_mps2=np.array([10.0, 30.0]),  # ay(v) = 10 + 0.2 v
        drive_ax_mps2=np.array([[5.0, 0.0]] * 2),
        brake_ax_mps2=np.array([[8.0, 0.0]] * 2),
    )
    radius, n = 100.0, 60
    track = TrackLine(np.full(n, 2 * math.pi * radius / n), np.full(n, 1 / radius))
    # v^2 / R = 10 + 0.2 v  ->  v^2 - 20 v - 1000 = 0
    v_exact = 10.0 + math.sqrt(100.0 + 1000.0)
    result = solve_qss(track, env)
    assert np.allclose(result.speed_mps, v_exact, rtol=1e-9)


def smooth_loop(n: int) -> TrackLine:
    length = 4800.0
    s = np.arange(n) * (length / n)
    kappa = 0.012 * np.sin(2 * np.pi * 3 * s / length) + 0.004 * np.sin(2 * np.pi * 7 * s / length)
    return TrackLine(np.full(n, length / n), kappa, name="smooth loop")


def smooth_envelope() -> GGVEnvelope:
    speeds = np.array([0.0, 30.0, 60.0, 90.0])
    fractions = np.sin(np.linspace(0.0, np.pi / 2, 21))
    ay = np.array([18.0, 20.0, 22.0, 24.0])
    drive0 = np.array([9.0, 8.0, 5.0, 1.5])
    brake0 = np.array([20.0, 22.0, 26.0, 30.0])
    c = np.sqrt(1 - fractions**2)
    return GGVEnvelope(speeds, fractions, ay, drive0[:, None] * c, brake0[:, None] * c)


def test_mesh_refinement_oracle_converges_with_a_sensible_order():
    meshes = [120, 240, 480, 960]
    times = [solve_qss(smooth_loop(n), smooth_envelope(), tolerance_mps=1e-9).lap_time_s for n in meshes]
    d = [abs(times[i] - times[i + 1]) for i in range(3)]
    assert d[1] < d[0] and d[2] < d[1], f"halving the mesh must shrink the change: {d}"
    order = math.log2(d[0] / d[1])
    assert order > 0.9, f"observed order {order:.2f} from {times}"
    assert d[2] < 0.05, f"change at the finest halving {d[2]:.4f} s"


def test_both_integrators_agree_with_each_other_on_the_finest_mesh():
    track, env = smooth_loop(960), smooth_envelope()
    a = solve_qss(track, env, integrator="implicit_trapezoid", tolerance_mps=1e-9).lap_time_s
    b = solve_qss(track, env, integrator="explicit_heun", tolerance_mps=1e-9).lap_time_s
    assert abs(a - b) < 0.05


def test_unknown_integrator_is_refused():
    with pytest.raises(ValueError, match="integrator"):
        solve_qss(smooth_loop(120), smooth_envelope(), integrator="rk4")


@pytest.mark.parametrize("n", [120, 480])
def test_qss_has_no_envelope_violation(n):
    track, env = smooth_loop(n), smooth_envelope()
    result = solve_qss(track, env, tolerance_mps=1e-9)
    report = check_compliance(
        env,
        curvature_inv_m=track.curvature_inv_m,
        path_ds_m=track.ds_m,
        speed_mps=result.speed_mps,
    )
    assert report.max_lateral_utilisation <= 1.0 + 1e-6
    assert report.max_longitudinal_excess_mps2 <= 1e-4


def test_compliance_checker_catches_a_violation():
    track, env = smooth_loop(120), smooth_envelope()
    result = solve_qss(track, env)
    report = check_compliance(
        env,
        curvature_inv_m=track.curvature_inv_m,
        path_ds_m=track.ds_m,
        speed_mps=np.minimum(result.speed_mps * 1.25, 89.0),
    )
    assert not report.ok


def test_drive_bonus_cannot_slow_the_lap_and_zero_bonus_changes_nothing():
    track, env = smooth_loop(240), smooth_envelope()
    base = solve_qss(track, env).lap_time_s
    zero = solve_qss(track, env, drive_bonus_mps2=np.zeros(240)).lap_time_s
    more = solve_qss(track, env, drive_bonus_mps2=np.full(240, 0.5)).lap_time_s
    assert zero == pytest.approx(base, rel=1e-12)
    assert more < base
