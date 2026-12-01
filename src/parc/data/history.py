"""Circuit history: pit-lane losses and neutralisation counts of earlier eligible races.

The pool is the earlier races at the same circuit, with the same layout_id as the race being modelled
and in the same rule era (D54, CLAUDE.md invariant 5). A layout change ends the pool because the
layout_id stops matching. Races are ordered by race date, and a race that does not start strictly
before `race` is never read, so no later race can reach a recommendation (invariant 3).

Nothing here names a circuit or a driver. The era ranges are rule-era facts, passed in as data.

**Green stop losses (D64).** `green_stop_losses` is the one definition of a stop's pit loss in
version one, used by `parc.strategy.fitting` on the laps visible at a cut and here on earlier
complete races: for an in-lap n whose out-lap n + 1 is in the table, loss = lap_time[n] +
lap_time[n + 1] - 2 * ref, with ref the median of the driver's reference laps (clean laps that are
not in-laps, out-laps, lap 1 or neutralised) within `window_laps` laps either side of the pair, else
of all the driver's reference laps in the table, else of the field's. A stop with a neutralised
in-lap or out-lap, an in-lap on lap 1, a lap that is both an out-lap and an in-lap, a missing lap
time or no reference lap at all is skipped. D04's cross-check, used as the estimate.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from parc.data.models import RaceConfig
from parc.data.sessions import circuit_for
from parc.features import is_clean_lap

# Season ranges of one rule era each. 2022 to 2025 is one era; 2026 starts another (D45).
ERA_RANGES: tuple[tuple[int, int], ...] = ((2022, 2025), (2026, 2026))

# Track status codes for a neutralisation: 4 SC, 5 red flag, 6 VSC, 7 VSC ending.
NEUTRALISED_STATUS = "4567"

# Laps either side of a stop's in-lap/out-lap pair whose clean laps set the reference (ASSUMED,
# D64). parc.strategy.fitting passes config/strategy.yaml's pit_loss.reference_window_laps.
REFERENCE_WINDOW_LAPS = 5

# Columns is_clean_lap needs, beyond driver, lap, pit_in and track_status.
_CLEAN_COLUMNS = {"lap_time_s", "compound", "pit_out"}


def _neutralised(status: pd.Series) -> pd.Series:
    return status.fillna("").astype(str).str.contains(f"[{NEUTRALISED_STATUS}]", regex=True)


def green_stop_losses(
    laps: pd.DataFrame, clean: pd.Series, window_laps: int = REFERENCE_WINDOW_LAPS
) -> list[float]:
    """The pit loss of each green stop in `laps` (see the module docstring), ordered by in-lap then
    driver. `laps` holds driver, lap, lap_time_s, pit_in, pit_out and track_status; `clean` is a
    boolean mask on its index (`parc.features.is_clean_lap`). Only the rows given are read, so on a
    table cut at a cut a stop counts only once its out-lap row is visible."""
    if laps.empty or "lap_time_s" not in laps.columns:
        return []
    lap = laps["lap"].astype(int)
    drv = laps["driver"].astype(str)
    t = laps["lap_time_s"].astype(float)
    pit_in = laps["pit_in"].fillna(False).astype(bool)
    pit_out = (
        laps["pit_out"].fillna(False).astype(bool)
        if "pit_out" in laps.columns
        else pd.Series(False, index=laps.index)
    )
    neutral = _neutralised(laps["track_status"])
    ref_ok = (
        clean.reindex(laps.index).fillna(False).astype(bool)
        & t.notna()
        & ~pit_in
        & ~pit_out
        & ~neutral
        & (lap > 1)
    )
    field = t[ref_ok]
    field_ref = float(field.median()) if len(field) else None
    row_of = {(d, n): i for i, d, n in zip(laps.index, drv, lap, strict=True)}

    stops = sorted((int(lap[i]), drv[i], i) for i in laps.index[pit_in.to_numpy()])
    losses: list[float] = []
    for n, d, i in stops:
        j = row_of.get((d, n + 1))
        if j is None or n == 1 or pit_out[i] or pit_in[j] or neutral[i] or neutral[j]:
            continue
        if np.isnan(t[i]) or np.isnan(t[j]):
            continue
        mine = ref_ok & (drv == d)
        near = mine & lap.between(n - window_laps, n + 1 + window_laps)
        if near.any():
            ref = float(t[near].median())
        elif mine.any():
            ref = float(t[mine].median())
        elif field_ref is not None:
            ref = field_ref
        else:
            continue
        losses.append(float(t[i] + t[j] - 2.0 * ref))
    return losses


def _race_table(folder: Path, name: str) -> pd.DataFrame | None:
    path = folder / f"{name}.parquet"
    if not path.is_file():
        return None
    df = pd.read_parquet(path)
    if "role" in df.columns:
        df = df[df["role"] == "race"]
    return df.reset_index(drop=True)


def _earlier_stop_losses(
    folder: Path, laps: pd.DataFrame, window_laps: int, gap_threshold_s: float | None
) -> list[float]:
    """Green stop losses of one complete earlier race, on all its laps. A table without the
    columns a clean lap needs gives none. `gap_threshold_s` is the clean-lap traffic gap
    (`is_clean_lap`'s own default when None)."""
    if not _CLEAN_COLUMNS <= set(laps.columns) or not (
        {"lap_end_s", "gap_ahead_s"} & set(laps.columns)
    ):
        return []
    gap = {} if gap_threshold_s is None else {"gap_threshold_s": gap_threshold_s}
    clean = is_clean_lap(
        laps, _race_table(folder, "race_control"), _race_table(folder, "weather"), **gap
    )
    return green_stop_losses(laps, clean, window_laps)


class CircuitHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    race_ids: list[str]  # earlier eligible races, ordered by race date
    pit_lane_losses: list[float]  # pit_lane_s of each earlier pit-in, in race order
    pit_stop_losses: list[float]  # green_stop_losses of each earlier race, in race order (D64)
    neutralisation_counts: dict[str, int]  # race_id -> laps under a neutralisation

    @property
    def median_pit_loss_s(self) -> float | None:
        if not self.pit_lane_losses:
            return None
        return float(pd.Series(self.pit_lane_losses).median())


def _season(race_id: str) -> int:
    """The season is the year prefix of the race id (<year>_<circuit_key>, as RaceConfig states)."""
    return int(race_id.split("_", 1)[0])


def _era(season: int, eras: tuple[tuple[int, int], ...]) -> int | None:
    return next((i for i, (lo, hi) in enumerate(eras) if lo <= season <= hi), None)


def _race_layout(clean_root: Path, race: RaceConfig, circuits: Mapping[str, dict] | None) -> str:
    own = clean_root / race.race_id / "meta.json"
    if own.is_file():
        return json.loads(own.read_text(encoding="utf-8"))["layout_id"]
    if circuits is not None:
        return circuit_for(race, circuits).layout_id
    raise ValueError(
        f"layout of {race.race_id} is unknown: no meta.json in {clean_root} and no circuits given"
    )


def _read_meta(folder: Path) -> dict | None:
    meta_path, elig_path = folder / "meta.json", folder / "eligibility.json"
    if not (meta_path.is_file() and elig_path.is_file()):
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    eligible = json.loads(elig_path.read_text(encoding="utf-8")).get("race") == "ok"
    return {**meta, "eligible": eligible}


def circuit_history(
    clean_root: Path,
    race: RaceConfig,
    *,
    circuits: Mapping[str, dict] | None = None,
    eras: tuple[tuple[int, int], ...] = ERA_RANGES,
    window_laps: int = REFERENCE_WINDOW_LAPS,
    gap_threshold_s: float | None = None,
) -> CircuitHistory:
    """History of `race`'s circuit from earlier eligible races in `clean_root`.

    The race's layout comes from its own meta.json when present, else from `circuits`
    (config/circuits.yaml's mapping) through circuit_for. `pit_stop_losses` uses
    `green_stop_losses` with `window_laps` on each earlier race's whole race laps, with clean laps
    judged at `gap_threshold_s` (`parc.strategy.fitting` passes its own `fit.gap_threshold_s`, so
    the race and its history share one threshold; None is `is_clean_lap`'s default).
    """
    if race.race_date is None:
        raise ValueError(f"{race.race_id} has no race date; history needs one to order races")
    clean_root = Path(clean_root)
    layout_id = _race_layout(clean_root, race, circuits)
    race_era = _era(race.year, eras)

    pool: list[tuple[date, str, Path]] = []
    for folder in sorted(p for p in clean_root.iterdir() if p.is_dir()):
        meta = _read_meta(folder)
        if meta is None or not meta["eligible"]:
            continue
        if meta["race_id"] == race.race_id:
            continue
        if meta["circuit_key"] != race.circuit_key or meta["layout_id"] != layout_id:
            continue
        if _era(_season(meta["race_id"]), eras) != race_era:
            continue
        when = date.fromisoformat(meta["race_date"])
        if when >= race.race_date:
            continue
        pool.append((when, meta["race_id"], folder))

    pool.sort(key=lambda item: (item[0], item[1]))
    losses: list[float] = []
    stop_losses: list[float] = []
    neutralisations: dict[str, int] = {}
    for _, race_id, folder in pool:
        laps = _race_table(folder, "laps")
        pit_in = laps["pit_in"].fillna(False).astype(bool)
        losses.extend(
            laps.loc[pit_in & laps["pit_lane_s"].notna(), "pit_lane_s"].astype(float).tolist()
        )
        stop_losses.extend(_earlier_stop_losses(folder, laps, window_laps, gap_threshold_s))
        status = laps["track_status"].fillna("").astype(str)
        neutral = status.str.contains(f"[{NEUTRALISED_STATUS}]", regex=True)
        neutralisations[race_id] = int(laps.loc[neutral, "lap"].nunique())

    return CircuitHistory(
        race_ids=[race_id for _, race_id, _ in pool],
        pit_lane_losses=losses,
        pit_stop_losses=stop_losses,
        neutralisation_counts=neutralisations,
    )
