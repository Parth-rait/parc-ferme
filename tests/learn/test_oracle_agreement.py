"""EXPERIMENTAL oracle agreement: the env's lap sums match W6 one-stop analytic results, and the exact
hindsight DP matches brute force on a tiny race with SC on. Lab toy model only, not the World."""

from __future__ import annotations

import itertools

import pytest

from parc.lab.w6_oracle import OneStopParams, analytic_optimum, total_time
from parc.learn.env_pit import PitStrategyEnv, oracle_plan, run_plan

# W6 one-stop case (same numbers as tests/lab/test_w6_one_stop_oracle.py).
W6 = OneStopParams(
    laps=40,
    base_first=90.0,
    base_second=89.6,
    deg_first=0.05,
    deg_second=0.03,
    fuel_slope=0.03,
    pit_loss=22.0,
)
W6_ENV = {
    "laps": 40,
    "base_lap_s": 90.0,
    "offsets_s": (500.0, 0.0, -0.4),  # soft made prohibitively slow so only the hard stop is in play
    "deg_s_per_lap": (0.05, 0.05, 0.03),
    "fuel_slope": 0.03,
    "deg_mult_range": (1.0, 1.0),
    "pit_loss_range": (22.0, 22.0),
    "p_sc_per_lap": 0.0,
    "max_stops": 1,
}


def test_env_lap_sum_equals_w6_total_time_for_every_stop_lap():
    for x in range(2, W6.laps):
        plan = [0] * (x - 1) + [3] + [0] * (W6.laps - x)  # pit to hard at the end of lap x
        out = run_plan(0, W6_ENV, plan)
        assert out["rule_ok"] is True
        assert out["race_time_s"] == pytest.approx(total_time(W6, x), abs=1e-9), x


def test_exact_oracle_matches_w6_analytic_optimum_on_the_simple_case():
    x_star, best = analytic_optimum(W6)
    env = PitStrategyEnv(0, W6_ENV)
    env.reset()
    cost, plan = oracle_plan(env)
    assert plan[best - 1] == 3  # the oracle pits to hard at the analytic lap
    assert [i + 1 for i, a in enumerate(plan) if a != 0] == [best]
    assert cost == pytest.approx(total_time(W6, best), abs=1e-9)


def test_exact_oracle_matches_brute_force_on_tiny_race_with_sc():
    tiny = {"laps": 7, "p_sc_per_lap": 0.3, "max_stops": 3}
    for seed in range(4):
        env = PitStrategyEnv(seed, tiny)
        env.reset()
        assert any(env.real.sc), "the case must contain SC laps"
        cost, plan = oracle_plan(env)
        best = None
        for seq in itertools.product(range(4), repeat=tiny["laps"]):
            try:
                out = run_plan(seed, tiny, seq)
            except ValueError:
                continue  # illegal sequence (pit on last lap or past the stop cap)
            if best is None or out["cost_s"] < best:
                best = out["cost_s"]
        assert cost == pytest.approx(best, abs=1e-9), seed
        assert run_plan(seed, tiny, plan)["cost_s"] == pytest.approx(cost, abs=1e-9)
