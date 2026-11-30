"""The one shared feature module (PLAN_TRACK_A.md Task A1, Features).

The DVC `features` stage, the strategy backend and the MCP tools all import these functions, so a
feature has one definition and no train/serve skew. Every function is pure: it reads only its
arguments. `feature_view` reads only through `RaceStore.table(name, cut)`, so nothing after the cut
reaches it, and it never reads telemetry through `get_telemetry`; car data comes from the clean
`car_data_clean` table.

`feature_view(store, cut)`: one row per driver and lap that ended at or before the cut moment (the
session time at which the leader completed lap cut.lap; `RaceStore.cut_moment_s`), sorted by driver
then lap, with these columns:

    driver, lap, lap_end_s, lap_time_s, position, gap_ahead_s, gap_leader_s, compound, stint,
    tyre_age, fresh_tyre, pit_in, pit_out, track_status, is_accurate,
    is_clean_lap, track_temp_c, coasting_pct

The lap columns are the clean `laps` table's, except that `tyre_age` and `gap_ahead_s` are this
module's definitions (`tyre_age`, `gap_ahead_s`). `is_clean_lap` is `is_clean_lap(...)` on the race
control and weather rows visible at the cut. `track_temp_c` is the track temperature at the last
weather sample at or before the moment the leader completed that lap number (so a row does not
change when the cut moves). `coasting_pct` is `coasting_pct` over the lap's `car_data_clean` rows,
NaN when the race has no car data or the lap has no usable samples.

Assumptions (thresholds `ASSUMED`; the long-run ones live in params.yaml):
- a lap is "green" when its FastF1 track status is "1" throughout (no yellow, SC, VSC or red code);
- a dry compound is SOFT, MEDIUM or HARD;
- a missing gap ahead means no car ahead only for the car in first place;
- race-control rows that drop a lap are stoppages only: a red flag, a SafetyCar-category message or
  a virtual-safety-car message falling inside the lap; TRACK CLEAR, CHEQUERED and yellows are not
  (yellows are the track status's job);
- every input is read through `RaceStore.table`, whose cut is a time cut (the leader's lap-end
  moment); each feature of a lap reads only events at or before that lap's end, so a row is the
  same at every cut that shows it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from parc.data.distance import integrated_distance_m as _integrated
from parc.data.distance import lap_distance_m as _lap_distance_m

if TYPE_CHECKING:
    from parc.core import Cut
    from parc.data.store import RaceStore

DRY_COMPOUNDS = frozenset({"SOFT", "MEDIUM", "HARD"})
EVIDENCE_POSITION = "MEASURED"
# positions_at_cut: a car counts as stopped (retired) once it has not moved more than
# STOPPED_WITHIN_M for STOPPED_FOR_S and has not finished a lap in that time. Both ASSUMED.
STOPPED_FOR_S = 30.0
STOPPED_WITHIN_M = 10.0

FEATURE_COLUMNS = [
    "driver",
    "lap",
    "lap_end_s",
    "lap_time_s",
    "position",
    "gap_ahead_s",
    "gap_leader_s",
    "compound",
    "stint",
    "tyre_age",
    "fresh_tyre",
    "pit_in",
    "pit_out",
    "track_status",
    "is_accurate",
    "is_clean_lap",
    "track_temp_c",
    "coasting_pct",
]
_LAP_COLUMNS = [
    c for c in FEATURE_COLUMNS if c not in ("is_clean_lap", "track_temp_c", "coasting_pct")
]


class LongRunParams(BaseModel):
    """Long-run thresholds, both ASSUMED (params.yaml `long_runs`)."""

    model_config = ConfigDict(frozen=True)

    min_laps: int = Field(default=6, ge=1)
    max_ratio: float = Field(default=1.07, ge=1.0)


# --------------------------------------------------------------------------------------------
# Small helpers


def _col(df: pd.DataFrame, name: str, default=np.nan) -> pd.Series:
    if name in df.columns:
        return df[name]
    return pd.Series(default, index=df.index)


def _bool(s: pd.Series) -> pd.Series:
    return s.fillna(False).astype(bool)


def _is_green(status: pd.Series) -> pd.Series:
    """True when the track status is "1" throughout (FastF1 joins the codes seen during a lap)."""
    return status.map(lambda s: isinstance(s, str) and s != "" and set(s) == {"1"}).astype(bool)


def _lap_windows(laps: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(start, end) session times of each lap row. A lap with no lap time starts where it ends."""
    end = laps["lap_end_s"].to_numpy(dtype=float)
    start = end - _col(laps, "lap_time_s").to_numpy(dtype=float)
    return np.where(np.isnan(start), end, start), end


