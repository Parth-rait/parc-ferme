"""EXPERIMENTAL learning agents for the pit environment (numpy only, MODELLED / ASSUMED, Lab toy model).

Both agents learn from scratch: no hidden per-episode parameters, no oracle. Exploration draws come from
numpy.random.default_rng(SeedSequence([agent_seed, stream])).

Learner reward (fix round 1): r_learn = (r_env + base_lap_s) / REWARD_SCALE_S, i.e. -(lap_time - reference)/10 per lap,
with the penalty kept in. Every episode has exactly `laps` steps, so subtracting the constant reference per lap does
not change the optimal policy. The env still reports raw lap times.
"""

from __future__ import annotations

import numpy as np

from parc.learn.env_pit import AGE_BUCKET, N_ACTIONS, PitParams, discrete_index, n_discrete_states

REWARD_SCALE_S = 10.0


def _legal_mask(obs: dict) -> np.ndarray:
    m = np.zeros(N_ACTIONS, dtype=bool)
    m[obs["legal_actions"]] = True
    return m


def _masked_argmax(values: np.ndarray, mask: np.ndarray) -> int:
    return int(np.argmax(np.where(mask, values, -np.inf)))


def shaped_reward(r_env: float, p: PitParams) -> float:
    return (r_env + p.base_lap_s) / REWARD_SCALE_S


class QLearningAgent:
    """Tabular Q-learning (TD(0)) over the coarse state. Epsilon decays 1.0 -> 0.05 over the first 70% of episodes."""

    name = "q_learning"

    def __init__(self, params: PitParams, seed: int, alpha: float = 0.1, gamma: float = 1.0,
                 eps_start: float = 1.0, eps_end: float = 0.05, eps_decay_frac: float = 0.7):
        self.p = params
        self.rng = np.random.default_rng(np.random.SeedSequence([int(seed), 7]))
        self.alpha, self.gamma = alpha, gamma
        self.eps_start, self.eps_end, self.eps_decay_frac = eps_start, eps_end, eps_decay_frac
        self.q = np.zeros((n_discrete_states(params), N_ACTIONS))
        self.eps = eps_start

    def set_progress(self, frac: float) -> None:
        d = min(frac / self.eps_decay_frac, 1.0) if self.eps_decay_frac > 0 else 1.0
        self.eps = self.eps_start + (self.eps_end - self.eps_start) * d

    def act(self, obs: dict, explore: bool = False) -> int:
        legal = obs["legal_actions"]
        if explore and self.rng.random() < self.eps:
            return int(legal[self.rng.integers(len(legal))])
        return _masked_argmax(self.q[discrete_index(obs, self.p)], _legal_mask(obs))

    def learn_episode(self, traj: list) -> None:
        """traj: (obs, action, reward, next_obs, done) in time order. Updates run backwards so each lap's target
        uses the freshly updated value of the lap after it (the usual TD propagation order)."""
        for obs, a, r, nxt, done in reversed(traj):
            i = discrete_index(obs, self.p)
            target = shaped_reward(r, self.p)
            if not done:
                j = discrete_index(nxt, self.p)
                target += self.gamma * float(np.max(np.where(_legal_mask(nxt), self.q[j], -np.inf)))
            self.q[i, a] += self.alpha * (target - self.q[i, a])


def _features(obs: dict, p: PitParams) -> np.ndarray:
    """Same information as the Q state, one-hot encoded, plus a bias."""
    n_age = p.laps // AGE_BUCKET + 1
    x = np.zeros(p.laps + n_age + 3 + 1 + 1 + 1)
    k = 0
    x[k + obs["laps_left"] - 1] = 1.0
    k += p.laps
    x[k + min(obs["tyre_age"], p.laps) // AGE_BUCKET] = 1.0
    k += n_age
    x[k + obs["compound_index"]] = 1.0
    k += 3
    x[k] = float(obs["rule_met"])
    k += 1
    x[k] = float(obs["sc"])
    k += 1
    x[k] = 1.0
    return x


class ReinforceAgent:
    """REINFORCE with a running baseline and normalised advantages; linear softmax policy over the Q-state features.

    Illegal actions are masked out of the softmax; the env's forced-pit rule means a legal finish is always reachable.
    The two-compound penalty stays in the rewards, so it is part of the return.
    """

    name = "reinforce"

    def __init__(self, params: PitParams, seed: int, lr: float = 0.05, baseline_ema: float = 0.05):
        self.p = params
        self.rng = np.random.default_rng(np.random.SeedSequence([int(seed), 8]))
        self.lr = lr
        self.baseline_ema = baseline_ema
        self.dim = len(_features(_dummy_obs(params), params))
        self.W = np.zeros((N_ACTIONS, self.dim))
        self.baseline = 0.0
        self.adv_scale = 1.0
        self.eps = 0.0

    def set_progress(self, frac: float) -> None:
        return None

    def _probs(self, obs: dict) -> np.ndarray:
        logits = np.where(_legal_mask(obs), self.W @ _features(obs, self.p), -np.inf)
        logits -= logits[np.isfinite(logits)].max()
        e = np.where(np.isfinite(logits), np.exp(logits), 0.0)
        return e / e.sum()

    def act(self, obs: dict, explore: bool = False) -> int:
        if explore:
            return int(self.rng.choice(N_ACTIONS, p=self._probs(obs)))
        return _masked_argmax(self.W @ _features(obs, self.p), _legal_mask(obs))

    def learn_episode(self, traj: list) -> None:
        if not traj:
            return
        rewards = np.array([shaped_reward(t[2], self.p) for t in traj])
        returns = np.cumsum(rewards[::-1])[::-1]  # reward-to-go, gamma = 1
        total = float(returns[0])
        adv = returns - self.baseline
        self.adv_scale = 0.99 * self.adv_scale + 0.01 * max(float(np.std(adv)), 1e-3)
        self.baseline = (1 - self.baseline_ema) * self.baseline + self.baseline_ema * total
        for (obs, a, _r, _n, _d), A in zip(traj, adv):
            probs = self._probs(obs)
            x = _features(obs, self.p)
            grad = -np.outer(probs, x)  # d log pi(a|s) / dW = (1{k=a} - pi_k) x
            grad[a] += x
            self.W += self.lr * (A / self.adv_scale) * grad


def _dummy_obs(p: PitParams) -> dict:
    return {"laps_left": 1, "tyre_age": 0, "compound_index": 0, "rule_met": False, "sc": False}
