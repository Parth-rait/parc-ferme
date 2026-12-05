"""EXPERIMENTAL pit env: legality, determinism by seed, and oracle consistency (Lab toy model, not the World)."""

from __future__ import annotations

import numpy as np
import pytest

from parc.learn.env_pit import (
    PitStrategyEnv,
    half_distance_plan,
    no_stop_plan,
    oracle_plan,
    run_plan,
)


def _random_legal_rollout(seed: int, rng_seed: int) -> list[float]:
    env = PitStrategyEnv(seed)
    obs = env.reset()
    rng = np.random.default_rng(rng_seed)
    rewards, done = [], False
    while not done:
        legal = obs["legal_actions"]
        a = int(legal[rng.integers(len(legal))])
        obs, r, done, _ = env.step(a)
        rewards.append(r)
    return rewards


def test_pit_on_last_lap_and_beyond_stop_cap_is_refused():
    env = PitStrategyEnv(1, {"laps": 8, "max_stops": 1})
    env.reset()
    for _ in range(6):
        env.step(0)  # laps 1..6 stay
    assert env.legal_actions() == [1, 3]  # lap 7 = second-to-last, rule unmet: forced pit to an unused compound
    with pytest.raises(ValueError):
        env.step(0)
    env.step(3)  # pit to hard on lap 7
    assert env.legal_actions() == [0]  # lap 8 (last) and the stop cap is used up
    with pytest.raises(ValueError):
        env.step(1)

    env = PitStrategyEnv(1, {"laps": 8, "max_stops": 1})
    env.reset()
    env.step(1)  # first stop on lap 1
    assert 1 not in env.legal_actions() and 0 in env.legal_actions()
    with pytest.raises(ValueError):
        env.step(2)


def test_no_stop_cannot_be_played_because_the_forced_pit_refuses_it():
    env = PitStrategyEnv(3, {"laps": 10})
    env.reset()
    for _ in range(8):
        env.step(0)
    with pytest.raises(ValueError):
        env.step(0)  # lap 9: stay is refused, a pit is forced
    assert set(env.legal_actions()) == {1, 3}


def test_half_distance_plan_is_legal_and_rule_ok():
    out = run_plan(5, {"laps": 12}, half_distance_plan(PitStrategyEnv(5, {"laps": 12}).p))
    assert out["rule_ok"] is True
    assert out["pit_laps"] == [6] and out["pit_compounds"] == ["H"]


def test_env_is_deterministic_given_seed():
    assert _random_legal_rollout(42, 7) == _random_legal_rollout(42, 7)
    assert _random_legal_rollout(42, 7) != _random_legal_rollout(43, 7)


def test_per_episode_draws_repeat_for_a_seed_and_vary_across_seeds():
    a, b = PitStrategyEnv(11), PitStrategyEnv(11)
    assert a.real == b.real
    assert PitStrategyEnv(12).real != a.real


def test_observation_exposes_only_the_agent_visible_state():
    env = PitStrategyEnv(2, {"laps": 10})
    obs = env.reset()
    assert set(["lap", "laps_left", "tyre_age", "compound", "compounds_used", "rule_met", "stops", "sc"]) <= set(obs)
    assert "deg_mult" not in obs and "pit_loss_s" not in obs
    assert obs["sc"] == env.real.sc[0]


def test_replaying_the_oracle_plan_reproduces_the_oracle_cost():
    for s in range(20):
        env = PitStrategyEnv(s, {"laps": 15})
        env.reset()
        cost, plan = oracle_plan(env)
        out = run_plan(s, {"laps": 15}, plan)
        assert out["cost_s"] == pytest.approx(cost, abs=1e-9), s
        assert out["rule_ok"] is True