# --------------------------------------------------------------------------------------------
# Lap-level definitions


def tyre_age(laps: pd.DataFrame) -> pd.Series:
    """Laps on the tyre set, per row. Known values are kept; a missing value is filled from the
    same driver's stint: the age at the latest known lap before it, plus the laps since; with no
    known age before it in the stint, it counts from the stint's first lap (1 there). Only earlier
    rows are read, so a row never changes when later laps arrive."""
    order = laps.sort_values("lap", kind="stable").index
    ordered = laps.loc[order]
    lap = ordered["lap"].astype(float)
    known = _col(ordered, "tyre_age").astype(float)
    keys = [ordered["driver"], _col(ordered, "stint", 0)]
    offset = (known - lap).groupby(keys, dropna=False).ffill()
    fallback = lap - lap.groupby(keys, dropna=False).cummin() + 1.0
    filled = (lap + offset).where(offset.notna(), fallback)
    out = known.where(known.notna(), filled)
    return out.reindex(laps.index).rename("tyre_age")


def gap_ahead_s(laps: pd.DataFrame) -> pd.Series:
    """Seconds to the car that crossed the line just before, on the same lap number, from lap-end
    session times. NaN for the first car over the line. Without `lap_end_s`, the table's own
    `gap_ahead_s` column is returned."""
    if "lap_end_s" not in laps.columns:
        return laps["gap_ahead_s"].astype(float).rename("gap_ahead_s")
    tmp = laps[["lap", "lap_end_s"]].reset_index(drop=True)
    ordered = tmp.sort_values(["lap", "lap_end_s"], kind="stable")
    gap = ordered.groupby("lap")["lap_end_s"].diff().reindex(tmp.index)
    gap.index = laps.index
    return gap.astype(float).rename("gap_ahead_s")


def _rain_during(laps: pd.DataFrame, weather: pd.DataFrame) -> np.ndarray:
    """True for laps run while rainfall was recorded: any sample from the last one at or before the
    lap start to the last one at or before the lap end reads rain."""
    if weather is None or weather.empty or "rainfall" not in weather.columns:
        return np.zeros(len(laps), dtype=bool)
    if "role" in weather.columns:
        weather = weather[weather["role"] == "race"]
    if "lap_end_s" not in laps.columns or "time_s" not in weather.columns:
        raining = set(weather.loc[_bool(weather["rainfall"]), "lap"]) if "lap" in weather else set()
        return laps["lap"].isin(raining).to_numpy()
    w = weather.sort_values("time_s")
    t = w["time_s"].to_numpy(dtype=float)
    cum = np.concatenate([[0], np.cumsum(_bool(w["rainfall"]).to_numpy())])
    start, end = _lap_windows(laps)
    lo = np.maximum(np.searchsorted(t, start, side="right") - 1, 0)
    hi = np.searchsorted(t, end, side="right") - 1  # last sample at or before the lap end
    return (hi >= 0) & (cum[np.maximum(hi, 0) + 1] - cum[lo] > 0)


