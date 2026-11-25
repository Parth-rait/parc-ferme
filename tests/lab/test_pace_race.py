import numpy as np
import pytest

from parc.lab.pace import CompoundPace, PaceModel, one_stop_optimum_lap, one_stop_regret_s
from parc.lab.race import (
    RaceParameters,
    Stint,
    Strategy,
    evaluate_strategy,
    sample_scenario,
    search_one_stop,
)


@pytest.fixture
def pace():
    return PaceModel(
        base_lap_s=90.0,
        fuel_s_per_lap=0.02,
        compounds={
            "C1": CompoundPace(0.5, 0.03, 0.0001),
            "C2": CompoundPace(0.2, 0.05, 0.0001),
            "C3": CompoundPace(0.0, 0.08, 0.0002),
        },
    )


def test_lap_time_formula(pace):
    value = pace.predict_green_lap("C2", tyre_age_eq=10, fuel_left_eq=20)
    assert value == pytest.approx(90.0 + 0.2 + 0.5 + 0.01 + 0.4)


def test_one_stop_closed_form_and_regret():
    stop = one_stop_optimum_lap(
        wear_first=0.04,
        wear_second=0.08,
        total_laps=57,
        offset_second_minus_first_s=0.3,
        first_set_starting_age=0,
    )
    assert stop > 0
    assert one_stop_regret_s(wear_first=0.04, wear_second=0.08, stop_lap_error=0) == 0
    assert one_stop_regret_s(wear_first=0.04, wear_second=0.08, stop_lap_error=2) == pytest.approx(
        0.24
    )


def test_strategy_requires_contiguous_stints():
    plan = Strategy((Stint("C2", 1, 20), Stint("C3", 22, 57)))
    with pytest.raises(ValueError, match="contiguous"):
        plan.validate(57)


def test_strategy_checks_compound_rule_and_inventory():
    same_compound = Strategy((Stint("C2", 1, 57),))
    with pytest.raises(ValueError, match="two compounds"):
        same_compound.validate(57)
    two_stints = Strategy((Stint("C2", 1, 25), Stint("C3", 26, 57)))
    with pytest.raises(ValueError, match="insufficient"):
        two_stints.validate(57, inventory={"C2": 0, "C3": 1})


def test_scenario_sampling_is_seed_reproducible():
    kwargs = dict(
        total_laps=57,
        p_sc_start_per_green_lap=0.02,
        p_vsc_start_per_green_lap=0.03,
    )
    a = sample_scenario(**kwargs, rng=np.random.default_rng(5))
    b = sample_scenario(**kwargs, rng=np.random.default_rng(5))
    assert a == b


def test_race_evaluator_adds_pit_loss_and_is_deterministic(pace):
    parameters = RaceParameters(total_laps=20)
    scenario = sample_scenario(
        20,
        p_sc_start_per_green_lap=0,
        p_vsc_start_per_green_lap=0,
        rng=np.random.default_rng(0),
    )
    one = Strategy((Stint("C2", 1, 20),))
    two = Strategy((Stint("C2", 1, 10), Stint("C3", 11, 20)))
    # The evaluator can check a one-compound plan when explicitly asked to bypass the sporting rule.
    t_one = evaluate_strategy(one, pace, parameters, scenario, require_two_compounds=False)
    t_two = evaluate_strategy(two, pace, parameters, scenario, require_two_compounds=True)
    assert t_two > t_one
    assert t_two - t_one > parameters.pit_loss_green_s - 10.0


def test_strategy_search_returns_ranked_candidates(pace):
    scores = search_one_stop(
        pace,
        RaceParameters(total_laps=24),
        compounds=("C1", "C2", "C3"),
        min_stint_laps=4,
        scenarios=8,
        seed=4,
    )
    assert scores
    means = [s.mean_time_s for s in scores]
    assert means == sorted(means)
    assert scores[0].scenario_count == 8


def test_race_scenario_rejects_non_finite_noise(pace):
    from parc.lab.race import RaceScenario

    strategy = Strategy((Stint("C2", 1, 12), Stint("C3", 13, 20)))
    scenario = RaceScenario(tuple(["green"] * 20), tuple([float("nan")] + [0.0] * 19))
    with pytest.raises(ValueError, match="finite"):
        evaluate_strategy(strategy, pace, RaceParameters(total_laps=20), scenario)


def test_search_skips_inventory_infeasible_compound_pairs(pace):
    scores = search_one_stop(
        pace,
        RaceParameters(total_laps=20),
        compounds=("C1", "C2", "C3"),
        min_stint_laps=3,
        scenarios=4,
        seed=8,
        inventory={"C1": 0, "C2": 1, "C3": 1},
    )
    assert scores
    assert all({st.compound for st in score.strategy.stints} == {"C2", "C3"} for score in scores)


def test_paired_strategy_comparison_uses_shared_scenarios(pace):
    from parc.lab.race import compare_strategies_paired

    parameters = RaceParameters(total_laps=20)
    scenarios = [
        sample_scenario(
            20,
            p_sc_start_per_green_lap=0.02,
            p_vsc_start_per_green_lap=0.04,
            lap_noise_sd_s=0.1,
            rng=np.random.default_rng(seed),
        )
        for seed in range(12)
    ]
    a = Strategy((Stint("C2", 1, 10), Stint("C3", 11, 20)))
    b = Strategy((Stint("C3", 1, 10), Stint("C2", 11, 20)))
    comparison = compare_strategies_paired(a, b, pace, parameters, scenarios)
    assert comparison.scenario_count == 12
    assert comparison.standard_error_s >= 0
    assert 0 <= comparison.probability_a_faster <= 1
