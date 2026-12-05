"""EXPERIMENTAL / MODELLED. The pit-env calibrated from real 2022 to 2024 races (calibrate_real.py).

Subclasses PitStrategyEnv without changing it: a RaceEnv either draws its hidden quantities from the episode seed
(training, over the fitted uncertainty ranges) or uses fixed ones (grading one real race: its own SC laps, the
measured pit loss, no degradation multiplier). Every parameter's origin is kept in a labels dict.
"""

from __future__ import annotations

import math

from parc.learn.agents import QLearningAgent
from parc.learn.env_pit import (
    COMPOUNDS,
    PIT_TO,
    STAY,
    PitParams,
    PitStrategyEnv,
    Realised,
    optimal_from,
)

START_COMPOUND_INDEX = {"SOFT": 0, "MEDIUM": 1, "HARD": 2}
LONG_COMPOUNDS = ("SOFT", "MEDIUM", "HARD")  # calibrate_real's names; env_pit's COMPOUNDS are one letter
ASSUMED = "ASSUMED"
MEASURED = "MEASURED"


def _ok(x) -> bool:
    return x is not None and math.isfinite(float(x))


def params_from_calibration(circ: dict) -> tuple[dict, dict]:
    """(PitParams kwargs, labels) for one circuit's calibration block (or the pooled block).

    Degradation multiplier range comes from the medium-tyre degradation interval (relative to its point value).
    Pit loss range is the bootstrap interval of the median stop loss. Anything not measured is ASSUMED.
    """
    lab: dict[str, dict] = {}
    deg = {c: circ["deg_s_per_lap"][c] for c in LONG_COMPOUNDS}
    off = circ["offsets_s"]
    laps = int(round(circ["laps"]["value"]))
    pit = circ["pit_loss_s"]
    kw: dict = {
        "laps": laps,
        "base_lap_s": circ["base_lap_s"]["value"],
        "offsets_s": (off["SOFT"]["value"], 0.0, off["HARD"]["value"]),
        "deg_s_per_lap": tuple(deg[c]["value"] for c in LONG_COMPOUNDS),
        "fuel_slope": circ["fuel_s_per_lap"]["value"],
        "p_sc_per_lap": circ["sc_rate_per_lap"]["value"],
        "sc_lap_delta_s": circ["sc_lap_delta_s"]["value"],
    }
    m = deg["MEDIUM"]
    if _ok(m["lo"]) and _ok(m["hi"]) and m["value"]:
        kw["deg_mult_range"] = (
            max(0.5, min(1.0, m["lo"] / m["value"])),
            min(1.5, max(1.0, m["hi"] / m["value"])),
        )
    else:
        kw["deg_mult_range"] = (1.0, 1.0)
        lab["deg_mult_range"] = {"label": ASSUMED, "note": "no interval for medium degradation"}
    if _ok(pit["lo"]) and _ok(pit["hi"]):
        kw["pit_loss_range"] = (pit["lo"], pit["hi"])
    else:
        kw["pit_loss_range"] = (pit["value"], pit["value"])
        lab["pit_loss_range"] = {"label": ASSUMED, "note": "no interval; point value used"}
    for name, block in (("base_lap_s", circ["base_lap_s"]), ("offsets_s", off), ("deg_s_per_lap", deg),
                        ("fuel_slope", circ["fuel_s_per_lap"]), ("sc_lap_delta_s", circ["sc_lap_delta_s"]),
                        ("p_sc_per_lap", circ["sc_rate_per_lap"]), ("pit_loss_range", pit),
                        ("laps", circ["laps"])):
        blk = block if isinstance(block, dict) and "label" in block else None
        lab.setdefault(name, {"label": (blk or {}).get("label", "MEASURED"),
                              "source_races": (blk or {}).get("source_races", circ.get("fit_races", []))})
    lab["sc_pit_factor"] = {"label": ASSUMED, "note": "not measured from these data"}
    lab["penalty_s"] = {"label": ASSUMED}
    lab["max_stops"] = {"label": ASSUMED}
    lab["two_compound_min"] = {"label": "RULE"}
    lab["start_compound"] = {"label": MEASURED, "note": "set per race from the winner's first compound (eval only)"}
    return kw, lab


class RaceEnv(PitStrategyEnv):
    """PitStrategyEnv whose hidden quantities are drawn per seed, or fixed when `fixed_real` is given."""

    def __init__(self, seed: int = 0, params: dict | None = None, fixed_real: Realised | None = None):
        self._fixed = fixed_real
        super().__init__(seed, params)

    def reset(self, seed: int | None = None) -> dict:
        obs = super().reset(seed)
        if self._fixed is not None:
            self.real = self._fixed
            return self.observe()
        return obs


def fixed_realised(params: dict, sc_by_lap: list[bool], pit_loss_s: float) -> Realised:
    """The hidden quantities of one real race: its SC/VSC laps, the measured pit loss, no degradation multiplier."""
    p = PitParams(**params)
    sc = [bool(x) for x in sc_by_lap[: p.laps]]
    sc += [False] * (p.laps - len(sc))
    return Realised(deg_mult=1.0, pit_loss_s=float(pit_loss_s), sc=tuple(sc))


def train_agent(params: dict, n_episodes: int, seed: int) -> QLearningAgent:
    """Tabular Q-learning on the calibrated env. Hidden quantities drawn per episode over the fitted ranges.
    Same update rule as parc.learn.train.train, with the calibrated env."""
    p = PitParams(**params)
    agent = QLearningAgent(p, seed)
    for e in range(n_episodes):
        agent.set_progress(e / max(n_episodes, 1))
        env = RaceEnv(seed=1_000_000 * (seed + 1) + e, params=params)
        obs = env.reset()
        traj, done = [], False
        while not done:
            a = agent.act(obs, explore=True)
            nxt, r, done, _ = env.step(a)
            traj.append((obs, a, r, nxt, done))
            obs = nxt
        agent.learn_episode(traj)
    return agent


def greedy_cost(agent: QLearningAgent, params: dict, real: Realised) -> tuple[float, tuple, bool]:
    """Greedy rollout of the learned policy on fixed hidden quantities. Returns (cost incl. penalty, plan, rule_ok)."""
    env = RaceEnv(0, params, fixed_real=real)
    obs = env.reset()
    total, plan, done = 0.0, [], False
    while not done:
        a = agent.act(obs, explore=False)
        plan.append(a)
        obs, r, done, info = env.step(a)
        total += r
    return -total, tuple(plan), bool(info["rule_ok"])


def replay_cost(params: dict, real: Realised, actions) -> tuple[float | None, str | None]:
    """Cost (incl. penalty) of a fixed plan on fixed hidden quantities, or (None, reason) if illegal under the model."""
    env = RaceEnv(0, params, fixed_real=real)
    env.reset()
    total = 0.0
    try:
        for a in actions:
            _, r, done, _ = env.step(int(a))
            total += r
    except ValueError as e:
        return None, str(e)
    return -total, None


def oracle_cost(params: dict, real: Realised) -> tuple[float, tuple]:
    p = PitParams(**params)
    return optimal_from(p, real, 1, p.start_compound, 0, 1 << p.start_compound, 0)


def actual_plan(laps: int, pit_laps: list[tuple[int, str]], start: str) -> tuple:
    """Plan tuple for a real strategy: pit_laps = [(lap of pit-in, compound fitted for the next stint)]."""
    acts = [STAY] * laps
    for lap, comp in pit_laps:
        if 1 <= lap < laps:
            acts[lap - 1] = [a for a, c in PIT_TO.items() if COMPOUNDS[c] == comp[:1]][0]
    return tuple(acts)