def _flagged_by_race_control(laps: pd.DataFrame, race_control: pd.DataFrame) -> np.ndarray:
    """True for laps in which a stoppage message falls: a red flag, a SafetyCar-category message
    or a virtual-safety-car message. Other track-wide flags (TRACK CLEAR, GREEN, CHEQUERED, a
    track-wide yellow) are not stoppages; yellows are the track status's job."""
    if race_control is None or race_control.empty:
        return np.zeros(len(laps), dtype=bool)
    category = _col(race_control, "category", "").astype(object)
    flag = _col(race_control, "flag", "").astype(object)
    message = _col(race_control, "message", "").astype(object).fillna("").astype(str)
    hit = (
        (flag == "RED")
        | (category == "SafetyCar")
        | message.str.upper().str.contains("VIRTUAL SAFETY CAR", regex=False)
    )
    rows = race_control[hit.fillna(False)]
    if rows.empty:
        return np.zeros(len(laps), dtype=bool)
    if "lap_end_s" not in laps.columns or "time_s" not in rows.columns:
        return laps["lap"].isin(set(_col(rows, "lap").dropna())).to_numpy()
    t = np.sort(rows["time_s"].to_numpy(dtype=float))
    start, end = _lap_windows(laps)  # a row at time t belongs to the lap with start < t <= end
    return np.searchsorted(t, end, side="right") - np.searchsorted(t, start, side="right") > 0


def is_clean_lap(
    laps: pd.DataFrame,
    race_control: pd.DataFrame,
    weather: pd.DataFrame,
    gap_threshold_s: float = 1.5,
) -> pd.Series:
    """Green flag, on a dry compound, no rainfall recorded during the lap, not an in-lap or
    out-lap, not lap 1, and a gap ahead above `gap_threshold_s`.

    `laps` is the race laps table (driver, lap, lap_end_s, lap_time_s, compound, pit_in, pit_out,
    track_status, gap_ahead_s, position). The first car has no gap ahead and counts as clear."""
    gap = laps["gap_ahead_s"] if "gap_ahead_s" in laps.columns else gap_ahead_s(laps)
    leader = _col(laps, "position") == 1
    clear = (gap > gap_threshold_s) | (gap.isna() & leader)
    ok = (
        _is_green(laps["track_status"])
        & laps["compound"].isin(DRY_COMPOUNDS)
        & ~_bool(laps["pit_in"])
        & ~_bool(laps["pit_out"])
        & (laps["lap"] > 1)
        & laps["lap_time_s"].notna()
        & clear.fillna(False)
    )
    ok &= ~pd.Series(
        _rain_during(laps, weather) | _flagged_by_race_control(laps, race_control), index=laps.index
    )
    return ok.astype(bool).rename("is_clean_lap")


# --------------------------------------------------------------------------------------------
# Car data


def coasting_pct(trace: pd.DataFrame) -> float:
    """Percent of samples with throttle < 95, brake off and speed > 180 km/h. Samples with a NaN
    throttle (clean data sets 104 to NaN) are left out of both counts. NaN with no usable sample."""
    throttle = trace["throttle"].astype(float)
    valid = throttle.notna()
    n = int(valid.sum())
    if n == 0:
        return float("nan")
    coasting = (throttle < 95) & (trace["brake"] == 0) & (trace["speed_kmh"] > 180) & valid
    return float(100.0 * coasting.sum() / n)


def integrated_distance_m(trace: pd.DataFrame) -> np.ndarray:
    """Distance along one lap from speed and time, before any rescaling. `trace` is one driver-lap
    sorted by `t_lap_s`. The definition is `parc.data.distance.integrated_distance_m`: the right
    rectangle rule from the lap start, a NaN-speed sample dropped from the integration (it keeps
    the distance of the last valid sample)."""
    return _integrated(trace["t_lap_s"].to_numpy(dtype=float), trace["speed_kmh"].to_numpy(float))


