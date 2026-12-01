"""The DC-bus energy counting convention (conventions 0.2), read by the Lab; world/scripts/parc/verify-conventions-v02.ts
reads the same fixture. Expected values were derived outside both implementations (exact rational arithmetic)."""

from __future__ import annotations

import inspect
import json
import math
import re
from pathlib import Path

import pytest
import yaml

from parc.lab.ledger import replay_bus_ledger

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "contracts" / "fixtures" / "conventions_v0_2.json").read_text())
LEDGER = FIXTURE["energy_ledger"]
TOL = FIXTURE["tolerances"]["energy_j"]


def _replay():
    i = LEDGER["inputs"]
    return replay_bus_ledger(
        [s["shaft_power_w"] for s in LEDGER["steps"]],
        dt_s=i["dt_s"],
        store_start_j=i["store_start_j"],
        store_max_j=i["store_max_j"],
        motor_deploy_efficiency=i["motor_deploy_efficiency"],
        store_deploy_efficiency=i["store_deploy_efficiency"],
        motor_harvest_efficiency=i["motor_harvest_efficiency"],
        store_harvest_efficiency=i["store_harvest_efficiency"],
        deploy_allowance_per_lap_j=i["deploy_allowance_per_lap_j"],
        reset_counters_after=[i["timing_line_crossed_after_step"]],
    )


def test_the_fixture_is_conventions_0_2_for_one_profile_and_counts_at_the_bus():
    assert FIXTURE["conventions_version"] == "0.2" and re.fullmatch(
        r"\d+\.\d+", FIXTURE["conventions_version"]
    )
    assert FIXTURE["energy_counting_point"] == "dc_bus"
    assert FIXTURE["car_profile"] == "f12026-car"
    assert FIXTURE["provenance"]["label"] == "MODELLED"


def test_the_inputs_are_the_owner_assumptions_and_multiply_to_the_round_trips():
    a = {
        e["rule_id"]: e
        for e in yaml.safe_load((ROOT / "config/rules/2026/assumptions.yaml").read_text())[
            "entries"
        ]
    }
    i = LEDGER["inputs"]
    assert (
        i["motor_deploy_efficiency"] == a["ASSUMED_ERS_SPLIT_DEPLOY"]["value"]["motor_efficiency"]
    )
    assert (
        i["store_harvest_efficiency"] == a["ASSUMED_ERS_SPLIT_HARVEST"]["value"]["store_efficiency"]
    )
    assert i["motor_deploy_efficiency"] * i["store_deploy_efficiency"] == pytest.approx(
        FIXTURE["world_reference"]["deploy_efficiency_round_trip"], abs=1e-12
    )
    assert i["motor_harvest_efficiency"] * i["store_harvest_efficiency"] == pytest.approx(
        FIXTURE["world_reference"]["harvest_efficiency_round_trip"], abs=1e-12
    )


def test_the_replay_matches_the_expected_values_at_every_step():
    got, exp = _replay(), LEDGER["expected"]
    assert len(got) == len(exp)
    for g, e in zip(got, exp, strict=True):
        for key in (
            "applied_shaft_power_w",
            "energy_j",
            "lap_deploy_j",
            "lap_harvest_j",
            "spilled_harvest_j",
        ):
            assert math.isclose(getattr(g, key), e[key], rel_tol=0, abs_tol=TOL), (e["k"], key)


def test_energy_conservation_at_the_bus():
    got = _replay()
    i = LEDGER["inputs"]
    cut = i["timing_line_crossed_after_step"]
    deploy = got[cut].lap_deploy_j + got[-1].lap_deploy_j
    harvest = got[cut].lap_harvest_j + got[-1].lap_harvest_j
    spilled = sum(s.spilled_harvest_j for s in got)
    delta = got[-1].energy_j - i["store_start_j"]
    stored_minus_withdrawn = (
        harvest * i["store_harvest_efficiency"] - spilled - deploy / i["store_deploy_efficiency"]
    )
    assert delta == pytest.approx(stored_minus_withdrawn, abs=TOL)
    exp = LEDGER["expected_conservation"]
    assert delta == pytest.approx(exp["energy_final_minus_initial_j"], abs=TOL)
    assert harvest == pytest.approx(exp["harvest_bus_total_j"], abs=TOL)
    assert deploy == pytest.approx(exp["deploy_bus_total_j"], abs=TOL)
    assert spilled == pytest.approx(exp["spilled_total_j"], abs=TOL)
    assert abs(exp["residual_j"]) < TOL


def test_the_bus_counters_are_not_the_store_side_counters():
    # the same shaft powers counted store side (convention 0.1) give other counters: the counting point is a convention
    from parc.lab.ledger import replay_ledger

    i = LEDGER["inputs"]
    store = replay_ledger(
        [s["shaft_power_w"] for s in LEDGER["steps"]],
        dt_s=i["dt_s"],
        store_start_j=i["store_start_j"],
        store_max_j=i["store_max_j"],
        deploy_efficiency=i["motor_deploy_efficiency"] * i["store_deploy_efficiency"],
        harvest_efficiency=i["motor_harvest_efficiency"] * i["store_harvest_efficiency"],
        deploy_cap_per_lap_j=i["deploy_allowance_per_lap_j"],
        extra_deploy_j=0.0,
        reset_counters_after=[i["timing_line_crossed_after_step"]],
    )
    bus = _replay()
    assert store[0].lap_deploy_j > bus[0].lap_deploy_j  # P/0.95 against P/sqrt(0.95)
    assert store[1].lap_harvest_j < bus[1].lap_harvest_j  # P x 0.92 against P x sqrt(0.92)


def test_the_bus_ledger_has_no_defaults():
    sig = inspect.signature(replay_bus_ledger)
    assert all(p.default is inspect.Parameter.empty for p in sig.parameters.values())
