"""The reference enumerator that checks the auditor's exhaustive enumeration (D52).

It answers one question: of every legal way for one driver to run the rest of a race from a cut,
which has the highest expected championship points on the baseline's own common random numbers,
under the D52 tie-break? It is written without the auditor: it does not import
`parc.strategy.baseline`, `parc.strategy.alternatives` or `parc.strategy.expost` (a test reads this
file with `ast` to prove it). Its enumeration is its own nested loops over `itertools`, and its
legality predicate is written straight from the `RuleConfig` fields, so a bug in the baseline's
vectorised enumerator cannot hide in a shared helper.

What it shares with the baseline, on purpose: the simulation kernel (`parc.strategy.sim`), the
cut-safe fit and the simulator input builder (`parc.strategy.fitting`), the config and the points
table. This reference checks enumeration completeness and the tie-break, not the simulator.

**Inputs**, built as the baseline builds them: the store of `clean_root / race_id`, the default
`StrategyConfig` and the season default `RuleConfig`; the fit at `cut_lap` with `clean_root` as the
history root; the target's `DriverState`; rivals on their `isolated_best_strategy`; common random
numbers `sim.draw_common(seed, cfg.what_if.n_runs, spec)` (the run count the audit uses).

**Legality** of an alternative (`k` further stops at laps `p1 < ... < pk`, compounds `c1 .. ck`),
for the whole race, with `S` the stops made so far and `T` the total laps:

- every stop lap is in `cut_lap + 1 .. T - 1`, strictly increasing; every compound is dry;
- distinct dry compounds of the race (used so far and fitted) >= `min_distinct_dry_compounds`;
- total stops `S + k` >= `mandatory_stops` and <= `max_stops` where those are set;
- sets used `S + k + 1` >= `min_sets_used` where set;
- every new stint (after a further stop) has at least `min_stint_laps` laps where set;
- every stint of the rest of the race, the current one from `stint_start_lap` included, has at
  most `max_stint_laps` laps where set (completed stints are history).

**The D52 tie-break.** Highest expected points (the same as the lowest expected points loss
against the best), then the order the baseline enumerates in: fewest further stops, then the stop
laps lexicographically (earliest first), then the compound names lexicographically. Expected
points are means of table values over the runs, so exact ties are real; two alternatives tie when
they differ by no more than `TIE_EPSILON_PTS`.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from parc.data.store import RaceStore
from parc.strategy import fitting, points, sim
from parc.strategy.config import (
    RuleConfig,
    StrategyConfig,
    default_rule_config,
    load_strategy_config,
)
from parc.strategy.protocol import Action

TIE_EPSILON_PTS = 1e-9
"""Two expected-points values within this many points are tied. Expected points are means of at
most a few thousand table values (multiples of 0.5 or 1, summed in float64), so identical samples
agree to about 1e-13; real strategic differences are at least one run changing by one point, which
is 1 / n_runs (2e-3 for 500 runs). 1e-9 sits between them with a wide margin on both sides."""

SCORE_BLOCK = 256
"""Alternatives sent to the kernel per call. The kernel's rows do not depend on the block."""


@dataclass(frozen=True)
class Scored:
    """One legal alternative and its expected points."""

    pit_laps: tuple[int, ...]
    compounds: tuple[str, ...]
    expected_points: float

    @property
    def tie_key(self) -> tuple:
        return (len(self.pit_laps), self.pit_laps, self.compounds)


# ---- the enumeration: nested loops and a predicate, written from the rule fields -----------------


def is_legal(
    pit_laps: tuple[int, ...],
    compounds: tuple[str, ...],
    state,
    total_laps: int,
    rules: RuleConfig,
) -> bool:
    """The legality predicate of the module docstring, for one candidate whose stop laps are
    already known to be in range and strictly increasing."""
    k = len(pit_laps)
    total_stops = state.stops_made + k
    if rules.mandatory_stops is not None and total_stops < rules.mandatory_stops:
        return False
    if rules.max_stops is not None and total_stops > rules.max_stops:
        return False
    if rules.min_sets_used is not None and total_stops + 1 < rules.min_sets_used:
        return False
    if len(set(state.compounds_used) | set(compounds)) < rules.min_distinct_dry_compounds:
        return False

    starts = [state.stint_start_lap, *[p + 1 for p in pit_laps]]
    ends = [*pit_laps, total_laps]
    lengths = [end - start + 1 for start, end in zip(starts, ends, strict=True)]
    if rules.max_stint_laps is not None and max(lengths) > rules.max_stint_laps:
        return False
    if rules.min_stint_laps is not None and any(n < rules.min_stint_laps for n in lengths[1:]):
        return False
    return True