def lap_distance(
    trace: pd.DataFrame, official_length_m: float, sector_bounds_m: Sequence[float] | None = None
) -> np.ndarray:
    """Distance along the lap in metres at each row of `trace`, rescaled so the lap ends on
    `official_length_m`. With `sector_bounds_m` (the distances at the ends of every sector but the
    last), each sector is rescaled to land on its bound; the sector times that place the bounds are
    read from the trace columns `s1_s`, `s2_s`, ... (one per bound, the first non-NaN value). A NaN
    sector time or sector ends that are not increasing fall back to the whole-lap rescale.

    This is `parc.data.distance.lap_distance_m`, the definition `car_data_clean.distance_m` is
    written with, so the two never differ. Raises ValueError when the lap has no distance, or when
    bounds are given without the sector-time columns."""
    t = trace["t_lap_s"].to_numpy(dtype=float)
    v = trace["speed_kmh"].to_numpy(dtype=float)
    if not sector_bounds_m:
        return _lap_distance_m(t, v, official_length_m)
    names = [f"s{i + 1}_s" for i in range(len(sector_bounds_m))]
    missing = [n for n in names if n not in trace.columns]
    if missing:
        raise ValueError(f"sector bounds need the sector times {missing} in the trace")
    times = []
    for n in names:
        known = trace[n].dropna()
        times.append(float(known.iloc[0]) if len(known) else float("nan"))
    return _lap_distance_m(t, v, official_length_m, sector_bounds_m, times)


def _zone_arrays(zones) -> tuple[list[str], np.ndarray, np.ndarray]:
    if isinstance(zones, pd.DataFrame):
        records: list[Mapping] = zones.to_dict("records")
    else:
        records = list(zones)
    records = sorted(records, key=lambda r: float(r["start_m"]))
    names = [str(r["zone"] if "zone" in r else r["name"]) for r in records]
    starts = np.array([float(r["start_m"]) for r in records])
    ends = np.array([float(r["end_m"]) for r in records])
    return names, starts, ends


def zones_of(distance_m, zones) -> np.ndarray:
    """The zone name for each distance. Zones are `[start_m, end_m)`, the last one closed at the
    finish line. A distance outside the zones, or NaN, raises ValueError."""
    names, starts, ends = _zone_arrays(zones)
    d = np.asarray(distance_m, dtype=float)
    tol = 1e-6 * max(1.0, float(ends[-1]))
    if np.isnan(d).any() or (d < starts[0] - tol).any() or (d > ends[-1] + tol).any():
        raise ValueError("distance outside the zones")
    idx = np.clip(np.searchsorted(starts, d, side="right") - 1, 0, len(names) - 1)
    if (d > ends[idx] + tol).any():
        raise ValueError("distance falls in a gap between zones")
    return np.asarray(names, dtype=object)[idx]


def zone_of(distance_m: float, zones) -> str:
    """The zone a distance along the lap falls in. `zones` is the zones table (zone, start_m,
    end_m) or the circuit config's list of {name, start_m, end_m}."""
    return str(zones_of(np.float64(distance_m), zones))


# --------------------------------------------------------------------------------------------
# Positions at the cut


