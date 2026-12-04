"""Legal strategy enumeration (PLAN_TRACK_A.md A2, D06, D52, D54).

`enumerate_alternatives` lists every legal way for one driver to run the rest of a race from a cut:
zero to `max_further_stops` more stops, every stop lap, every dry compound at every stop. It is a
pure function of its arguments. The rules (`RuleConfig`) and the compound names come from the
caller (config values), so no rule, circuit, driver or compound name lives here.

Legality, for the whole race:

* a stop lap is strictly after `cut_lap` and strictly before `total_laps`, and stop laps strictly
  increase; a stop at the end of lap p means the in-lap is lap p;
* each stop fits one dry compound (the same compound again is allowed; the rule below decides);
* the distinct dry compounds of the whole race (used so far plus fitted) are at least
  `min_distinct_dry_compounds`;
* total stops (`stops_made` plus further) are at least `mandatory_stops` and at most `max_stops`
  where those are set;
* every NEW stint (after a further stop) is at least `min_stint_laps` where set;
* every stint, the current one from `stint_start_lap` included, is at most `max_stint_laps` where
  set (completed stints are history and never make an alternative illegal). A current stint
  already over the cap therefore leaves no legal alternative: the result is empty and the caller
  reports "unavailable" with that reason;
* `min_sets_used`: sets used in the race, `stops_made + further + 1` (each stint is a set), are at
  least that where set. This is how D06's set-count rule is read; the per-weekend inventory is not
  modelled (D06).

Order is deterministic: by further stops, then stop laps lexicographically, then compound names
lexicographically. A stable argmin over the rows is therefore D52's tie-break "earliest stop lap,
then compound name". Rows are padded with `NO_STOP` (sim.py's convention) with used slots first.
An empty result has zero rows and is not an error; the caller reports "no legal alternative".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from parc.strategy.config import RuleConfig
from parc.strategy.protocol import Action
from parc.strategy.sim import NO_STOP


@dataclass(frozen=True)
class DriverState:
    """What the driver has done by the cut. `compounds_used` are the distinct dry compounds used so
    far, the current one included; `stint_start_lap` is the first lap of the current stint (1 if
    there is no earlier stop); `stint_lengths_done` are the laps of each completed stint."""

    compounds_used: tuple[str, ...]
    current_compound: str
    stint_start_lap: int
    stops_made: int
    stint_lengths_done: tuple[int, ...]


@dataclass(frozen=True, eq=False)
class Alternatives:
    """All legal alternatives, one row each, in the deterministic order of the module docstring.

    `pit_laps` (A, S) int, `NO_STOP`-padded, used slots first, strictly increasing; `compounds`
    (A, S) int indices into `compounds_names` (padding 0); `stops` (A,) further stops;
    `max_stint_laps` (A,) the longest stint from the cut on: the current stint (from
    `stint_start_lap` to its end under the alternative) and the new stints, never a completed
    earlier stint, so a legal alternative never reports a value above the rule's cap; `compounds_names` is the `dry_compounds` argument in the order given."""

    pit_laps: np.ndarray
    compounds: np.ndarray
    stops: np.ndarray
    max_stint_laps: np.ndarray
    compounds_names: tuple[str, ...]

    def __len__(self) -> int:
        return int(self.stops.shape[0])

    def action(self, i: int) -> Action:
        """The further stops of alternative `i` as a protocol `Action`."""
        n = int(self.stops[i])
        return Action(
            pit_laps=[int(p) for p in self.pit_laps[i, :n]],
            compounds=[self.compounds_names[int(c)] for c in self.compounds[i, :n]],
        )


def _pit_combinations(
    k: int,
    first_lo: int,
    first_hi: int,
    cap: int,
    min_gap: int,
    max_gap: int | None,
    final_min: int | None,
    final_max: int | None,
    total_laps: int,
) -> np.ndarray:
    """(n, k) strictly increasing stop laps, in lexicographic order, that respect the stint limits.
    `first_lo..first_hi` bounds the first stop, `cap` is the latest any stop may be, `min_gap` and
    `max_gap` bound the laps between stops (a new stint's length), `final_min` and `final_max` bound
    the last stint."""
    if k == 0:
        return np.empty((1, 0), dtype=np.int64)
    first_hi = min(first_hi, cap)
    c = np.arange(first_lo, first_hi + 1, dtype=np.int64).reshape(-1, 1)
    for _ in range(k - 1):
        last = c[:, -1]
        lo = last + min_gap
        hi = np.full_like(last, cap) if max_gap is None else np.minimum(last + max_gap, cap)
        counts = np.maximum(hi - lo + 1, 0)
        rows = np.repeat(np.arange(len(c)), counts)
        starts = np.cumsum(counts) - counts
        offset = np.arange(int(counts.sum())) - np.repeat(starts, counts)
        c = np.column_stack([c[rows], lo[rows] + offset])
    final = total_laps - c[:, -1]
    keep = np.ones(len(c), dtype=bool)
    if final_min is not None:
        keep &= final >= final_min
    if final_max is not None:
        keep &= final <= final_max
    return c[keep]


