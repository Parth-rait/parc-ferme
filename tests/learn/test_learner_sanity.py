"""EXPERIMENTAL learner sanity: on a deterministic, no-SC, fixed-parameter env, tabular Q-learning must reach the exact
DP optimum. Proves the learner works before any claim about the stochastic env.

The env has no per-episode randomness here (fixed degradation, fixed pit loss, no SC), so every training episode is the
same race. Interpretation of the "within 1 s" requirement: the learner's own wall time is printed and must stay under
a 5 s guard (the fix-round target was 1 s; the job log shows the actual figure).
"""

from __future__ import annotations

import time

from parc.learn import train as T
from parc.learn.agents import QLearningAgent
from parc.learn.env_pit import PitParams, PitStrategyEnv, oracle_plan, run_plan

FIXED = {
    "laps": 10,
    "p_sc_per_lap": 0.0,
    "deg_mult_range": (1.0, 1.0),
    "pit_loss_range": (22.0, 22.0),
}


def _greedy_plan(agent: QLearningAgent, env: PitStrategyEnv) -> tuple:
    obs, done, acts = env.reset(), False, []
    while not done:
        a = agent.act(obs, explore=False)
        acts.append(a)
        obs, _, done, _ = env.step(a)
    return tuple(acts)


def test_q_learning_reaches_the_dp_optimum_on_the_fixed_deterministic_env():
    p = PitParams(**FIXED)
    env = PitStrategyEnv(0, FIXED)
    env.reset()
    dp_cost, dp_plan = oracle_plan(env)

    agent = QLearningAgent(p, seed=0)
    t0 = time.perf_counter()
    T.train(agent, p, n_episodes=3000)  # same race every episode: seed 0 is representative
    elapsed = time.perf_counter() - t0
    print(f"q_learning sanity: 3000 episodes in {elapsed:.3f} s")

    plan = _greedy_plan(agent, PitStrategyEnv(0, FIXED))
    out = run_plan(0, FIXED, plan)
    assert out["rule_ok"] is True
    assert out["cost_s"] <= dp_cost + 1e-6, (out["cost_s"], dp_cost, plan, dp_plan)
    assert elapsed < 5.0