def positions_at_cut(positions: pd.DataFrame, laps: pd.DataFrame, cut: Cut) -> pd.DataFrame:
    """Where every running car is at the cut: its last position sample at or before the cut moment,
    the session time at which the leader completes lap `cut.lap` (the least `lap_end_s` of the lap
    rows numbered `cut.lap`). Only samples and lap rows at or before that moment are read, so
    nothing past the cut is used, whatever tables are passed in. A lapped car is shown where it is,
    on an earlier lap. Samples are `MEASURED` (column `evidence`).

    Running or retired is decided by time against the cut moment, never by what happens later. A
    car whose last lap ended at or before the cut moment is retired only once it has stopped: its
    last lap ended more than `STOPPED_FOR_S` before the cut moment, it has a sample at or before
    `cut moment - STOPPED_FOR_S`, and no sample since then lies more than `STOPPED_WITHIN_M` from
    that one (or there is no sample since then at all). Real feeds keep sending a parked car's
    position, unmoving; a car in its pit box moves again within seconds. Both thresholds are
    ASSUMED. A car that retires after the cut moment is therefore running at the cut. Retired cars
    are left out and listed in `result.attrs["retired"]` as {driver: last lap}. A car that has not
    completed a lap (it stopped on lap 1) is known from its position samples alone, which the clean
    table writes from the race start; once the rule above applies to it, it is retired with last
    lap 0, and until then it is running (a lap-1 car with no sample yet is not listed at all).
    `attrs["cut_moment_s"]` holds the cut moment and `attrs["no_position"]` the running cars with no
    sample yet. At cut 0 no rows are returned."""
    columns = [*positions.columns, "evidence"]
    empty = pd.DataFrame({c: pd.Series(dtype=positions[c].dtype) for c in positions.columns})
    empty["evidence"] = pd.Series(dtype=object)
    empty.attrs.update(retired={}, cut_moment_s=None, no_position=[])
    if cut.lap == 0 or laps.empty:
        return empty
    at_cut = laps.loc[laps["lap"] == cut.lap, "lap_end_s"].dropna()
    if at_cut.empty:
        raise ValueError(f"no car completed lap {cut.lap} in the laps given")
    t_cut = float(at_cut.min())
    done = laps[laps["lap_end_s"] <= t_cut]
    seen = positions[(positions["session_time_s"] <= t_cut) & (positions["lap"] <= cut.lap)]
    # every car known at the cut: a finished lap, or a sample (a car still on lap 1 has only that)
    last = (
        done.sort_values("lap").groupby("driver").tail(1).set_index("driver")[["lap", "lap_end_s"]]
    )
    on_lap_one = sorted(set(seen["driver"]) - set(last.index))
    last = pd.concat(
        [last, pd.DataFrame({"lap": 0, "lap_end_s": -np.inf}, index=pd.Index(on_lap_one))]
    )

    stopped = []
    for code in last.index:
        if t_cut - float(last.loc[code, "lap_end_s"]) <= STOPPED_FOR_S:
            continue
        mine = seen[seen["driver"] == code].sort_values("session_time_s", kind="stable")
        t = mine["session_time_s"].to_numpy(dtype=float)
        k = int(np.searchsorted(t, t_cut - STOPPED_FOR_S, side="right")) - 1
        if k < 0:  # no sample old enough to say the car has not moved
            continue
        xy = mine[["x_m", "y_m"]].to_numpy(dtype=float)
        if np.all(np.hypot(*(xy[k:] - xy[k]).T) <= STOPPED_WITHIN_M):
            stopped.append(code)
    running = last.index.difference(pd.Index(stopped))
    retired = {str(d): int(last.loc[d, "lap"]) for d in stopped}

    seen = seen[seen["driver"].isin(running)]
    out = (
        seen.sort_values("session_time_s", kind="stable")
        .groupby("driver", sort=True)
        .tail(1)
        .sort_values("driver")
        .reset_index(drop=True)
    )
    out["evidence"] = EVIDENCE_POSITION
    out = out[columns]
    out.attrs.update(
        retired=retired,
        cut_moment_s=t_cut,
        no_position=sorted(set(running) - set(out["driver"])),
    )
    return out


# --------------------------------------------------------------------------------------------
# Long runs


_LONG_RUN_KEYS = ["session", "role", "driver", "stint", "compound"]


def long_run_laps(weekend_laps: pd.DataFrame, params: LongRunParams) -> pd.DataFrame:
    """The representative laps of every long run: the rows of `weekend_laps` of each stint (session,
    role, driver, stint, compound) that keeps at least `params.min_laps` of them. A lap is
    representative when it is not an in-lap or out-lap, is accurate, green and not lap 1, is on a
    dry compound, and is no slower than `params.max_ratio` times the median of the stint's
    candidate laps. Rows keep their index and columns, in the order of the stints' first laps."""
    df = weekend_laps
    candidate = (
        ~_bool(df["pit_in"])
        & ~_bool(df["pit_out"])
        & _bool(df["is_accurate"])
        & _is_green(df["track_status"])
        & (df["lap"] > 1)
        & df["lap_time_s"].notna()
        & df["compound"].isin(DRY_COMPOUNDS)
    )
    kept_parts = []
    for _, g in df[candidate].groupby(_LONG_RUN_KEYS, sort=False, dropna=False):
        kept = g[g["lap_time_s"] <= params.max_ratio * float(g["lap_time_s"].median())]
        if len(kept) >= params.min_laps:
            kept_parts.append(kept)
    return pd.concat(kept_parts) if kept_parts else df.iloc[0:0]


