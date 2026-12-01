"""Real strategies and real safety-car windows: the one `ex_post` reader (CLAUDE.md invariant 4, D49).

This is the only module that may call `actual_strategy` or `actual_sc_windows`, and only
`parc.strategy.baseline` may import it (tests/strategy/test_expost.py checks both). Every read goes
through `RaceStore.table` with an explicit `Cut`:

- the hindsight readers (`actual_strategy`, `actual_rival_strategies`, `actual_sc_windows`,
  `realised_final_positions`) read at the final cut, `Cut(race_id, total_laps)`, and are `ex_post`
  by definition: no `ex_ante` code may call them;
- `actual_action_at` is shown on the dashboard before the flag, so it reads at the view cut
  `Cut(race_id, view_lap)` only, never a later row.

Conventions.

- A stop is a laps row with `pit_in` (the clean tables' definition: a pit entry on a lap that ends
  before the leader's finish). Its in-lap is the driver's own lap number, so a lapped car's stops
  are numbered by its own laps.
- The compound fitted at a stop is the out-lap's (the driver's next lap); when the out-lap's
  compound is missing, the first compound recorded later in the same stint (before the next
  stop). Stint counters are not used, so a repaired stint (D58) does not move a stop.
- The time cut (D56, D59) hides a rival's final lap even at the final cut, because it ends after
  the leader's finish. A stop whose out-lap is hidden there has the compound `UNKNOWN_COMPOUND`.
  A car that entered the pits and never left them (no later lap in `results`) made no tyre stop,
  so in hindsight that pit entry is not a stop.
- A safety-car window is a run of consecutive leader laps whose `track_status` is 4 (SC) or 6 or 7
  (VSC, VSC ending), from the leader's own lap rows (D57's convention). The leader of a lap number
  is the first car to complete it.

Nothing here names a circuit, driver or lap count.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import pandas as pd

from parc.core import Cut
from parc.data.store import RaceStore
from parc.strategy.protocol import Action, FutureOrPastLap

UNKNOWN_COMPOUND = "UNKNOWN"  # the out-lap had not ended by the cut, so the fitted tyre is unseen
SC_CODES = {"4": "SC", "6": "VSC", "7": "VSC"}


class UnknownDriver(ValueError):
    """A driver with no lap in the race table read (not in this race, or no lap ended yet)."""


class ActionNotKnown(LookupError):
    """The driver's action at a lap is not known at the view cut: the in-lap, or the out-lap that
    shows the tyre fitted, had not ended by then (D56), or the car was no longer running."""


# ---- reads ------------------------------------------------------------------------------------


def _final_cut(store: RaceStore) -> Cut:
    return Cut(race_id=store.race_id, lap=store.total_laps)


def _laps(store: RaceStore, cut: Cut) -> pd.DataFrame:
    laps = store.table("laps", cut)
    return laps.assign(lap=laps["lap"].astype(int)).sort_values(["driver", "lap"])


def _driver_laps(laps: pd.DataFrame, driver: str, cut: Cut) -> pd.DataFrame:
    rows = laps[laps["driver"] == driver]
    if rows.empty:
        raise UnknownDriver(
            f"driver {driver!r} has no lap in {cut.race_id} at cut {cut.lap}: not in this race, "
            "or no lap of theirs had ended by the cut moment"
        )
    return rows.set_index("lap", drop=False)


def _fitted_compound(rows: pd.DataFrame, in_lap: int) -> str | None:
    """The compound fitted at the stop on `in_lap`: the out-lap's, else the first one recorded
    later in the same stint. None when no row after the in-lap is shown."""
    later = rows[rows["lap"] > in_lap]
    if later.empty or int(later["lap"].iloc[0]) != in_lap + 1:
        return None
    next_stop = later.index[later["pit_in"].astype(bool)]
    stint = later if next_stop.empty else later.loc[: int(next_stop[0])]
    known = stint["compound"].dropna().astype(str).str.strip()
    known = known[known != ""]
    return str(known.iloc[0]) if not known.empty else UNKNOWN_COMPOUND


def _strategy(rows: pd.DataFrame, laps_completed: int | None) -> Action:
    pit_laps, compounds = [], []
    for in_lap in rows.loc[rows["pit_in"].astype(bool), "lap"].astype(int):
        if laps_completed is not None and in_lap >= laps_completed:
            continue  # entered the pits and never left them: no tyre stop
        pit_laps.append(int(in_lap))
        compounds.append(_fitted_compound(rows, in_lap) or UNKNOWN_COMPOUND)
    return Action(pit_laps=pit_laps, compounds=compounds)


def _laps_completed(store: RaceStore, cut: Cut) -> dict[str, int]:
    results = store.table("results", cut)
    return {str(d): int(n) for d, n in zip(results["driver"], results["laps"], strict=True)}


# ---- hindsight (ex_post) -----------------------------------------------------------------------


def actual_strategy(store: RaceStore, driver: str) -> Action:
    """The driver's real stops over the whole race: in-laps and the compound fitted at each.

    ex_post, hindsight: reads the laps and results tables at the final cut
    `Cut(race_id, total_laps)`. Never call it from ex_ante code. A retired driver has the stops
    made before retiring; a stop whose out-lap is hidden at the final cut has the compound
    `UNKNOWN_COMPOUND`. Raises `UnknownDriver` (a ValueError naming the driver) for a driver
    with no lap in the race.
    """
    return actual_rival_strategies(store, [driver])[driver]


def actual_rival_strategies(store: RaceStore, drivers: Iterable[str]) -> dict[str, Action]:
    """`actual_strategy` for each driver, in the order given, for the ex_post half of an audit.

    ex_post, hindsight: reads the laps and results tables at the final cut
    `Cut(race_id, total_laps)`. Raises `UnknownDriver` naming the first driver with no lap.
    """
    cut = _final_cut(store)
    laps = _laps(store, cut)
    completed = _laps_completed(store, cut)
    return {
        d: _strategy(_driver_laps(laps, d, cut), completed.get(d)) for d in dict.fromkeys(drivers)
    }


def actual_sc_windows(store: RaceStore) -> list[tuple[int, int, str]]:
    """The race's real neutralisations as (first_lap, last_lap, "SC" | "VSC") leader-lap windows,
    in lap order; consecutive laps of the same kind form one window.

    ex_post, hindsight: reads the laps table at the final cut `Cut(race_id, total_laps)`. Never
    call it from ex_ante code.
    """
    laps = _laps(store, _final_cut(store)).dropna(subset=["lap_end_s"])
    if laps.empty:
        return []
    leaders = laps.sort_values(["lap", "lap_end_s"], kind="stable").groupby("lap").head(1)
    windows: list[tuple[int, int, str]] = []
    for lap, code in zip(leaders["lap"].astype(int), leaders["track_status"], strict=True):
        kind = SC_CODES.get(str(code).strip()) if pd.notna(code) else None
        if kind is None:
            continue
        if windows and windows[-1][2] == kind and windows[-1][1] == lap - 1:
            windows[-1] = (windows[-1][0], lap, kind)
        else:
            windows.append((lap, lap, kind))
    return windows


def realised_final_positions(store: RaceStore) -> dict[str, int]:
    """Each driver's finishing position (the order of `results`, retired cars included).

    ex_post, hindsight: reads `results`, which the store shows only at the final cut
    `Cut(race_id, total_laps)`.
    """
    results = store.table("results", _final_cut(store))
    return {str(d): int(p) for d, p in zip(results["driver"], results["position"], strict=True)}


@dataclass(frozen=True)
class ExPostInputs:
    """Everything the ex_post half of an audit reads from the real race, in one place."""

    rival_actions: dict[str, Action]
    target_action: Action
    sc_windows: list[tuple[int, int, str]]
    final_positions: dict[str, int]


def ex_post_inputs(
    store: RaceStore, driver: str, drivers: Iterable[str], view_lap: int
) -> ExPostInputs:
    """The real strategies of `driver` and of `drivers`, the real safety-car windows and the
    finishing positions: the single entry point for the ex_post half of an audit.

    ex_post, hindsight: reads at the final cut `Cut(race_id, total_laps)`, so it raises
    `FutureOrPastLap` unless `view_lap == store.total_laps` (hindsight only at the flag). Raises
    `UnknownDriver` for a driver with no lap in the race.
    """
    if view_lap != store.total_laps:
        raise FutureOrPastLap(
            f"hindsight is shown only at the flag: view lap {view_lap}, but the race has "
            f"{store.total_laps} laps"
        )
    return ExPostInputs(
        rival_actions=actual_rival_strategies(store, drivers),
        target_action=actual_strategy(store, driver),
        sc_windows=actual_sc_windows(store),
        final_positions=realised_final_positions(store),
    )


# ---- at the view cut --------------------------------------------------------------------------


def actual_action_at(store: RaceStore, driver: str, decision_lap: int, view_lap: int) -> Action:
    """What the driver actually did at `decision_lap`, as known at the view cut `view_lap`: the
    stop whose in-lap is `decision_lap` (`pit_laps == [decision_lap]` with the compound fitted),
    or an empty Action when the driver stayed out that lap. Never a later stop.

    Reads only the laps table at `Cut(race_id, view_lap)`, never a row that ended later, so the
    dashboard can show it before the flag. Raises `FutureOrPastLap` when `decision_lap` is below 1
    or after `view_lap`; `UnknownDriver` when the driver has no lap shown at the view cut;
    `ActionNotKnown` when the in-lap, or the out-lap that shows the tyre fitted, had not ended by
    the view cut (a rival's lap N ends after the leader's, D56), or the car was no longer running.
    """
    if decision_lap < 1 or decision_lap > view_lap:
        raise FutureOrPastLap(
            f"decision lap {decision_lap} must be at least 1 and at most the view lap {view_lap}"
        )
    cut = Cut(race_id=store.race_id, lap=view_lap)
    rows = _driver_laps(_laps(store, cut), driver, cut)
    if decision_lap not in rows.index:
        raise ActionNotKnown(
            f"{driver}'s lap {decision_lap} had not ended by cut {view_lap} (or the car was no "
            "longer running), so its action there is not known yet"
        )
    if not bool(rows.at[decision_lap, "pit_in"]):
        return Action(pit_laps=[], compounds=[])
    compound = _fitted_compound(rows, decision_lap)
    if compound is None:
        raise ActionNotKnown(
            f"{driver} pitted at the end of lap {decision_lap}, but the out-lap had not ended by "
            f"cut {view_lap}, so the tyre fitted is not known yet"
        )
    return Action(pit_laps=[decision_lap], compounds=[compound])