def legal_alternatives(
    state,
    cut_lap: int,
    total_laps: int,
    compound_names: tuple[str, ...],
    rules: RuleConfig,
    max_further_stops: int,
) -> list[tuple[tuple[int, ...], tuple[str, ...]]]:
    """Every legal `(stop laps, compounds)`, by further stops, then stop laps, then compound names
    (all lexicographic). `state` needs `compounds_used`, `stint_start_lap` and `stops_made`."""
    out = []
    names = sorted(compound_names)
    for k in range(max_further_stops + 1):
        for laps in itertools.combinations(range(cut_lap + 1, total_laps), k):
            for comps in itertools.product(names, repeat=k):
                if is_legal(laps, comps, state, total_laps, rules):
                    out.append((laps, comps))
    return out


# ---- scoring -----------------------------------------------------------------------------------


def score_all(
    spec: sim.SimSpec,
    common: sim.CommonDraws,
    state,
    rules: RuleConfig,
    cfg: StrategyConfig,
    season: int,
) -> list[Scored]:
    """Expected points of every legal alternative, in enumeration order. Each is scored by the
    kernel on the same `common` draws; `Scored` rows are independent of the block size."""
    names = spec.compounds
    index = {n: i for i, n in enumerate(names)}
    alts = legal_alternatives(
        state, spec.cut_lap, spec.total_laps, names, rules, cfg.enumeration.max_further_stops
    )
    width = max((len(laps) for laps, _ in alts), default=0)
    scored: list[Scored] = []
    for s in range(0, len(alts), SCORE_BLOCK):
        block = alts[s : s + SCORE_BLOCK]
        laps_arr = np.full((len(block), width), sim.NO_STOP, dtype=np.int64)
        comp_arr = np.zeros((len(block), width), dtype=np.int64)
        for row, (laps, comps) in enumerate(block):
            laps_arr[row, : len(laps)] = laps
            comp_arr[row, : len(comps)] = [index[c] for c in comps]
        _, positions = sim.simulate_alternatives(common, spec, laps_arr, comp_arr)
        ep = points.points_of(positions, season, cfg).mean(axis=1)
        scored.extend(
            Scored(tuple(int(p) for p in laps), tuple(comps), float(e))
            for (laps, comps), e in zip(block, ep, strict=True)
        )
    return scored


def best_of(scored: list[Scored]) -> Scored | None:
    """The D52 pick: the highest expected points; among those within `TIE_EPSILON_PTS` of it, the
    smallest `tie_key`. None when nothing is legal."""
    if not scored:
        return None
    top = max(s.expected_points for s in scored)
    tied = [s for s in scored if s.expected_points >= top - TIE_EPSILON_PTS]
    return min(tied, key=lambda s: s.tie_key)


def as_action(best: Scored) -> Action:
    return Action(pit_laps=list(best.pit_laps), compounds=list(best.compounds))


# ---- the entry points --------------------------------------------------------------------------


def brute_force_scores(
    clean_root: Path, race_id: str, driver: str, cut_lap: int, seed: int
) -> list[Scored]:
    """Every legal alternative of `driver` at `cut_lap`, scored as the module docstring says."""
    store = RaceStore(Path(clean_root) / race_id)
    cfg = load_strategy_config()
    season = int(race_id.split("_", 1)[0])
    rules = default_rule_config(season, cfg)
    fit = fitting.fit_at_cut(store, cfg, cut_lap, history_root=Path(clean_root))
    state = fitting.driver_state(store, cfg, driver, cut_lap)
    rivals = fitting.rival_drivers(store, cfg, fit, driver, cut_lap)
    rival_strategies = {
        r: fitting.isolated_best_strategy(store, cfg, fit, r, cut_lap, rules) for r in rivals
    }
    spec = fitting.build_sim_spec(store, cfg, fit, driver, cut_lap, rival_strategies)
    common = sim.draw_common(seed, cfg.what_if.n_runs, spec)
    return score_all(spec, common, state, rules, cfg, season)


def brute_force_best(
    clean_root: Path, race_id: str, driver: str, cut_lap: int, seed: int
) -> Action:
    """The best legal alternative for `driver` at `cut_lap` by exhaustive enumeration, as an
    `Action` of the further stops only (empty lists: stay out). Raises `ValueError` when no
    alternative is legal."""
    best = best_of(brute_force_scores(clean_root, race_id, driver, cut_lap, seed))
    if best is None:
        raise ValueError(f"no legal alternative for {driver} in {race_id} at cut {cut_lap}")
    return as_action(best)