def _stint_max(pits: np.ndarray, stint_start_lap: int, total_laps: int) -> np.ndarray:
    """Longest stint from the cut on (the current stint and the new ones; completed stints are
    history) for each (n, k) block of stop laps."""
    if pits.shape[1] == 0:
        return np.full(len(pits), total_laps - stint_start_lap + 1, dtype=np.int64)
    first = pits[:, 0] - stint_start_lap + 1
    final = total_laps - pits[:, -1]
    longest = np.maximum(first, final)
    if pits.shape[1] > 1:
        longest = np.maximum(longest, np.diff(pits, axis=1).max(axis=1))
    return longest


def enumerate_alternatives(
    state: DriverState,
    cut_lap: int,
    total_laps: int,
    dry_compounds: Sequence[str],
    rules: RuleConfig,
    max_further_stops: int,
    stops: int | None = None,
) -> Alternatives:
    """Every legal alternative for the driver at the cut (see the module docstring).

    `stops` restricts to exactly that many further stops (D52 `alt_stops`); None means every count
    from 0 to `max_further_stops`. Raises `ValueError` for arguments that cannot describe a race
    (`cut_lap` outside [0, total_laps), a stint start outside [1, cut_lap + 1], duplicate or no
    compound names, a negative stop count); an empty legal set is returned, not raised."""
    names = tuple(dry_compounds)
    if not names or len(set(names)) != len(names):
        raise ValueError("dry_compounds are a non-empty list of distinct names")
    if not 0 <= cut_lap < total_laps:
        raise ValueError("cut_lap is in [0, total_laps)")
    if not 1 <= state.stint_start_lap <= cut_lap + 1:
        raise ValueError("stint_start_lap is in [1, cut_lap + 1]")
    if max_further_stops < 0 or (stops is not None and stops < 0):
        raise ValueError("a stop count is not negative")

    n_comp = len(names)
    rank_order = np.array(sorted(range(n_comp), key=lambda i: names[i]), dtype=np.int64)
    used_before = set(state.compounds_used)
    already = np.array([nm in used_before for nm in names])
    base_distinct = len(used_before)

    ks = [stops] if stops is not None else list(range(max_further_stops + 1))
    width = max(ks, default=0)

    cap = total_laps - 1
    if rules.min_stint_laps is not None:
        cap = min(cap, total_laps - rules.min_stint_laps)
    min_gap = max(1, rules.min_stint_laps or 1)
    max_len = rules.max_stint_laps
    first_hi = cap if max_len is None else min(cap, state.stint_start_lap + max_len - 1)

    pit_blocks: list[np.ndarray] = []
    comp_blocks: list[np.ndarray] = []
    stop_blocks: list[np.ndarray] = []
    max_blocks: list[np.ndarray] = []

    for k in ks:
        total_stops = state.stops_made + k
        if rules.mandatory_stops is not None and total_stops < rules.mandatory_stops:
            continue
        if rules.max_stops is not None and total_stops > rules.max_stops:
            continue
        if rules.min_sets_used is not None and total_stops + 1 < rules.min_sets_used:
            continue
        pits = _pit_combinations(
            k,
            cut_lap + 1,
            first_hi,
            cap,
            min_gap,
            max_len,
            rules.min_stint_laps,
            max_len,
            total_laps,
        )
        if k == 0 and max_len is not None and total_laps - state.stint_start_lap + 1 > max_len:
            pits = pits[:0]
        if len(pits) == 0:
            continue

        # Every assignment of a dry compound to each stop, compound names in lexicographic order.
        if k == 0:
            assign = np.empty((1, 0), dtype=np.int64)
        else:
            grids = np.meshgrid(*([np.arange(n_comp)] * k), indexing="ij")
            assign = rank_order[np.stack([g.ravel() for g in grids], axis=1)]
        n_pit, n_assign = len(pits), len(assign)
        pit_rows = np.repeat(pits, n_assign, axis=0)
        comp_rows = np.tile(assign, (n_pit, 1))

        if k:
            fitted = (comp_rows[:, :, None] == np.arange(n_comp)).any(axis=1)
            distinct = base_distinct + (fitted & ~already).sum(axis=1)
        else:
            distinct = np.full(len(pit_rows), base_distinct)
        legal = distinct >= rules.min_distinct_dry_compounds
        pit_rows, comp_rows = pit_rows[legal], comp_rows[legal]
        if len(pit_rows) == 0:
            continue

        longest = np.repeat(_stint_max(pits, state.stint_start_lap, total_laps), n_assign)[legal]
        pad = width - k
        pit_blocks.append(np.pad(pit_rows, ((0, 0), (0, pad)), constant_values=NO_STOP))
        comp_blocks.append(np.pad(comp_rows, ((0, 0), (0, pad)), constant_values=0))
        stop_blocks.append(np.full(len(pit_rows), k, dtype=np.int64))
        max_blocks.append(longest)

    if not pit_blocks:
        return Alternatives(
            pit_laps=np.zeros((0, width), dtype=np.int64),
            compounds=np.zeros((0, width), dtype=np.int64),
            stops=np.zeros(0, dtype=np.int64),
            max_stint_laps=np.zeros(0, dtype=np.int64),
            compounds_names=names,
        )
    return Alternatives(
        pit_laps=np.concatenate(pit_blocks).astype(np.int64),
        compounds=np.concatenate(comp_blocks).astype(np.int64),
        stops=np.concatenate(stop_blocks),
        max_stint_laps=np.concatenate(max_blocks).astype(np.int64),
        compounds_names=names,
    )
