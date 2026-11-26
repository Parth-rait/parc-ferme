"""Regression tests for the known Lab defects found on 25 November 2026 (build prompt, W0 task b2).

Each test failed on the code as found, for the reason in its docstring.
"""

import numpy as np
import pytest

from parc.lab.energy_ocp import solve_deployment_ocp
from parc.lab.pace import CompoundPace, PaceModel
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.race import (
    IllegalStrategyError,
    RaceScenario,
    Stint,
    Strategy,
    evaluate_strategy,
    search_one_stop,
)


@pytest.fixture
def flat_pace():
    """Every lap is 90 s on any compound: only the stop and neutralisation terms can differ."""
    return PaceModel(
        base_lap_s=90.0,
        fuel_s_per_lap=0.0,
        compounds={"C2": CompoundPace(0.0, 0.0), "C3": CompoundPace(0.0, 0.0)},
    )


@pytest.fixture
def wear_pace():
    return PaceModel(
        base_lap_s=90.0,
        fuel_s_per_lap=0.0,
        compounds={"C2": CompoundPace(0.0, 0.05), "C3": CompoundPace(0.0, 0.08)},
    )


def _scenario(total, sc_lap):
    states = ["green"] * total
    states[sc_lap - 1] = "sc"
    return RaceScenario(tuple(states), tuple([0.0] * total))


def test_pit_loss_uses_the_state_of_the_stop_lap(flat_pace, race_parameters):
    """The stop is made at the end of lap 10. It used the state of lap 11, the new stint's first lap."""
    params = race_parameters(20)
    plan = Strategy((Stint("C2", 1, 10), Stint("C3", 11, 20)))
    sc_lap_time = 90.0 * params.sc_lap_time_multiplier
    base = 19 * 90.0 + sc_lap_time

    stop_under_sc = evaluate_strategy(plan, flat_pace, params, _scenario(20, 10))
    stop_after_sc = evaluate_strategy(plan, flat_pace, params, _scenario(20, 11))

    assert stop_under_sc == pytest.approx(
        base + params.pit_loss_green_s * params.pit_loss_sc_multiplier
    )
    assert stop_after_sc == pytest.approx(base + params.pit_loss_green_s)


def test_illegal_strategy_is_a_typed_value_error():
    plan = Strategy((Stint("C2", 1, 20),))
    with pytest.raises(IllegalStrategyError, match="two compounds"):
        plan.validate(20, maximum_sets=13, require_two_compounds=True)
    assert issubclass(IllegalStrategyError, ValueError)


def test_search_does_not_swallow_unexpected_errors(
    flat_pace, monkeypatch, race_parameters, assumptions
):
    """search_one_stop caught every ValueError, so a real defect looked like 'no legal strategy'."""

    def broken(*args, **kwargs):
        raise ValueError("boom: scoring defect")

    monkeypatch.setattr("parc.lab.race.score_strategy", broken)
    with pytest.raises(ValueError, match="boom"):
        search_one_stop(
            flat_pace,
            race_parameters(12),
            compounds=("C2", "C3"),
            neutralisation=assumptions.neutralisation,
            min_stint_laps=3,
            scenarios=2,
        )


def test_search_still_skips_illegal_candidates(flat_pace, race_parameters, assumptions):
    scores = search_one_stop(
        flat_pace,
        race_parameters(12),
        compounds=("C2", "C3"),
        neutralisation=assumptions.neutralisation,
        min_stint_laps=3,
        scenarios=2,
        inventory={"C2": 1, "C3": 1},
    )
    assert scores


def test_used_tyre_set_starts_at_its_age(wear_pace, race_parameters):
    """A new stint always started at age 0, so a used set cost nothing."""
    params = race_parameters(20)
    scenario = RaceScenario(tuple(["green"] * 20), tuple([0.0] * 20))
    fresh = Strategy((Stint("C2", 1, 10), Stint("C3", 11, 20)))
    used = Strategy((Stint("C2", 1, 10), Stint("C3", 11, 20, start_age_eq=5.0)))
    gap = evaluate_strategy(used, wear_pace, params, scenario) - evaluate_strategy(
        fresh, wear_pace, params, scenario
    )
    assert gap == pytest.approx(0.08 * 5.0 * 10)


def test_first_stint_can_start_on_a_used_set(wear_pace, race_parameters):
    params = race_parameters(20)
    scenario = RaceScenario(tuple(["green"] * 20), tuple([0.0] * 20))
    fresh = Strategy((Stint("C2", 1, 10), Stint("C3", 11, 20)))
    used = Strategy((Stint("C2", 1, 10, start_age_eq=3.0), Stint("C3", 11, 20)))
    gap = evaluate_strategy(used, wear_pace, params, scenario) - evaluate_strategy(
        fresh, wear_pace, params, scenario
    )
    assert gap == pytest.approx(0.05 * 3.0 * 10)


def test_negative_start_age_is_rejected():
    plan = Strategy((Stint("C2", 1, 10, start_age_eq=-1.0), Stint("C3", 11, 20)))
    with pytest.raises(IllegalStrategyError, match="age"):
        plan.validate(20, maximum_sets=13, require_two_compounds=True)


def test_energy_ocp_default_terminal_state_is_cyclic(rules):
    """The terminal state of charge defaulted to 0 MJ, which spends the store every lap."""
    schedule = solve_deployment_ocp(
        speed_kph=np.array([250.0, 250.0, 250.0]),
        dt_s=np.array([1.0, 1.0, 1.0]),
        benefit_s_per_mj=np.array([1.0, 5.0, 1.0]),
        initial_energy_mj=1.0,
        harvest_mj=np.array([0.2, 0.0, 0.2]),
        rules=rules,
    )
    assert schedule.soc_mj[0] == pytest.approx(1.0)
    assert schedule.soc_mj[-1] == pytest.approx(1.0, abs=1e-6)


def _loop(n, envelope_unused=None):
    length = 4800.0
    ds = np.full(n, length / n)
    kappa = np.zeros(n)
    scale = n / 240.0
    for a, b, v in [(30, 42, 0.010), (85, 97, -0.014), (145, 158, 0.008), (205, 216, -0.012)]:
        kappa[int(a * scale) : int(b * scale)] = v
    return TrackLine(ds, kappa, name=f"loop-{n}")


def test_qss_lap_time_converges_under_mesh_refinement(envelope):
    """Verification, not a regression: lap time must settle as the mesh is refined (D09 asks for 1 m)."""
    t = {n: solve_qss(_loop(n), envelope).lap_time_s for n in (120, 240, 480)}
    coarse = abs(t[240] - t[120])
    fine = abs(t[480] - t[240])
    assert fine <= coarse + 1e-9
    assert fine / t[480] < 5e-4  # PLAN.md W0: under 0.05 % when ds is halved
