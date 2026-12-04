"""EXPERIMENTAL pit-strategy environment on the simplified Lab race model.

Trained on the Lab toy race model, not the World. Labels: MODELLED = taken from the W6 toy coefficients
(parc.lab.w6_synthetic.TRUE, conventions of parc.lab.w6_oracle); ASSUMED = chosen here, not fitted to anything.

Episode: one decision per lap. Actions: 0 stay, 1 pit to S, 2 pit to M, 3 pit to H. Pitting at the end of lap i
puts the new set on for lap i+1 (age 0), and the pit loss is added to lap i. The reward is minus the lap time
(pit loss included). If the two-compound rule is broken at the finish, a terminal penalty is subtracted.

Information timing: the SC/VSC flag for lap i is visible at the decision for lap i (the lap it applies to), not
earlier. The per-episode degradation multiplier, pit loss and SC schedule are hidden from the agent. The
oracle (optimal_from) knows them (hindsight), so regret is "regret vs hindsight optimum".

`lap_time` is the one lap-time function. env.step, the oracle, and the heuristics all call it.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from parc.lab.w6_synthetic import TRUE as W6_TRUE

COMPOUNDS = ("S", "M", "H")
STAY = 0
PIT_TO = {1: 0, 2: 1, 3: 2}  # action -> compound index
N_ACTIONS = 4


def _tup(x) -> tuple:
    return tuple(float(v) for v in x)


@dataclass(frozen=True)
class PitParams:
    laps: int = 30  # ASSUMED race length (short, for training speed)
    base_lap_s: float = W6_TRUE["intercept"]  # MODELLED: W6 toy intercept, s
    offsets_s: tuple = (W6_TRUE["soft"], 0.0, W6_TRUE["hard"])  # MODELLED: W6 toy soft/hard offsets vs medium, s
    deg_s_per_lap: tuple = (0.10, W6_TRUE["tyre_age"], 0.03)  # M = W6 toy tyre_age; S and H ASSUMED
    fuel_slope: float = W6_TRUE["fuel_laps"]  # MODELLED: s per remaining lap
    deg_mult_range: tuple = (0.85, 1.15)  # ASSUMED: per-episode degradation multiplier
    pit_loss_range: tuple = (20.0, 24.0)  # ASSUMED: per-episode pit loss, s
    p_sc_per_lap: float = 0.02  # ASSUMED: chance a lap is under SC/VSC
    sc_lap_delta_s: float = 30.0  # ASSUMED: extra time on an SC lap, s
    sc_pit_factor: float = 0.4  # ASSUMED: pit loss multiplier on an SC lap
    penalty_s: float = 1000.0  # ASSUMED: terminal penalty if the two-compound rule is broken
    max_stops: int = 3  # ASSUMED: stop cap
    start_compound: int = 1  # ASSUMED: race starts on medium
    two_compound_min: int = 2  # RULE: at least two distinct dry compounds

    def __post_init__(self):
        object.__setattr__(self, "offsets_s", _tup(self.offsets_s))
        object.__setattr__(self, "deg_s_per_lap", _tup(self.deg_s_per_lap))
        object.__setattr__(self, "deg_mult_range", _tup(self.deg_mult_range))
        object.__setattr__(self, "pit_loss_range", _tup(self.pit_loss_range))


@dataclass(frozen=True)
class Realised:
    """Per-episode hidden quantities, drawn from the episode seed."""

    deg_mult: float
    pit_loss_s: float
    sc: tuple  # bool per lap, index lap-1


def draw_realised(p: PitParams, seed: int) -> Realised:
    rng_p = np.random.default_rng(np.random.SeedSequence([int(seed), 0]))
    rng_s = np.random.default_rng(np.random.SeedSequence([int(seed), 1]))
    deg_mult = float(rng_p.uniform(*p.deg_mult_range))
    pit_loss = float(rng_p.uniform(*p.pit_loss_range))
    sc = tuple(bool(x) for x in (rng_s.random(p.laps) < p.p_sc_per_lap))
    return Realised(deg_mult=deg_mult, pit_loss_s=pit_loss, sc=sc)


def lap_time(p: PitParams, real: Realised, lap: int, compound: int, age: int, pit: bool, sc: bool) -> float:
    """Lap time (s) of 1-indexed `lap`, run on `compound` at `age` completed laps, with pit loss if `pit`.

    Same form as parc.lab.w6_oracle: base + deg * age + fuel_slope * (N - lap), plus SC and pit terms.
    """
    t = (
        p.base_lap_s
        + p.offsets_s[compound]
        + real.deg_mult * p.deg_s_per_lap[compound] * age
        + p.fuel_slope * (p.laps - lap)
    )
    if sc:
        t += p.sc_lap_delta_s
    if pit:
        t += real.pit_loss_s * (p.sc_pit_factor if sc else 1.0)
    return t


def _popcount(m: int) -> int:
    return bin(m).count("1")


def legal_moves(p: PitParams, lap: int, mask: int, stops: int) -> list[int]:
    """Single source of legality for the env, the oracle and the learners.

    Forced pit: on the second-to-last lap, if the two-compound rule is not yet met and a stop is left, the only
    legal actions are pits to a compound not yet used, so a legal finish is always reachable.
    """
    if lap >= p.laps:
        return [STAY]
    can_pit = stops < p.max_stops
    if lap == p.laps - 1 and can_pit and _popcount(mask) < p.two_compound_min:
        forced = [a for a in (1, 2, 3) if not (mask >> PIT_TO[a]) & 1]
        if forced:
            return forced
    acts = [STAY]
    if can_pit:
        acts += [1, 2, 3]
    return acts


class PitStrategyEnv:
    """Episodic one-decision-per-lap pit environment. Deterministic given (seed, params)."""

    def __init__(self, seed: int = 0, params: dict | None = None):
        self.p = PitParams(**(params or {}))
        self.seed = int(seed)
        self.reset()

    def reset(self, seed: int | None = None) -> dict:
        if seed is not None:
            self.seed = int(seed)
        self.real = draw_realised(self.p, self.seed)
        self.lap = 1
        self.compound = self.p.start_compound
        self.age = 0
        self.mask = 1 << self.p.start_compound
        self.stops = 0
        self.done = False
        self.race_time = 0.0
        self.pit_laps: list[int] = []
        self.pit_compounds: list[str] = []
        return self.observe()

    def legal_actions(self) -> list[int]:
        if self.done:
            return []
        return legal_moves(self.p, self.lap, self.mask, self.stops)

    def observe(self) -> dict:
        lap_now = min(self.lap, self.p.laps)
        return {
            "lap": self.lap,
            "laps_left": self.p.laps - self.lap + 1,
            "tyre_age": self.age,
            "compound": COMPOUNDS[self.compound],
            "compound_index": self.compound,
            "compounds_used": [COMPOUNDS[i] for i in range(3) if self.mask >> i & 1],
            "mask": self.mask,
            "rule_met": _popcount(self.mask) >= self.p.two_compound_min,
            "stops": self.stops,
            "sc": bool(self.real.sc[lap_now - 1]) if not self.done else False,
            "legal_actions": self.legal_actions(),
        }

    def step(self, action: int) -> tuple[dict, float, bool, dict]:
        if self.done:
            raise RuntimeError("episode is over; call reset()")
        if action not in self.legal_actions():
            raise ValueError(f"illegal action {action} at lap {self.lap} (legal: {self.legal_actions()})")
        pit = action != STAY
        sc = self.real.sc[self.lap - 1]
        lt = lap_time(self.p, self.real, self.lap, self.compound, self.age, pit, sc)
        reward = -lt
        self.race_time += lt
        if pit:
            c = PIT_TO[action]
            self.compound = c
            self.age = 0
            self.mask |= 1 << c
            self.stops += 1
            self.pit_laps.append(self.lap)
            self.pit_compounds.append(COMPOUNDS[c])
        else:
            self.age += 1
        self.lap += 1
        info: dict = {"lap_time_s": lt, "sc": sc}
        if self.lap > self.p.laps:
            self.done = True
            rule_ok = _popcount(self.mask) >= self.p.two_compound_min
            if not rule_ok:
                reward -= self.p.penalty_s
            info.update(
                race_time_s=self.race_time,
                rule_ok=rule_ok,
                penalty_s=0.0 if rule_ok else self.p.penalty_s,
                pit_laps=list(self.pit_laps),
                pit_compounds=list(self.pit_compounds),
            )
        return self.observe(), reward, self.done, info


# Learner state: (laps left, tyre-age bucket, compound, two compounds used, SC flag). No hidden parameters, no floats.
# AGE_BUCKET = 1 (exact age): a wider bucket aliases the degradation term the policy must act on (deviation noted).
AGE_BUCKET = 1


def _n_age(p: PitParams) -> int:
    return p.laps // AGE_BUCKET + 1


def discrete_index(obs: dict, p: PitParams) -> int:
    """Index of the coarse learner state (size = n_discrete_states(p))."""
    age_b = min(obs["tyre_age"], p.laps) // AGE_BUCKET
    idx = (obs["laps_left"] - 1) * _n_age(p) + age_b
    idx = idx * 3 + obs["compound_index"]
    idx = idx * 2 + int(obs["rule_met"])
    idx = idx * 2 + int(obs["sc"])
    return int(idx)


def n_discrete_states(p: PitParams) -> int:
    return p.laps * _n_age(p) * 3 * 2 * 2


def optimal_from(p: PitParams, real: Realised, lap: int, compound: int, age: int, mask: int, stops: int):
    """Exact hindsight optimum from a state. Returns (total cost incl. penalty, plan actions tuple)."""

    @lru_cache(maxsize=None)
    def best(i: int, c: int, a: int, m: int, s: int):
        if i > p.laps:
            return (0.0 if _popcount(m) >= p.two_compound_min else p.penalty_s), ()
        sc = real.sc[i - 1]
        options = []
        for act in legal_moves(p, i, m, s):
            if act == STAY:
                cost, acts = best(i + 1, c, a + 1, m, s)
                options.append((lap_time(p, real, i, c, a, False, sc) + cost, (STAY,) + acts))
            else:
                d = PIT_TO[act]
                cost, acts = best(i + 1, d, 0, m | (1 << d), s + 1)
                options.append((lap_time(p, real, i, c, a, True, sc) + cost, (act,) + acts))
        return min(options, key=lambda t: t[0])

    cost, plan = best(lap, compound, age, mask, stops)
    best.cache_clear()
    return cost, plan


def oracle_plan(env: PitStrategyEnv) -> tuple[float, tuple]:
    """Hindsight optimum for the episode currently loaded in `env` (call after reset)."""
    return optimal_from(env.p, env.real, 1, env.p.start_compound, 0, 1 << env.p.start_compound, 0)


def run_plan(seed: int, params: dict | None, actions) -> dict:
    """Replay a fixed action list through env.step. Returns race time, cost (incl. penalty) and pit info."""
    env = PitStrategyEnv(seed, params)
    total_reward = 0.0
    info: dict = {}
    for a in actions:
        _, r, done, info = env.step(int(a))
        total_reward += r
    return {
        "race_time_s": info["race_time_s"],
        "cost_s": -total_reward,
        "rule_ok": info["rule_ok"],
        "pit_laps": info["pit_laps"],
        "pit_compounds": info["pit_compounds"],
    }


def half_distance_plan(p: PitParams) -> tuple:
    """Heuristic: stop once at the end of lap floor(N/2) to HARD (ASSUMED compound choice)."""
    lap = p.laps // 2
    return tuple([STAY] * (lap - 1) + [3] + [STAY] * (p.laps - lap))


def no_stop_plan(p: PitParams) -> tuple:
    """Heuristic: never pit. Stepping is legal, but the race ends on one compound, so the penalty applies."""
    return tuple([STAY] * p.laps)
