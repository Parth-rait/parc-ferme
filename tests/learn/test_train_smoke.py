"""EXPERIMENTAL train/eval smoke test: seed sets are disjoint and the CLI pipeline produces the JSON keys.

Small budgets only; the real training runs on the HPC via scripts/hpc/learn_pit.sbatch.
"""

from __future__ import annotations

import pytest

from parc.learn import train as T
from parc.learn.env_pit import PitParams


def test_train_and_heldout_seed_sets_are_disjoint():
    train_seeds = T.train_seed_set()
    heldout = T.heldout_seed_set()
    assert not set(train_seeds) & set(heldout)
    with pytest.raises(ValueError):
        T.check_disjoint([1, 2, 3], [3, 4])


@pytest.mark.parametrize("name", ["q_learning", "reinforce"])
def test_short_training_and_evaluation_produce_the_reported_fields(name):
    p = PitParams(laps=12)
    agent = T.make_agent(name, p, seed=0)
    returns = T.train(agent, p, n_episodes=300)
    assert len(returns) == 300
    res = T.evaluate(agent, p, T.heldout_seed_set(6))
    for key in [
        "held_out_mean_cost_s",
        "regret_vs_oracle_s",
        "win_rate_vs_half_distance",
        "pit_lap_vs_oracle",
        "per_seed",
        "label",
    ]:
        assert key in res
    assert res["oracle_replay_max_abs_mismatch_s"] < 1e-6
    assert res["held_out_mean_cost_s"]["oracle_hindsight"] <= res["held_out_mean_cost_s"]["agent"] + 1e-9
    assert T.learning_curve(returns, block=100)[-1]["episodes_end"] == 300
