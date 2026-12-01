"""The Lab battery ledger on the DC-bus convention (W2 T9, conventions 0.2).

    E[k+1] = E[k] + storeHarvest * P_bus_harvest * dt - P_bus_deploy * dt / storeDeploy

Powers are at the DC bus (C5.2.7, C5.2.8, C5.2.10, C5.2.14); the store sits behind the battery efficiency. The split of
the World's round trips (0.95 deploy, 0.92 harvest) between motor and store is the owner's ASSUMED equal split.
Without a split `step_powertrain` is the old store-convention path, unchanged."""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import pytest

from parc.lab.powertrain import (
    EnergyState,
    ErsSplit,
    dc_bus_store_step,
    step_powertrain,
)
from parc.lab.rules import RuleSet

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "config/rules/2026/fia-2026-rules-bundle.yaml"
FIXTURE = json.loads((ROOT / "contracts/fixtures/conventions_v0_2.json").read_text())[
    "energy_ledger"
]


def test_a_hand_computed_three_step_ledger():
    s = ErsSplit(
        motor_deploy=0.9,
        store_deploy=0.8,
        motor_harvest=0.9,
        store_harvest=0.9,
        check_products=False,
    )
    e = 2.0
    # 1: deploy 100 kW at the bus for 10 s = 1.0 MJ at the bus; the store gives 1.0 / 0.8 = 1.25 MJ
    e = dc_bus_store_step(e, bus_deploy_kw=100.0, bus_harvest_kw=0.0, dt_s=10.0, split=s).energy_mj
    assert e == pytest.approx(0.75, abs=1e-12)
    # 2: harvest 200 kW at the bus for 10 s = 2.0 MJ at the bus; the store keeps 0.9 x 2.0 = 1.8 MJ
    e = dc_bus_store_step(e, bus_deploy_kw=0.0, bus_harvest_kw=200.0, dt_s=10.0, split=s).energy_mj
    assert e == pytest.approx(2.55, abs=1e-12)
    # 3: deploy 50 kW for 10 s = 0.5 MJ at the bus; the store gives 0.625 MJ
    e = dc_bus_store_step(e, bus_deploy_kw=50.0, bus_harvest_kw=0.0, dt_s=10.0, split=s).energy_mj
    assert e == pytest.approx(1.925, abs=1e-12)


def test_the_split_products_must_be_the_world_round_trips_to_1e_12():
    ErsSplit(0.95, 1.0, 0.92, 1.0)  # products 0.95 and 0.92
    with pytest.raises(ValueError, match="round trip"):
        ErsSplit(0.95, 1.0, 0.9201, 1.0)
    with pytest.raises(ValueError, match="round trip"):
        ErsSplit(0.9, 1.0, 0.92, 1.0)
    with pytest.raises(ValueError, match="efficienc"):
        ErsSplit(1.2, 0.95 / 1.2, 0.92, 1.0)


def test_the_split_is_read_from_the_owner_assumptions_and_multiplies_to_the_round_trips():
    rules = RuleSet.from_bundle(BUNDLE, on=date(2026, 10, 19), allow_open=True)
    s = ErsSplit.from_assumptions(rules.owner_assumptions)
    assert abs(s.motor_deploy * s.store_deploy - 0.95) < 1e-12
    assert abs(s.motor_harvest * s.store_harvest - 0.92) < 1e-12
    assert (
        s.motor_deploy == s.store_deploy == math.sqrt(0.95)
    )  # the equal split, ASSUMED by the owner
    assert s.motor_harvest == s.store_harvest == math.sqrt(0.92)
    with pytest.raises(ValueError, match="ASSUMED_ERS_SPLIT_DEPLOY"):
        ErsSplit.from_assumptions({})


