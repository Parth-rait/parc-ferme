"""Energy stage: charge-sustaining styles, the qualifying-only exception (D44), harvest and benefit probes."""

import numpy as np
import pytest

from parc.lab.energy_plan import (
    EnergyPolicyError,
    acceleration_zones,
    deployment_benefits,
    harvest_from_speed,
    plan_energy,
)
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.styles import STYLE_NAMES, DrivingStyle, make_style

MASS_KG = 804.0  # MODELLED: vehicle_mass_kg in the World g-g-v context


@pytest.fixture
def ggv(capability_path):
    return envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid").envelope


@pytest.fixture
def lap(ggv):
    straight, radius, ds = 600.0, 60.0, 15.0
    length = 2 * straight + 2 * np.pi * radius
    n = int(round(length / ds))
    d = length / n
    s = np.arange(n) * d
    kappa = np.zeros(n)
    kappa[((s >= straight) & (s < straight + np.pi * radius)) | (s >= 2 * straight + np.pi * radius)] = 1 / radius
    track = TrackLine(np.full(n, d), kappa, name="energy test loop")
    return track, solve_qss(track, ggv)


@pytest.fixture
def inputs(lap, ggv, rules):
    track, q = lap
    benefit, zones, _ = deployment_benefits(track, ggv, mass_kg=MASS_KG)
    harvest = harvest_from_speed(q.speed_mps, track.ds_m, mass_kg=MASS_KG, rules=rules)
    return dict(speed_mps=q.speed_mps, ds_m=track.ds_m, benefit_s_per_mj=benefit, harvest_mj=harvest, rules=rules)


def test_benefit_is_positive_in_acceleration_zones_only(lap, ggv):
    track, q = lap
    benefit, zones, base = deployment_benefits(track, ggv, mass_kg=MASS_KG)
    assert len(zones) >= 2
    assert np.all(benefit >= 0) and benefit.max() > 0
    in_zone = np.zeros(len(benefit), dtype=bool)
    for z in zones:
        in_zone[z] = True
    assert np.all(benefit[~in_zone] == 0)
    assert base == pytest.approx(q.lap_time_s)


def test_harvest_respects_the_recharge_cap_and_is_non_negative(lap, rules):
    track, q = lap
    h = harvest_from_speed(q.speed_mps, track.ds_m, mass_kg=MASS_KG, rules=rules)
    assert np.all(h >= 0) and h.sum() <= rules.energy.recharge_per_lap_mj + 1e-9
    assert h.sum() > 0


def test_race_pace_is_charge_sustaining_over_the_lap(inputs):
    plan = plan_energy(make_style("race_pace"), initial_energy_mj=2.0, **inputs)
    soc = plan.schedule.soc_mj
    assert plan.schedule.solver_status == "Solve_Succeeded"
    assert soc[-1] >= soc[0] - 1e-6
    assert np.all(soc >= -1e-8) and np.all(soc <= 4.0 + 1e-8)
    assert plan.schedule.deployed_kw.max() > 0


def test_only_qualifying_may_end_below_its_start(inputs):
    q = plan_energy(make_style("qualifying"), initial_energy_mj=2.0, **inputs)
    assert q.schedule.soc_mj[-1] < q.schedule.soc_mj[0] - 0.5
    race = plan_energy(make_style("race_pace"), initial_energy_mj=2.0, **inputs)
    # more energy to spend cannot buy less predicted time gain
    assert q.schedule.predicted_time_gain_s >= race.schedule.predicted_time_gain_s - 1e-9


@pytest.mark.parametrize("name", [n for n in STYLE_NAMES if n != "qualifying"])
def test_every_other_style_refuses_to_end_below_its_start(name, inputs):
    with pytest.raises(EnergyPolicyError, match="D44"):
        plan_energy(make_style(name), initial_energy_mj=2.0, terminal_energy_mj=1.0, **inputs)


@pytest.mark.parametrize("name", [n for n in STYLE_NAMES if n != "qualifying"])
def test_no_other_style_can_be_built_with_a_free_floor(name):
    with pytest.raises(ValueError, match="D44"):
        DrivingStyle(name=name, energy_end="free_floor")


def test_energy_saving_ends_above_its_start(inputs):
    plan = plan_energy(make_style("energy_saving"), initial_energy_mj=2.0, **inputs)
    assert plan.schedule.soc_mj[-1] >= 2.0 + 0.3 - 1e-6


def test_attack_may_use_the_overtake_curve_in_its_zone_but_stays_charge_sustaining(inputs):
    zone = ((1000.0, 1500.0),)
    attack = plan_energy(make_style("attack", overtake_zones_s_m=zone), initial_energy_mj=2.0, **inputs)
    race = plan_energy(make_style("race_pace"), initial_energy_mj=2.0, **inputs)
    assert attack.schedule.soc_mj[-1] >= 2.0 - 1e-6
    assert attack.schedule.predicted_time_gain_s >= race.schedule.predicted_time_gain_s - 1e-9


def test_acceleration_zones_partition_the_accelerating_segments(lap):
    track, q = lap
    zones = acceleration_zones(q.speed_mps, track.ds_m)
    seen = np.concatenate(zones)
    assert len(seen) == len(set(seen.tolist()))
    accel = (np.roll(q.speed_mps, -1) ** 2 - q.speed_mps**2) / (2 * track.ds_m)
    assert set(seen.tolist()) == set(np.where(accel > 0.3)[0].tolist())