def long_runs(weekend_laps: pd.DataFrame, params: LongRunParams) -> pd.DataFrame:
    """One row per stint with at least `params.min_laps` representative laps, from the weekend
    sessions' laps (`long_run_laps` says which laps are representative).

    Columns: session, role, driver, stint, compound, laps (the representative laps), median_lap_s
    and track_temp_c (their mean; NaN if the table has none)."""
    temp = _col(weekend_laps, "track_temp_c").astype(float)
    rows = []
    for key, kept in long_run_laps(weekend_laps, params).groupby(
        _LONG_RUN_KEYS, sort=False, dropna=False
    ):
        rows.append(
            {
                **dict(zip(_LONG_RUN_KEYS, key, strict=True)),
                "laps": int(len(kept)),
                "median_lap_s": float(kept["lap_time_s"].median()),
                "track_temp_c": float(temp.loc[kept.index].mean()),
            }
        )
    cols = [*_LONG_RUN_KEYS, "laps", "median_lap_s", "track_temp_c"]
    return pd.DataFrame(rows, columns=cols)


# --------------------------------------------------------------------------------------------
# The served feature view


def _track_temp_at_leader_lap_end(laps: pd.DataFrame, weather: pd.DataFrame) -> np.ndarray:
    if laps.empty or weather.empty or "track_temp_c" not in weather.columns:
        return np.full(len(laps), np.nan)
    w = weather.sort_values("time_s")
    t = w["time_s"].to_numpy(dtype=float)
    leader_end = laps.groupby("lap")["lap_end_s"].transform("min").to_numpy(dtype=float)
    idx = np.searchsorted(t, leader_end, side="right") - 1
    temp = w["track_temp_c"].to_numpy(dtype=float)
    return np.where(idx >= 0, temp[np.maximum(idx, 0)], np.nan)


def _coasting_by_lap(laps: pd.DataFrame, car_data: pd.DataFrame | None) -> np.ndarray:
    if car_data is None or car_data.empty or laps.empty:
        return np.full(len(laps), np.nan)
    per_lap = {key: coasting_pct(g) for key, g in car_data.groupby(["driver", "lap"])}
    return np.array(
        [per_lap.get(key, np.nan) for key in zip(laps["driver"], laps["lap"], strict=True)]
    )


def feature_view(store: RaceStore, cut: Cut) -> pd.DataFrame:
    """The served feature table at the cut (see the module docstring for the columns). Reads the
    laps, race control, weather and, when the race has it, car data, each through
    `store.table(name, cut)`, so every row has lap <= cut.lap."""
    laps = store.table("laps", cut)
    race_control = store.table("race_control", cut)
    weather = store.table("weather", cut)
    try:
        car_data = store.table("car_data_clean", cut)
    except FileNotFoundError:
        car_data = None

    laps = laps.sort_values(["driver", "lap"], kind="stable").reset_index(drop=True)
    laps["gap_ahead_s"] = gap_ahead_s(laps)
    laps["tyre_age"] = tyre_age(laps)
    out = laps[[c for c in _LAP_COLUMNS if c in laps.columns]].copy()
    out["is_clean_lap"] = is_clean_lap(laps, race_control, weather)
    out["track_temp_c"] = _track_temp_at_leader_lap_end(laps, weather)
    out["coasting_pct"] = _coasting_by_lap(laps, car_data)
    return out