def test_the_conventions_v02_fixture_replayed_through_the_lab_gives_the_same_store_trace():
    i = FIXTURE["inputs"]
    split = ErsSplit(
        i["motor_deploy_efficiency"],
        i["store_deploy_efficiency"],
        i["motor_harvest_efficiency"],
        i["store_harvest_efficiency"],
    )
    energy = i["store_start_j"] / 1e6
    lap_deploy_mj = 0.0
    allowance_mj = i["deploy_allowance_per_lap_j"] / 1e6
    for step, exp in zip(FIXTURE["steps"], FIXTURE["expected"], strict=True):
        p = step["shaft_power_w"] / 1000.0
        dt = i["dt_s"]
        out = dc_bus_store_step(
            energy,
            bus_deploy_kw=max(p, 0.0) / split.motor_deploy,
            bus_harvest_kw=max(-p, 0.0) * split.motor_harvest,
            dt_s=dt,
            split=split,
            store_max_mj=i["store_max_j"] / 1e6,
            deploy_room_mj=allowance_mj - lap_deploy_mj,
        )
        energy = out.energy_mj
        lap_deploy_mj += out.bus_deploy_mj
        assert energy * 1e6 == pytest.approx(exp["energy_j"], abs=1e-6), exp["k"]
        assert out.spilled_mj * 1e6 == pytest.approx(exp["spilled_harvest_j"], abs=1e-6), exp["k"]
        if step["k"] == i["timing_line_crossed_after_step"]:
            lap_deploy_mj = 0.0


def test_the_store_convention_path_is_unchanged_without_a_split(rules):
    a = step_powertrain(
        EnergyState(energy_mj=3.0), speed_kph=100, dt_s=1.0, requested_deploy_kw=200, rules=rules
    )
    assert a.state.energy_mj == pytest.approx(2.8)
    b = step_powertrain(
        EnergyState(energy_mj=3.0),
        speed_kph=100,
        dt_s=1.0,
        requested_deploy_kw=200,
        split=None,
        rules=rules,
    )
    assert b == a


def test_with_a_split_the_step_powers_are_bus_powers_and_the_store_takes_the_battery_loss(rules):
    s = ErsSplit(
        motor_deploy=0.9,
        store_deploy=0.8,
        motor_harvest=0.9,
        store_harvest=0.9,
        check_products=False,
    )
    d = step_powertrain(
        EnergyState(energy_mj=3.0),
        speed_kph=100,
        dt_s=1.0,
        requested_deploy_kw=200,
        split=s,
        rules=rules,
    )
    assert d.deployed_kw == pytest.approx(200.0)  # bus power, below the 350 kW cap at 100 km/h
    assert d.state.energy_mj == pytest.approx(3.0 - 0.2 / 0.8, abs=1e-12)
    h = step_powertrain(
        EnergyState(energy_mj=3.0),
        speed_kph=100,
        dt_s=1.0,
        requested_harvest_kw=300,
        split=s,
        rules=rules,
    )
    assert h.state.harvested_this_lap_mj == pytest.approx(
        0.3
    )  # the counter is at the bus (C5.2.10)
    assert h.state.energy_mj == pytest.approx(3.0 + 0.9 * 0.3, abs=1e-12)


def test_the_deploy_cap_applies_to_the_bus_and_the_store_limit_to_what_the_store_can_give(rules):
    s = ErsSplit(
        motor_deploy=0.9,
        store_deploy=0.8,
        motor_harvest=0.9,
        store_harvest=0.9,
        check_products=False,
    )
    # 0.2 MJ in the store gives at most 0.2 * 0.8 = 0.16 MJ at the bus
    r = step_powertrain(
        EnergyState(energy_mj=0.2),
        speed_kph=250,
        dt_s=1.0,
        requested_deploy_kw=350,
        split=s,
        rules=rules,
    )
    assert r.deployed_kw == pytest.approx(160.0)
    assert r.state.energy_mj == pytest.approx(0.0, abs=1e-12)
    cap = step_powertrain(
        EnergyState(energy_mj=4.0),
        speed_kph=340,
        dt_s=1.0,
        requested_deploy_kw=350,
        split=s,
        rules=rules,
    )
    assert cap.deployed_kw == pytest.approx(100.0)
