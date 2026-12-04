"""W7 metamorphic and oracle tests (PLAN.md W7, tests first).

Tiers:
  1. Point-mass oracle (parc.lab.w7_pointmass): closed-form checks and the metamorphic relations. Runs now.
  2. Real code that exists and does not depend on an unaccepted W5 result: the QSS on a synthetic envelope,
     the style definitions (styles.py, read only) and the segment ERS optimal control (ers_segments.py, IPOPT).
  3. Items that need W5 (ideal-driver solver accepted, free line converged) or W6 (World-fitted tyre and
     thermal models, World stint experiments). They are xfail(run=False) or skip, each with its dependency.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from parc.lab import w7_pointmass as pm
from parc.lab.envelope import GGVEnvelope
from parc.lab.ers_segments import (
    StoreParams,
    check_feasibility,
    load_placeholders,
    load_rules_2026,
    load_store_params,
    optimal_policy,
    rule_based_policy,
    sample_segments,
)
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.rules import RuleSet
from parc.lab.styles import make_style

# ---------- 1. point-mass oracle -------------------------------------------------------------

OVAL_NODES = 600


def _oval(nodes: int = OVAL_NODES):
    return pm.oval(straight_m=300.0, radius_m=60.0, nodes=nodes)


def test_skidpad_lap_matches_closed_form():
    car = pm.PointMassCar(downforce_coeff=3.675)
    ds, kappa = pm.circle(radius_m=60.0, nodes=600)
    res = pm.lap(car, ds, kappa)
    assert res.time_s == pytest.approx(pm.skidpad_lap_closed_form(car, 60.0), rel=1e-9)
    assert res.converged


def test_power_limited_straight_matches_closed_form():
    # Drag-free, no downforce: a = P/(m v) binds above sqrt(mu g m / P)... here it binds from v0 = 70 m/s.
    car = pm.PointMassCar(downforce_coeff=0.0, drag_area_m2=0.0)
    v = pm.straight_forward(car, v0=70.0, ds_m=0.1, n=5000)
    exact = pm.straight_closed_form_speed(car, 70.0, 500.0)
    assert v[-1] == pytest.approx(exact, rel=1e-3)


@pytest.mark.parametrize("mu_hi", [1.4, 1.8])
def test_more_grip_never_worsens_unconstrained_lap(mu_hi):
    ds, kappa = _oval()
    base = pm.PointMassCar(mu=1.2)
    t_lo = pm.lap(base, ds, kappa).time_s
    t_hi = pm.lap(base.with_(mu=mu_hi), ds, kappa).time_s
    assert t_hi <= t_lo + 1e-9


def test_more_power_never_worsens_unconstrained_lap():
    ds, kappa = _oval()
    times = [
        pm.lap(pm.PointMassCar(power_w=p), ds, kappa).time_s for p in (600e3, 700e3, 800e3, 900e3)
    ]
    assert all(b <= a + 1e-9 for a, b in zip(times, times[1:], strict=False))


def test_heavier_otherwise_identical_car_never_improves_lap():
    ds, kappa = _oval()
    times = [
        pm.lap(pm.PointMassCar(mass_kg=m), ds, kappa).time_s for m in (700.0, 769.0, 850.0, 950.0)
    ]
    assert all(b >= a - 1e-9 for a, b in zip(times, times[1:], strict=False))


def test_tyre_saving_cap_reduces_wear_at_a_quantified_time_cost():
    ds, kappa = _oval()
    car = pm.PointMassCar()
    cap = make_style("tyre_saving").grip_cap  # the style's grip cap (a constraint, D14)
    full = pm.lap(car, ds, kappa, grip=1.0)
    saved = pm.lap(car, ds, kappa, grip=cap)
    time_cost_s = saved.time_s - full.time_s
    wear_drop = full.wear_proxy - saved.wear_proxy
    assert wear_drop > 0, "a tyre-saving cap must reduce the wear proxy"
    assert time_cost_s > 0, "saving tyres must cost lap time"
    # The quantified trade-off is reported, not hidden in a fixed offset
    print(
        f"W7 tyre-saving on point-mass oracle (ASSUMED): cost {time_cost_s:.3f} s, "
        f"wear proxy {full.wear_proxy:.4f} -> {saved.wear_proxy:.4f}, "
        f"{time_cost_s / wear_drop:.2f} s per unit wear proxy"
    )


def test_wear_and_time_are_monotone_in_grip_cap():
    ds, kappa = _oval()
    car = pm.PointMassCar()
    grips = (0.8, 0.85, 0.9, 0.93, 0.97, 1.0)
    laps = [pm.lap(car, ds, kappa, grip=g) for g in grips]
    times = [r.time_s for r in laps]
    wears = [r.wear_proxy for r in laps]
    assert all(b <= a + 1e-9 for a, b in zip(times, times[1:], strict=False)), (
        "less grip, more time"
    )
    assert all(b >= a - 1e-9 for a, b in zip(wears, wears[1:], strict=False)), (
        "more grip, more wear"
    )


def test_style_ordering_under_controlled_conditions():
    """Same car, same line, same grid. Styles differ only through their constraints (never a lap offset)."""
    ds, kappa = _oval()
    car = pm.PointMassCar()
    results = {}
    for name in ("qualifying", "race_pace", "tyre_saving", "energy_saving", "attack", "defend"):
        style = make_style(name)
        results[name] = pm.lap(car, ds, kappa, grip=style.grip_cap)
    # Styles that keep full grip give exactly the same lap: no hidden time offset
    full_grip = [
        results[n].time_s for n in ("qualifying", "race_pace", "energy_saving", "attack", "defend")
    ]
    assert max(full_grip) - min(full_grip) <= 1e-9
    assert results["tyre_saving"].time_s >= results["qualifying"].time_s
    assert results["tyre_saving"].wear_proxy <= results["qualifying"].wear_proxy
    assert results["qualifying"].time_s <= results["tyre_saving"].time_s


# ---------- 2a. real QSS (exists; W5 consumes it) on a synthetic envelope ------------------------


def _synthetic_envelope(scale: float) -> GGVEnvelope:
    speed = np.array([0.0, 20.0, 40.0, 60.0, 80.0, 100.0])
    frac = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
    ay = np.array([18.0, 18.5, 18.0, 17.0, 15.5, 14.0]) * scale
    drive0 = np.array([11.0, 10.0, 8.5, 6.5, 4.2, 2.0]) * scale
    brake0 = np.array([14.0, 14.0, 13.5, 12.5, 11.0, 9.0]) * scale
    factors = np.sqrt(1 - frac**2)
    return GGVEnvelope(
        speed,
        frac,
        ay,
        drive0[:, None] * factors[None, :],
        brake0[:, None] * factors[None, :],
        source="synthetic-w7-test",
        world_commit="test-only",
    )


def test_real_qss_more_grip_never_worsens_lap_on_synthetic_envelope():
    ds, kappa = _oval(nodes=400)
    track = TrackLine(ds_m=ds, curvature_inv_m=kappa, name="w7-oval")
    times = []
    for scale in (1.0, 1.1, 1.25):
        result = solve_qss(track, _synthetic_envelope(scale))
        assert result.converged
        times.append(result.lap_time_s)
    assert all(b <= a + 1e-6 for a, b in zip(times, times[1:], strict=False))


# ---------- 2b. ERS deployment and harvest optimal control (IPOPT, optim extra) -------------------


def _ers_case(block_nodes: int = 20, overtake_first_straight: bool = False):
    ds, kappa = _oval()
    car = pm.PointMassCar()
    res = pm.lap(car, ds, kappa)
    placeholders = load_placeholders()
    mask = None
    if overtake_first_straight:
        mask = np.zeros(len(ds), dtype=bool)
        mask[:150] = True
    seg = sample_segments(
        ds,
        kappa,
        res.speed_mps,
        res.accel_mps2,
        block_nodes=block_nodes,
        placeholders=placeholders,
        overtake_mask=mask,
    )
    return seg, placeholders


@pytest.fixture(scope="module")
def ers_rules() -> RuleSet:
    return load_rules_2026(date(2026, 12, 4))


def test_deployment_schedule_obeys_rule_limits_and_energy_conservation(ers_rules):
    seg, placeholders = _ers_case()
    store = load_store_params(ers_rules, start_mj=placeholders["start_store_mj"])
    opt = optimal_policy(seg, store, ers_rules, end_rule="charge_sustaining")
    rule = rule_based_policy(seg, store, ers_rules, ramp_kph=placeholders["rule_based_ramp_kph"])
    for policy in (opt, rule):
        rep = check_feasibility(policy, seg, store, ers_rules, end_rule="charge_sustaining")
        assert rep["ok"], rep
        assert rep["swing_mj"] <= ers_rules.energy.usable_window_mj + 1e-6  # C5.2.9
        assert (
            float(np.sum(policy.harvest_mj)) <= ers_rules.energy.recharge_per_lap_mj + 1e-6
        )  # C5.2.10
    # charge-sustaining over the race lap: end equals start
    assert opt.soc_mj[-1] == pytest.approx(store.start_mj, abs=1e-6)


def test_more_recharge_or_store_window_never_reduces_optimal_gain(ers_rules):
    seg, placeholders = _ers_case()
    base = load_store_params(ers_rules, start_mj=placeholders["start_store_mj"])
    gains_r = []
    for r in (4.0, 6.0, 8.5, 12.0):
        s = StoreParams(base.start_mj, base.window_mj, r, base.eta_deploy, base.eta_harvest)
        gains_r.append(optimal_policy(seg, s, ers_rules).gain_s)
    gains_w = []
    for w in (3.0, 4.0, 6.0):
        s = StoreParams(base.start_mj, w, base.recharge_limit_mj, base.eta_deploy, base.eta_harvest)
        gains_w.append(optimal_policy(seg, s, ers_rules).gain_s)
    tol = 1e-5
    assert all(b >= a - tol for a, b in zip(gains_r, gains_r[1:], strict=False))
    assert all(b >= a - tol for a, b in zip(gains_w, gains_w[1:], strict=False))


def test_gain_scales_linearly_with_the_placeholder_benefit(ers_rules):
    seg, placeholders = _ers_case()
    store = load_store_params(ers_rules, start_mj=placeholders["start_store_mj"])
    g1 = optimal_policy(seg, store, ers_rules).gain_s
    doubled = seg.__class__(
        **{**seg.__dict__, "deploy_benefit_s_per_mj": 2.0 * seg.deploy_benefit_s_per_mj}
    )
    g2 = optimal_policy(doubled, store, ers_rules).gain_s
    # Harvest cost is zero on braking segments and harvest is off elsewhere, so the gain is linear in b
    assert g2 == pytest.approx(2.0 * g1, rel=1e-5)


def test_rule_based_policy_never_beats_the_optimum(ers_rules):
    seg, placeholders = _ers_case(overtake_first_straight=True)
    store = load_store_params(ers_rules, start_mj=placeholders["start_store_mj"])
    opt = optimal_policy(seg, store, ers_rules)
    rule = rule_based_policy(seg, store, ers_rules, ramp_kph=placeholders["rule_based_ramp_kph"])
    assert rule.gain_s <= opt.gain_s + 1e-6
    assert opt.gain_s > 0


# ---------- 3. needs W5 or W6 (named, not faked) ----------------------------------------------------


@pytest.mark.xfail(
    run=False,
    reason="W5 dependency: the fixed-line IPOPT ideal driver is not accepted (W5 gate NOT_PASSED); "
    "a grip comparison needs its warm-started optimum, else a worse local optimum gives a false failure",
)
def test_fixed_line_ocp_more_grip_never_worsens_lap():
    raise AssertionError("not run: waits for W5 acceptance")


@pytest.mark.xfail(
    run=False,
    reason="W5 dependency: free-line spline not converged in K or mesh (W5 gate: K and mesh NOT_MET)",
)
def test_free_line_more_grip_never_worsens_lap():
    raise AssertionError("not run: waits for W5 convergence")


@pytest.mark.skip(
    reason="W5 dependency: the World's g-g-v export has one car mass; a second mass needs a World export. "
    "The Lab must not scale the envelope to fake a heavier car (D26)"
)
def test_heavier_car_real_solver_never_improves_lap():
    raise AssertionError("not run: needs a second World car mass export")


@pytest.mark.skip(
    reason="W6 dependency: World-fitted tyre thermal and wear transitions do not exist yet"
)
def test_tyre_saving_multilap_wear_on_world_model():
    raise AssertionError("not run: waits for W6 thermal and wear models")


@pytest.mark.skip(
    reason="W6 dependency: the Lab's multi-lap prediction needs held-out World stint experiments"
)
def test_multilap_prediction_matches_held_out_world_stints():
    raise AssertionError("not run: waits for W6 corpus and fit")


@pytest.mark.skip(
    reason="W5 dependency: 3D free trajectories need elevation-enabled circuits (W5 is 2D)"
)
def test_3d_free_trajectory_on_elevation_circuit():
    raise AssertionError("not run: waits for W5 3D track pack")
