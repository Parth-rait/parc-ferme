"""W7 segment-level ERS: rule curve, store, end rules (D44), the optimiser against an oracle and against
the existing IPOPT deployment OCP (parc.lab.energy_ocp) on the one case where they must agree."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from parc.lab import w7_pointmass as pm
from parc.lab.energy_ocp import solve_deployment_ocp
from parc.lab.ers_segments import (
    ErsSegments,
    StoreParams,
    benefit_s_per_mj,
    check_feasibility,
    gain_by_kind,
    load_placeholders,
    load_rules_2026,
    load_store_params,
    optimal_policy,
    rule_based_policy,
    sample_segments,
)
from parc.lab.rules import RuleSet, ers_k_cap_kw

ROOT = Path(__file__).resolve().parents[2]
RULES_C = ROOT / "config" / "rules" / "2026" / "fia-section-c-issue-21.yaml"


@pytest.fixture(scope="module")
def rules_yaml() -> RuleSet:
    return RuleSet.from_yaml(RULES_C)


@pytest.fixture(scope="module")
def rules_bundle():
    return load_rules_2026(date(2026, 12, 4))


def _segments(block_nodes: int = 30):
    ds, kappa = pm.oval(straight_m=300.0, radius_m=60.0, nodes=600)
    res = pm.lap(pm.PointMassCar(), ds, kappa)
    return sample_segments(
        ds,
        kappa,
        res.speed_mps,
        res.accel_mps2,
        block_nodes=block_nodes,
        placeholders=load_placeholders(),
    )


def test_bundle_and_section_c_yaml_give_the_same_ers_caps(rules_yaml, rules_bundle):
    # The two repo sources of C5.2.7/8 must agree wherever the bundle has a value
    for v in (200.0, 300.0, 320.0, 342.0, 346.0):
        for overtake in (False, True):
            a = ers_k_cap_kw(v, overtake=overtake, rules=rules_yaml)
            b = ers_k_cap_kw(v, overtake=overtake, rules=rules_bundle)
            assert a == pytest.approx(b, abs=1e-9), (v, overtake)


def test_ers_cap_curve_matches_c52_points(rules_yaml):
    assert ers_k_cap_kw(200.0, rules=rules_yaml) == pytest.approx(350.0)  # 350 kW ceiling (C5.2.7)
    assert ers_k_cap_kw(300.0, rules=rules_yaml) == pytest.approx(300.0)  # 1800 - 5 v
    assert ers_k_cap_kw(342.0, rules=rules_yaml) == pytest.approx(60.0)  # 6900 - 20 v
    assert ers_k_cap_kw(346.0, rules=rules_yaml) == pytest.approx(0.0)  # above 345 kph: nothing
    assert ers_k_cap_kw(335.0, overtake=True, rules=rules_yaml) == pytest.approx(
        350.0
    )  # Overtake full power
    assert ers_k_cap_kw(300.0, restricted_race_sector=True, rules=rules_yaml) == pytest.approx(
        250.0
    )


def test_qualifying_may_end_lower_and_race_pace_may_not(rules_bundle):
    seg = _segments()
    store = load_store_params(rules_bundle, start_mj=load_placeholders()["start_store_mj"])
    race = optimal_policy(seg, store, rules_bundle, end_rule="charge_sustaining")
    quali = optimal_policy(seg, store, rules_bundle, end_rule="free_floor")
    assert race.soc_mj[-1] == pytest.approx(
        store.start_mj, abs=1e-6
    )  # D44: race pace is charge-sustaining
    assert quali.soc_mj[-1] <= store.start_mj + 1e-6  # D44: qualifying may end lower
    assert quali.gain_s >= race.gain_s - 1e-6  # fewer constraints, never less gain


def test_energy_saving_margin_ends_above_start(rules_bundle):
    seg = _segments()
    store = load_store_params(rules_bundle, start_mj=load_placeholders()["start_store_mj"])
    margin = 0.3  # energy_saving style margin (styles.py, ASSUMED)
    pol = optimal_policy(seg, store, rules_bundle, end_rule="margin", margin_mj=margin)
    rep = check_feasibility(pol, seg, store, rules_bundle, end_rule="margin", margin_mj=margin)
    assert rep["ok"], rep
    assert pol.soc_mj[-1] >= store.start_mj + margin - 1e-6


def test_greedy_oracle_when_only_the_store_binds(rules_yaml):
    # Two segments at 200 kph (cap 350 kW), dt chosen so each cap is 0.6 MJ; no harvest; start 1.0 MJ.
    # Greedy by benefit: the 0.05 s/MJ segment takes 0.6 MJ, the 0.02 s/MJ one the remaining 0.4 MJ.
    dt = 0.6 / 0.35
    seg = ErsSegments(
        speed_kph=np.array([200.0, 200.0]),
        dt_s=np.array([dt, dt]),
        deploy_benefit_s_per_mj=np.array([0.05, 0.02]),
        harvest_cost_s_per_mj=np.zeros(2),
        harvest_cap_kw=np.zeros(2),
        overtake=np.zeros(2, dtype=bool),
        restricted=np.zeros(2, dtype=bool),
        kind=np.array(["straight", "straight"]),
    )
    store = StoreParams(
        start_mj=1.0, window_mj=4.0, recharge_limit_mj=8.5, eta_deploy=1.0, eta_harvest=1.0
    )
    pol = optimal_policy(seg, store, rules_yaml, end_rule="free_floor")
    assert pol.deploy_mj == pytest.approx([0.6, 0.4], abs=1e-6)
    assert pol.gain_s == pytest.approx(0.05 * 0.6 + 0.02 * 0.4, abs=1e-8)


def test_optimum_matches_existing_ipopt_deployment_ocp_when_efficiency_is_one(rules_yaml):
    """With unit store efficiency and the optimal harvest fixed, the existing parc.lab.energy_ocp solves the
    same deployment problem: the two gains must agree. This ties the new LP to the W5-era code."""
    seg = _segments()
    store = StoreParams(
        start_mj=2.0, window_mj=4.0, recharge_limit_mj=8.5, eta_deploy=1.0, eta_harvest=1.0
    )
    joint = optimal_policy(seg, store, rules_yaml, end_rule="charge_sustaining")
    harvest = np.clip(joint.harvest_mj, 0.0, None)
    ocp = solve_deployment_ocp(
        speed_kph=seg.speed_kph,
        dt_s=seg.dt_s,
        benefit_s_per_mj=seg.deploy_benefit_s_per_mj,
        initial_energy_mj=2.0,
        harvest_mj=harvest,
        overtake=seg.overtake,
        restricted_race_sector=seg.restricted,
        terminal_energy_mj=2.0,
        smoothness_weight=1e-10,
        rules=rules_yaml,
    )
    deploy_gain = float(np.sum(seg.deploy_benefit_s_per_mj * joint.deploy_mj))
    assert ocp.predicted_time_gain_s == pytest.approx(deploy_gain, rel=1e-4, abs=1e-5)


def test_rule_based_policy_is_charge_sustaining_and_feasible(rules_bundle):
    seg = _segments()
    store = load_store_params(rules_bundle, start_mj=load_placeholders()["start_store_mj"])
    pol = rule_based_policy(seg, store, rules_bundle)
    assert pol.status == "charge_sustaining"
    rep = check_feasibility(pol, seg, store, rules_bundle, end_rule="charge_sustaining")
    assert rep["ok"], rep


def test_time_trace_by_class_sums_to_the_total(rules_bundle):
    seg = _segments()
    store = load_store_params(rules_bundle, start_mj=load_placeholders()["start_store_mj"])
    opt = optimal_policy(seg, store, rules_bundle)
    rule = rule_based_policy(seg, store, rules_bundle)
    for pol in (opt, rule):
        by_kind = gain_by_kind(pol, seg)
        assert sum(by_kind.values()) == pytest.approx(pol.gain_s, abs=1e-9)
    diff = {
        k: gain_by_kind(opt, seg)[k] - gain_by_kind(rule, seg)[k]
        for k in ("straight", "corner", "braking")
    }
    assert sum(diff.values()) == pytest.approx(
        opt.gain_s - rule.gain_s, abs=1e-9
    )  # HLD 14: where it arises


def test_placeholder_sensitivities_are_labelled_and_speed_banded():
    raw = load_placeholders()
    assert "ASSUMED" in raw["status"]
    speeds = np.array([50.0, 200.0, 260.0, 310.0])
    assert list(benefit_s_per_mj(speeds, raw["deploy_benefit_bands"])) == pytest.approx(
        [0.09, 0.06, 0.045, 0.03]
    )


def test_overtake_mode_raises_the_deploy_ceiling_at_speed(rules_yaml):
    # Overtake holds full power to 337.5 kph; the normal curve has already tapered there
    assert ers_k_cap_kw(335.0, overtake=False, rules=rules_yaml) < ers_k_cap_kw(
        335.0, overtake=True, rules=rules_yaml
    )
