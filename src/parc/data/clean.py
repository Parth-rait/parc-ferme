"""Clean tables: one eligible race, FastF1-shaped frames in, `data/clean/<race_id>/` out.

`build_clean(raw, race, circuit, out)` writes the tables of PLAN_TRACK_A.md Task A1 "Clean" for an
eligible race and nothing for any other (RaceNotEligible, CircuitLengthMissing). It builds in a
`<race_id>.partial` folder and renames it into place, so a failure leaves no half-written race.
`clean_car_data(frame)` is the pure telemetry rule set (throttle 104, frozen spans) on one raw stream.

Conventions (recorded in docs/DECISIONS.md by the lead):

- Cars are keyed by driver code. Times are seconds of session time; a lap runs from the previous
  lap's end (lap 1: the race start) to its own end, and a sample at the end instant belongs to the
  lap that ends.
- `track_status` of a lap is one code, chosen from the codes FastF1 lists for the lap by the order
  5 (red), 4 (safety car), 6 (virtual safety car), 7 (virtual safety car ending), 3, 2 (yellow), 1.
  A lap is neutralised when its code is 4, 5, 6 or 7.
- Position is the order in which cars complete the same lap number; gaps are differences of the
  lap-end session times, so they are always consistent with it.
- Nothing is interpolated. Samples lost to a gap over 1 s or to a frozen span are absent from the
  clean tables; the integrated distance bridges them with the next sample's speed, and the lap is
  rescaled to the official length, so a bad lap is visible in `quality_counts.parquet`. Distance is
  `parc.data.distance.lap_distance_m`, the one definition `parc.features.lap_distance` also uses,
  placed with the sector times of the laps table.
- Every value of a race row is a function of what had happened by the end of its own lap (or, for
  a timed row, by its own time), because the store's knowledge cut is a time cut: a frozen run is
  looked for within one lap, the sample interval that counts lost samples is the lap's own, a pit
  entry is a stop unless the leader had already finished, a missing stint number is carried
  forward and never back, a position sample is labelled with the car's laps ended before it, and
  the zones fall back to the weekend sessions' sector times, never the race's.

Nothing here names a circuit, driver or lap count.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import BaseModel

from parc.data.distance import NoDistance, integrated_distance_m, lap_distance_m
from parc.data.eligibility import eligibility, without_generated
from parc.data.models import (
    CircuitConfig,
    CircuitLengthMissing,
    EligibilityParams,
    RaceConfig,
    RaceNotEligible,
    RawSession,
    RawWeekend,
)

LAP_COLUMNS = [
    "driver",
    "lap",
    "lap_time_s",
    "s1_s",
    "s2_s",
    "s3_s",
    "speed_i1",
    "speed_i2",
    "speed_fl",
    "speed_st",
    "compound",
    "tyre_age",
    "fresh_tyre",
    "stint",
    "pit_in",
    "pit_out",
    "pit_lane_s",
    "position",
    "gap_ahead_s",
    "gap_leader_s",
    "track_status",
    "is_accurate",
]
CAR_COLUMNS = [
    "driver",
    "lap",
    "t_lap_s",
    "speed_kmh",
    "rpm",
    "gear",
    "throttle",
    "brake",
    "drs",
    "distance_m",
    "frozen",
    "zone",
]
RACE_LIKE = ("race", "sprint")
STATUS_ORDER = ("5", "4", "6", "7", "3", "2", "1")  # worst first
FROZEN_MIN_RUN = 3  # samples
FROZEN_MIN_SPEED_KMH = 80.0
GAP_S = 1.0  # a gap in a stream is a step over this
THROTTLE_MAX = 100.0  # throttle is a percentage; the feed's 104 is a fault code
CLASSIFIED_SHARE = 0.9  # FIA: a car is classified when it completed this share of the winner's laps
END_TOLERANCE_S = 5e-4  # timestamps are ms; an event this close after a lap end is still in the lap


class Manifest(BaseModel):
    race_id: str
    origin: str = "fastf1"
    total_laps: int
    files: dict[str, str]  # file name -> sha256


# --------------------------------------------------------------------------------------------
# Telemetry rules (pure)


def lap_track_status(codes) -> str | None:
    """One track-status code for a lap from the codes listed for it ("124" -> "4")."""
    if codes is None or (isinstance(codes, float) and np.isnan(codes)):
        return None
    text = str(codes)
    for code in STATUS_ORDER:
        if code in text:
            return code
    return text[:1] or None


def frozen_mask(
    speed: np.ndarray,
    rpm: np.ndarray,
    *,
    min_run: int = FROZEN_MIN_RUN,
    min_speed: float = FROZEN_MIN_SPEED_KMH,
    segments: np.ndarray | None = None,
) -> np.ndarray:
    """Samples in a run of at least `min_run` with speed and RPM both unchanged, above `min_speed`.
    With `segments` (one label per sample), a run never crosses from one segment to the next."""
    speed = np.asarray(speed, dtype=float)
    rpm = np.asarray(rpm, dtype=float)
    if len(speed) == 0:
        return np.zeros(0, dtype=bool)
    unchanged = (speed[1:] == speed[:-1]) & (rpm[1:] == rpm[:-1])
    if segments is not None:
        seg = np.asarray(segments)
        unchanged &= seg[1:] == seg[:-1]
    same = np.concatenate([[False], unchanged])
    run_id = np.cumsum(~same)
    sizes = np.bincount(run_id)[run_id]
    return (sizes >= min_run) & (speed > min_speed)


def _prep_stream(frame: pd.DataFrame) -> pd.DataFrame:
    """A raw FastF1 car-data stream as plain arrays, with the rule masks."""
    speed = frame["Speed"].to_numpy(dtype=float)
    rpm = frame["RPM"].to_numpy(dtype=float)
    thr = frame["Throttle"].to_numpy(dtype=float)
    return pd.DataFrame(
        {
            "t": frame["SessionTime"].dt.total_seconds().to_numpy(),
            "speed": speed,
            "rpm": rpm,
            "gear": frame["nGear"].to_numpy(),
            "throttle": thr,
            "brake": frame["Brake"].to_numpy(dtype=bool),
            "drs": frame["DRS"].to_numpy(),
            "frozen": frozen_mask(speed, rpm),
            "thr104": thr == 104.0,
            "thr_bad": thr > THROTTLE_MAX,
        }
    )


def clean_car_data(frame: pd.DataFrame) -> pd.DataFrame:
    """Apply the telemetry rules to one raw FastF1 car-data stream.

    Throttle above 100 (the feed's 104) becomes NaN. A frozen span (speed and RPM unchanged for at
    least 3 consecutive samples above 80 km/h) is dropped, so the `frozen` column of the result is
    all False. Nothing is interpolated. Columns: session_time_s, speed_kmh, rpm, gear, throttle,
    brake, drs, frozen.
    """
    d = _prep_stream(frame)
    d["throttle"] = d["throttle"].where(~d["thr_bad"])
    d = d[~d["frozen"]].reset_index(drop=True)
    return pd.DataFrame(
        {
            "session_time_s": d["t"],
            "speed_kmh": d["speed"],
            "rpm": d["rpm"],
            "gear": d["gear"],
            "throttle": d["throttle"],
            "brake": d["brake"],
            "drs": d["drs"],
            "frozen": False,
        }
    )


# --------------------------------------------------------------------------------------------
# Lap tables


def _secs(s: pd.Series) -> pd.Series:
    return s.dt.total_seconds()


def _race_start_s(s: RawSession) -> float | None:
    """Session time of the first "Started", else the earliest lap-1 start."""
    st = s.session_status
    if len(st) and {"Time", "Status"} <= set(st.columns):
        started = st.loc[st["Status"].astype(str) == "Started", "Time"]
        if len(started):
            return float(started.min().total_seconds())
    laps = without_generated(s.laps)
    if len(laps) and "LapStartTime" in laps:
        first = laps.loc[laps["LapNumber"] == 1, "LapStartTime"].dropna()
        if len(first):
            return float(first.min().total_seconds())
    return None


def _weather_track_temp(weather: pd.DataFrame, at_s: np.ndarray) -> np.ndarray:
    """Track temperature of the latest weather sample at or before each time (NaN if none)."""
    out = np.full(len(at_s), np.nan)
    if not len(weather) or "TrackTemp" not in weather:
        return out
    w = weather.assign(t=_secs(weather["Time"])).sort_values("t")
    wt, temp = w["t"].to_numpy(), w["TrackTemp"].to_numpy(dtype=float)
    ok = ~np.isnan(at_s)
    idx = np.searchsorted(wt, at_s[ok], side="right") - 1
    vals = np.where(idx >= 0, temp[np.clip(idx, 0, None)], np.nan)
    out[ok] = vals
    return out


def _lap_table(s: RawSession) -> pd.DataFrame:
    """The 22 lap columns, `lap_end_s` and the internal `lap_start_s`, sorted by driver and lap.

    The laps FastF1 invented (`FastF1Generated`) are dropped first: a "retired on track" lap exists
    only when a later "Finished" status does, and a lap 1 for a car with no timing is no lap. Nothing
    below sees them; a car's retirement is judged from its position samples at the cut instead."""
    race_like = s.role in RACE_LIKE
    start = _race_start_s(s) if race_like else None
    own = without_generated(s.laps)
    L = own[own["LapNumber"].notna()].copy()
    L = L.sort_values(["Driver", "LapNumber"], kind="stable").reset_index(drop=True)
    lap = L["LapNumber"].astype(int)
    end = _secs(L["Time"])
    lap_time = _secs(L["LapTime"])
    begin = _secs(L["LapStartTime"]) if "LapStartTime" in L else pd.Series(np.nan, index=L.index)
    if start is not None:
        begin = begin.fillna(start)
    first = lap == 1
    if race_like:
        # lap 1 is often untimed (Ergast); recover it from the lap-end time and the start
        lap_time = lap_time.where(~(first & lap_time.isna()), end - begin)
    # a lap starts when the car's previous lap ended; lap 1 starts at the race start
    prev_end = end.groupby(L["Driver"]).shift(1)
    contiguous = L.groupby("Driver")["LapNumber"].diff() == 1
    lap_start = prev_end.where(contiguous, np.nan).where(~first, begin)

    pit_in = L["PitInTime"].notna()
    if race_like and end.notna().any():
        # a pit entry on a lap that ends once the leader has finished (the in-lap after the flag)
        # is not a stop; every earlier pit entry is, whatever happens later (a car that enters the
        # pits and retires there made a stop, as far as anyone knew at that lap's end)
        last_lap = lap[end.notna()].max()
        finish = end[(lap == last_lap) & end.notna()].min()
        pit_in &= end.round(3) < round(float(finish), 3)
    pit_out = L["PitOutTime"].notna()
    next_out = L.groupby("Driver")["PitOutTime"].shift(-1)
    next_lap = L.groupby("Driver")["LapNumber"].shift(-1)
    lane = _secs(next_out) - _secs(L["PitInTime"])
    pit_lane = lane.where(pit_in & (next_lap == L["LapNumber"] + 1) & (lane > 0))

    stint = L["Stint"].groupby(L["Driver"]).ffill().fillna(1)  # carried forward, never back
    df = pd.DataFrame(
        {
            "driver": L["Driver"].astype(str),
            "lap": lap.to_numpy(),
            "lap_time_s": lap_time.round(3),
            "s1_s": _secs(L["Sector1Time"]).where(~(race_like & first)).round(3),
            "s2_s": _secs(L["Sector2Time"]).round(3),
            "s3_s": _secs(L["Sector3Time"]).round(3),
            "speed_i1": L["SpeedI1"].astype(float),
            "speed_i2": L["SpeedI2"].astype(float),
            "speed_fl": L["SpeedFL"].astype(float),
            "speed_st": L["SpeedST"].astype(float),
            "compound": L["Compound"],
            "tyre_age": L["TyreLife"].astype(float),
            "fresh_tyre": L["FreshTyre"].fillna(False).astype(bool),
            "stint": stint.astype("int64"),
            "pit_in": pit_in.astype(bool),
            "pit_out": pit_out.astype(bool),
            "pit_lane_s": pit_lane.round(3),
            "position": np.nan,
            "gap_ahead_s": np.nan,
            "gap_leader_s": np.nan,
            "track_status": L["TrackStatus"].map(lap_track_status),
            "is_accurate": L["IsAccurate"].fillna(False).astype(bool),
        }
    )
    df["lap_end_s"] = end.round(3).to_numpy()
    if race_like:
        df["position"] = df.groupby("lap")["lap_end_s"].rank(method="first")
        df["gap_leader_s"] = (
            df["lap_end_s"] - df.groupby("lap")["lap_end_s"].transform("min")
        ).round(3)
        order = df.sort_values(["lap", "position"])
        ahead = order.groupby("lap")["lap_end_s"].shift(1)
        df["gap_ahead_s"] = (df["lap_end_s"] - ahead).round(3)
    df["lap_start_s"] = lap_start.to_numpy()
    return df.sort_values(["driver", "lap"]).reset_index(drop=True)


def _leader_ends(laps: pd.DataFrame) -> pd.Series:
    """Session time at which the first car completes each lap number that has a timed lap, indexed
    by lap number and never decreasing. A lap number no car timed is simply absent (the cut at that
    number is refused by the store), so nothing here counts laps by position."""
    ends = laps.dropna(subset=["lap_end_s"]).groupby("lap")["lap_end_s"].min().sort_index()
    return pd.Series(np.maximum.accumulate(ends.to_numpy(dtype=float)), index=ends.index)


def _lap_in_progress(t: np.ndarray, ends: pd.Series, race_start_s: float | None) -> np.ndarray:
    """The race lap in progress at session time t; 0 before the start. It is the lap after the last
    lap number whose leader end is at or before t, by lap number (a missing number does not shift
    the labels), and never more than the last lap."""
    if len(ends) == 0:
        lap = np.ones(len(t), dtype="int64")
    else:
        numbers = ends.index.to_numpy(dtype="int64")
        idx = np.searchsorted(ends.to_numpy(dtype=float) + END_TOLERANCE_S, t, side="left")
        prev = np.where(idx > 0, numbers[np.maximum(idx - 1, 0)], 0)
        lap = np.clip(prev + 1, 1, int(numbers[-1]))
    if race_start_s is not None:
        lap = np.where(t < race_start_s, 0, lap)
    return lap.astype("int64")


def _session_t0(s: RawSession) -> pd.Timestamp | None:
    """Wall-clock time of session time zero."""
    L = without_generated(s.laps)
    if len(L) and {"LapStartDate", "LapStartTime"} <= set(L.columns):
        ok = L["LapStartDate"].notna() & L["LapStartTime"].notna()
        if (ok & (L["LapNumber"] == 1)).any():  # the start only: nothing later moves the clock
            ok &= L["LapNumber"] == 1
        if ok.any():
            diff = (L.loc[ok, "LapStartDate"] - L.loc[ok, "LapStartTime"]).sort_values()
            return pd.Timestamp(diff.iloc[len(diff) // 2])
    for frame in s.car_data.values():
        if len(frame) and {"Date", "SessionTime"} <= set(frame.columns):
            return pd.Timestamp(frame["Date"].iloc[0] - frame["SessionTime"].iloc[0])
    return None


def _race_control_table(s: RawSession, ends: pd.Series) -> pd.DataFrame:
    rc = s.race_control
    cols = ["time_s", "lap", "category", "message", "flag", "scope", "sector", "racing_number"]
    if rc is None or rc.empty:
        return pd.DataFrame({c: [] for c in cols})
    t0 = _session_t0(s)
    if t0 is None:
        raise ValueError(f"{s.name}: no wall-clock reference to time the race-control messages")
    t = (pd.to_datetime(rc["Time"]) - t0).dt.total_seconds().to_numpy()
    df = pd.DataFrame(
        {
            "time_s": t,
            "lap": _lap_in_progress(t, ends, _race_start_s(s)),
            "category": rc["Category"].to_numpy(),
            "message": rc["Message"].to_numpy(),
            "flag": rc["Flag"].to_numpy(),
            "scope": rc["Scope"].to_numpy(),
            "sector": rc["Sector"].to_numpy(),
            "racing_number": rc["RacingNumber"].astype("object").to_numpy(),
        }
    )
    return df.sort_values("time_s", kind="stable").reset_index(drop=True)


def _weather_table(raw: RawWeekend, ends: pd.Series) -> pd.DataFrame:
    parts = []
    for name, s in raw.sessions.items():
        w = s.weather
        if w is None or w.empty:
            continue
        t = _secs(w["Time"]).to_numpy()
        lap = (
            _lap_in_progress(t, ends, _race_start_s(s))
            if s.role == "race"
            else np.zeros(len(t), "int64")
        )
        parts.append(
            pd.DataFrame(
                {
                    "session": name,
                    "role": s.role,
                    "time_s": t,
                    "lap": lap,
                    "air_temp_c": w["AirTemp"].to_numpy(dtype=float),
                    "humidity": w["Humidity"].to_numpy(dtype=float),
                    "pressure": w["Pressure"].to_numpy(dtype=float),
                    "rainfall": w["Rainfall"].astype(bool).to_numpy(),
                    "track_temp_c": w["TrackTemp"].to_numpy(dtype=float),
                    "wind_direction": pd.to_numeric(w["WindDirection"]).astype(float).to_numpy(),
                    "wind_speed": w["WindSpeed"].to_numpy(dtype=float),
                }
            )
        )
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def _results_table(laps: pd.DataFrame, team_of: dict[str, str]) -> pd.DataFrame:
    """Results from the final-lap session times: laps, then the time the last lap ended. A car is
    classified when it completed at least the floor of 90 percent of the winner's laps, whether it
    retired or was still running a lap or more down at the flag."""
    done = laps.dropna(subset=["lap_end_s"])
    last = done.sort_values("lap").groupby("driver").tail(1)
    leader_laps = int(done["lap"].max())
    # FIA: classified when the car completed at least 90 percent of the winner's laps, rounded down
    # (the rounding keeps a float product such as 0.9 * 110 from tipping a car over)
    floor_laps = int(np.floor(round(CLASSIFIED_SHARE * leader_laps, 9)))
    order = last.sort_values(["lap", "lap_end_s"], ascending=[False, True])
    win_end = float(order.iloc[0]["lap_end_s"])
    rows = []
    for pos, (_, r) in enumerate(order.iterrows(), start=1):
        n = int(r["lap"])
        if n == leader_laps:
            status = "Finished"
        elif r["lap_end_s"] >= win_end:  # crossed the line after the winner: lapped, still running
            status = f"+{leader_laps - n} Lap" + ("" if leader_laps - n == 1 else "s")
        else:
            status = "Retired"
        rows.append(
            {
                "driver": r["driver"],
                "team": team_of.get(r["driver"]),
                "position": pos,
                "laps": n,
                "gap_s": round(float(r["lap_end_s"]) - win_end, 3) if n == leader_laps else np.nan,
                "finish_time_s": float(r["lap_end_s"]),
                "status": status,
                "classified": n >= floor_laps,
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------------
# Zones


def _zones_table(circuit: CircuitConfig, race: RawSession, laps: pd.DataFrame) -> pd.DataFrame:
    """Zones from the person-entered names, else the circuit information (INFERRED), else sectors.

    `laps` are the weekend sessions' laps: zones are visible at every cut, so the sector-share
    fallback never reads a race lap."""
    length = float(circuit.official_length_m)
    if circuit.zones:
        rows = [
            (z["name"], float(z["start_m"]), float(z["end_m"]), "config") for z in circuit.zones
        ]
    else:
        corners = (race.circuit_info or {}).get("corners")
        if corners is not None and len(corners):
            c = corners.sort_values("Distance")
            dist = np.clip(c["Distance"].to_numpy(dtype=float), 0.0, length)
            names = [
                f"T{int(n)}{'' if pd.isna(letter) else letter}"
                for n, letter in zip(c["Number"], c["Letter"], strict=True)
            ]
            edges = np.concatenate([[0.0], (dist[1:] + dist[:-1]) / 2.0, [length]])
            rows = [
                (name, float(a), float(b), "INFERRED")
                for name, a, b in zip(names, edges[:-1], edges[1:], strict=True)
                if b > a
            ]
        elif circuit.sector_bounds_m:
            edges = [0.0, *map(float, circuit.sector_bounds_m), length]
            rows = [
                (f"S{i + 1}", a, b, "config")
                for i, (a, b) in enumerate(zip(edges[:-1], edges[1:], strict=True))
            ]
        else:  # the three timing sectors, cut at the share of the median sector times
            if len(laps):
                acc = laps[laps["is_accurate"]]
            else:
                acc = pd.DataFrame({"s1_s": [], "s2_s": [], "s3_s": []})
            med = np.array([acc[f"s{i}_s"].median() for i in (1, 2, 3)], dtype=float)
            if np.isnan(med).any() or med.sum() <= 0:
                rows = [("S1", 0.0, length, "sector_share")]
            else:
                edges = np.concatenate([[0.0], np.cumsum(med) / med.sum() * length])
                rows = [
                    (f"S{i + 1}", float(edges[i]), float(edges[i + 1]), "sector_share")
                    for i in range(3)
                ]
    return pd.DataFrame(rows, columns=["zone", "start_m", "end_m", "source"])


# --------------------------------------------------------------------------------------------
# Telemetry tables


def _rotate(x: np.ndarray, y: np.ndarray, degrees: float) -> tuple[np.ndarray, np.ndarray]:
    """FastF1's own rotation of the track map: a counter-clockwise turn by `degrees`."""
    a = np.deg2rad(degrees)
    return x * np.cos(a) - y * np.sin(a), x * np.sin(a) + y * np.cos(a)


def _lap_bounds(dl: pd.DataFrame) -> pd.DataFrame:
    """Complete laps of one driver: the lap number, start and end in session time."""
    ok = dl["lap_end_s"].notna() & dl["lap_start_s"].notna() & dl["lap_time_s"].notna()
    b = dl.loc[ok, ["lap", "lap_start_s", "lap_end_s"]]
    b = b[b["lap_end_s"] > b["lap_start_s"]].sort_values("lap")
    keep = b["lap_end_s"].diff().fillna(1.0) > 0  # ends must increase for the lap search
    return b[keep].reset_index(drop=True)


def _lap_index(
    t: np.ndarray, starts: np.ndarray, ends: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """(index of the lap each time falls in, mask of times inside a complete lap)."""
    if len(ends) == 0:
        return np.zeros(len(t), dtype=int), np.zeros(len(t), dtype=bool)
    li = np.searchsorted(ends, t, side="left")
    inside = (li < len(ends)) & (t > starts[np.minimum(li, len(ends) - 1)])
    return np.minimum(li, len(ends) - 1), inside


def _per_lap(
    li: np.ndarray, inside: np.ndarray, mask: np.ndarray, n: int, weights: np.ndarray | None = None
) -> np.ndarray:
    """Count (or sum `weights` of) the samples in `mask` that fall inside each of `n` laps."""
    sel = inside & mask
    return np.bincount(li[sel], weights=None if weights is None else weights[sel], minlength=n)


def _leader_finish_s(laps: pd.DataFrame) -> float:
    """Session time at which the leader completed the last lap: the last cut moment."""
    done = laps.dropna(subset=["lap_end_s"])
    return float(done.loc[done["lap"] == done["lap"].max(), "lap_end_s"].min())


def _ended_laps(dl: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(lap numbers, end times) of one driver's laps with an end time, ends strictly increasing."""
    e = dl.dropna(subset=["lap_end_s"]).sort_values("lap")
    ends = e["lap_end_s"].to_numpy(dtype=float)
    prior = np.maximum.accumulate(np.concatenate([[-np.inf], ends[:-1]]))
    keep = ends > prior
    return e["lap"].to_numpy()[keep].astype("int64"), ends[keep]


def _lap_of_sample(t: np.ndarray, lap_no: np.ndarray, ends: np.ndarray) -> np.ndarray:
    """The lap a sample at session time t belongs to, from the laps ended before it only: one more
    than the last lap that ended before t (a sample at a lap-end instant belongs to that lap)."""
    if len(ends) == 0:  # a car with no lap ended at all: every sample is on its first lap
        return np.ones(len(t), dtype="int64")
    idx = np.searchsorted(ends, t, side="left")
    prev = np.where(idx > 0, lap_no[np.maximum(idx - 1, 0)], 0)
    return (prev + 1).astype("int64")


def _telemetry(
    race: RawSession,
    laps: pd.DataFrame,
    circuit: CircuitConfig,
    zones: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    length = float(circuit.official_length_m)
    bounds_m = circuit.sector_bounds_m or None
    rotation = float((race.circuit_info or {}).get("rotation") or 0.0)
    race_start = _race_start_s(race)
    finish = _leader_finish_s(laps)
    sector_cols = [f"s{i + 1}_s" for i in range(len(bounds_m or []))]
    sectors = laps.set_index(["driver", "lap"])[sector_cols] if sector_cols else None
    zone_starts = zones["start_m"].to_numpy()
    zone_names = zones["zone"].to_numpy()

    cars, quality, positions = [], [], []
    for code in sorted(race.car_data):
        dl = laps[laps["driver"] == code]
        bounds = _lap_bounds(dl)
        if bounds.empty:
            continue
        starts, ends = bounds["lap_start_s"].to_numpy(), bounds["lap_end_s"].to_numpy()
        lap_no = bounds["lap"].to_numpy()
        n = len(bounds)

        d = _prep_stream(race.car_data[code])
        t = d["t"].to_numpy()
        li, inside = _lap_index(t, starts, ends)
        # a frozen run is looked for inside one lap, so a lap never depends on the next one
        frozen = frozen_mask(
            d["speed"].to_numpy(), d["rpm"].to_numpy(), segments=np.where(inside, li, -1)
        )
        step = np.diff(t, prepend=np.nan)
        normal = np.isfinite(step) & (step > 0) & (step <= GAP_S)
        # the usual sample interval, per lap: the lost-sample count reads only the lap's own samples
        sel = inside & normal
        med_lap = pd.Series(step[sel]).groupby(li[sel]).median().reindex(range(n)).to_numpy()
        med = med_lap[li]
        gap = np.isfinite(step) & (step > GAP_S)
        ok_med = np.isfinite(med)
        lost = np.where(
            gap & ok_med, np.maximum(np.round(step / np.where(ok_med, med, 1.0)) - 1.0, 0.0), 0.0
        )

        n_raw = _per_lap(li, inside, np.ones(len(t), dtype=bool), n)
        n104 = _per_lap(li, inside, d["thr104"].to_numpy(), n)
        nfro = _per_lap(li, inside, frozen, n)
        ngap = _per_lap(li, inside, np.ones(len(t), dtype=bool), n, lost)
        closure = np.full(n, np.nan)

        keep = inside & ~frozen
        tk, lk = t[keep], li[keep]
        vk = d["speed"].to_numpy()[keep]
        t_lap = tk - starts[lk]
        dist = np.full(len(tk), np.nan)
        for k in np.unique(lk):
            m = lk == k
            times = None
            if sectors is not None:
                key = (code, int(lap_no[k]))
                if key in sectors.index:
                    times = [float(x) for x in sectors.loc[key].to_numpy(dtype=float)]
                else:
                    times = [np.nan] * len(sector_cols)
            raw = integrated_distance_m(t_lap[m], vk[m])
            if len(raw):
                closure[k] = abs(float(raw[-1]) - length) / length * 100.0
            try:
                dist[m] = lap_distance_m(t_lap[m], vk[m], length, bounds_m, times)
            except NoDistance:
                pass  # the lap has no distance: its samples are left out
        ok = ~np.isnan(dist)
        zone_idx = np.clip(np.searchsorted(zone_starts, dist[ok], side="right") - 1, 0, None)
        thr = d["throttle"].to_numpy()[keep][ok]
        thr = np.where(thr > THROTTLE_MAX, np.nan, thr)
        cars.append(
            pd.DataFrame(
                {
                    "driver": code,
                    "lap": lap_no[lk[ok]].astype("int64"),
                    "t_lap_s": t_lap[ok],
                    "speed_kmh": vk[ok],
                    "rpm": d["rpm"].to_numpy()[keep][ok],
                    "gear": d["gear"].to_numpy()[keep][ok],
                    "throttle": thr,
                    "brake": d["brake"].to_numpy()[keep][ok],
                    "drs": d["drs"].to_numpy()[keep][ok],
                    "distance_m": dist[ok],
                    "frozen": False,
                    "zone": zone_names[zone_idx],
                }
            )
        )
        quality.append(
            pd.DataFrame(
                {
                    "driver": code,
                    "lap": lap_no.astype("int64"),
                    "n_samples_raw": n_raw.astype("int64"),
                    "n_throttle_104": n104.astype("int64"),
                    "n_frozen": nfro.astype("int64"),
                    "n_gap": np.round(ngap).astype("int64"),
                    "closure_error_pct": closure,
                }
            )
        )

    # positions: every car in the position feed, from the race start, whether or not it has a
    # complete lap (a car that stops on lap 1 has none), so what a car's rows are never depends on
    # whether its first lap is completed later
    all_starts = laps["lap_start_s"].dropna()
    for code in sorted(race.position_data):
        pos = race.position_data[code]
        if pos is None or not len(pos):
            continue
        dl = laps[laps["driver"] == code]
        # one begin for every car: the race start. A car's own lap-1 start exists only if it
        # completes a lap, so using it would make a car's rows depend on what happens later.
        if race_start is not None:
            begin = race_start
        elif len(all_starts):
            begin = float(all_starts.min())  # the race start is unknown: the earliest lap start
        else:
            continue  # no lap start anywhere: the race start cannot be placed
        # every sample from the race start to the leader's finish, labelled from the laps
        # ended before it, so a sample never depends on whether its lap is completed later
        done_no, done_end = _ended_laps(dl)
        pt = pos["SessionTime"].dt.total_seconds().to_numpy()
        fix = ~((pos["X"] == 0) & (pos["Y"] == 0) & (pos["Z"] == 0)).to_numpy()  # no fix yet
        sel = (pt > begin) & (pt <= finish) & fix
        x, y = _rotate(
            pos["X"].to_numpy(float)[sel] / 10.0, pos["Y"].to_numpy(float)[sel] / 10.0, rotation
        )
        positions.append(
            pd.DataFrame(
                {
                    "driver": code,
                    "lap": _lap_of_sample(pt[sel], done_no, done_end),
                    "session_time_s": pt[sel],
                    "x_m": x,
                    "y_m": y,
                    "z_m": pos["Z"].to_numpy(float)[sel] / 10.0,
                }
            )
        )

    def cat(parts: list[pd.DataFrame]) -> pd.DataFrame:
        return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

    return {
        "car_data_clean": cat(cars),
        "quality_counts": cat(quality),
        "positions": cat(positions),
    }


def _outline(positions: pd.DataFrame, laps: pd.DataFrame) -> pd.DataFrame:
    """The leader's own lap 1 (the first car to finish lap 1), in metres. Never another car's lap,
    which would end after the cut-1 moment: with no position data for the leader it is empty, and
    the map shows nothing."""
    cols = ["x_m", "y_m", "z_m"]  # z_m is the height, metres, not rotated (D78)
    empty = pd.DataFrame({c: pd.Series(dtype=float) for c in cols})
    first = laps[(laps["lap"] == 1)].dropna(subset=["lap_end_s"]).sort_values("lap_end_s")
    if first.empty or positions.empty:
        return empty
    leader = first["driver"].iloc[0]
    one = positions[(positions["driver"] == leader) & (positions["lap"] == 1)]
    return one[cols].reset_index(drop=True) if len(one) else empty


# --------------------------------------------------------------------------------------------
# Build


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _check_weekend_precedes_race(raw: RawWeekend, rs: RawSession, elig) -> None:
    """Raise ValueError naming the first weekend session whose laps end after the race starts.

    The weekend tables are visible at every cut, so nothing in them may be from after the race has
    started. Each session has its own clock, so the check is in wall-clock time: the session's time
    zero plus its last lap end, against the race's time zero plus its start. A session whose clock
    cannot be placed (no lap start dates) is not checked; FastF1 sets them for every real lap.
    """
    t0, begin = _session_t0(rs), _race_start_s(rs)
    if t0 is None or begin is None:
        return
    race_start = t0 + pd.Timedelta(seconds=begin)
    for name, s in raw.sessions.items():
        if s.role == "race" or elig.sessions.get(name) != "ok":
            continue
        laps = without_generated(s.laps)
        s0 = _session_t0(s)
        ends = _secs(laps["Time"]).dropna() if len(laps) else pd.Series(dtype=float)
        if s0 is None or ends.empty:
            continue
        end = s0 + pd.Timedelta(seconds=float(ends.max()))
        if end > race_start:
            raise ValueError(
                f"weekend session {name!r}: its last lap ends at {end}, after the race's first "
                f"lap starts at {race_start}; weekend tables never hold anything from after the race"
            )


def _build(raw: RawWeekend, race: RaceConfig, circuit: CircuitConfig, elig, root: Path) -> int:
    rs = raw.race
    _check_weekend_precedes_race(raw, rs, elig)
    laps = _lap_table(rs)
    ends = _leader_ends(laps)
    write = lambda name, df: df.to_parquet(root / f"{name}.parquet", index=False)  # noqa: E731
    internal = ["lap_start_s"]

    write("laps", laps.drop(columns=internal)[[*LAP_COLUMNS, "lap_end_s"]])

    weekend = []
    for name, s in raw.sessions.items():
        if s.role == "race" or elig.sessions.get(name) != "ok":
            continue
        part = _lap_table(s).drop(columns=internal)
        part["session"] = name
        part["role"] = s.role
        part["track_temp_c"] = _weather_track_temp(s.weather, part["lap_end_s"].to_numpy())
        weekend.append(part[[*LAP_COLUMNS, "lap_end_s", "session", "role", "track_temp_c"]])
    weekend_laps = pd.concat(weekend, ignore_index=True) if weekend else pd.DataFrame()
    write("weekend_laps", weekend_laps)

    write("race_control", _race_control_table(rs, ends))
    write("weather", _weather_table(raw, ends))
    team_of = (
        without_generated(rs.laps)
        .dropna(subset=["Team"])
        .drop_duplicates("Driver")
        .set_index("Driver")["Team"]
        .to_dict()
    )
    write("results", _results_table(laps, team_of))
    zones = _zones_table(circuit, rs, weekend_laps)
    write("zones", zones)

    if rs.car_data:
        tables = _telemetry(rs, laps, circuit, zones)
        write("car_data_clean", tables["car_data_clean"][CAR_COLUMNS])
        write("quality_counts", tables["quality_counts"])
        if len(tables["positions"]):
            write("positions", tables["positions"])
        write("track_outline", _outline(tables["positions"], laps))

    _write_json(
        root / "eligibility.json",
        {
            "race": str(elig.race),
            "reasons": list(elig.reasons),
            "sessions": {
                n: ("ok" if s.role == "race" else elig.sessions.get(n, "ok"))
                for n, s in raw.sessions.items()
            },
            "session_reasons": dict(elig.session_reasons),
        },
    )
    _write_json(
        root / "meta.json",
        {
            "race_id": race.race_id,
            "race_date": race.race_date.isoformat() if race.race_date else None,
            "circuit_key": race.circuit_key,
            "layout_id": circuit.layout_id,
        },
    )
    _write_json(
        root / "raw_quality.json",
        {
            n: {
                "misaligned": {str(k): int(v) for k, v in s.misaligned.items()},
                "repaired_stints": {str(k): int(v) for k, v in s.repaired_stints.items()},
            }
            for n, s in raw.sessions.items()
        },
    )
    return int(laps["lap"].max())


def file_hashes(root: Path) -> dict[str, str]:
    """SHA-256 of every file in `root` except manifest.json."""
    return {
        p.name: _sha256(p)
        for p in sorted(Path(root).iterdir())
        if p.is_file() and p.name != "manifest.json"
    }


def rehash_manifest(root: Path) -> Manifest:
    """Rewrite `root/manifest.json` with the hashes of the files now in `root` (for a stage that
    adds a file to a built race, such as features.parquet) and return it."""
    root = Path(root)
    old = Manifest(**json.loads((root / "manifest.json").read_text(encoding="utf-8")))
    manifest = old.model_copy(update={"files": file_hashes(root)})
    _write_json(root / "manifest.json", manifest.model_dump())
    return manifest


def build_clean(
    raw: RawWeekend,
    race: RaceConfig,
    circuit: CircuitConfig,
    out: Path,
    params: EligibilityParams | None = None,
) -> Manifest:
    """Write `out/<race.race_id>/` for an eligible race and return its manifest.

    `params` are the eligibility thresholds (params.yaml `eligibility`; the defaults when None), the
    same ones the eligibility stage used. Raises RaceNotEligible(code) for a race that is not
    eligible and CircuitLengthMissing when the layout has no official length; in both cases nothing
    is written.
    """
    elig = eligibility(raw, params if params is not None else EligibilityParams())
    if elig.race != "ok":
        raise RaceNotEligible(elig.race)
    if circuit.official_length_m is None:
        raise CircuitLengthMissing(f"{circuit.layout_id} has no official_length_m entered")

    out = Path(out)
    final = out / race.race_id
    partial = out / f"{race.race_id}.partial"
    if partial.exists():
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    try:
        total_laps = _build(raw, race, circuit, elig, partial)
        manifest = Manifest(race_id=race.race_id, total_laps=total_laps, files=file_hashes(partial))
        _write_json(partial / "manifest.json", manifest.model_dump())
        if final.exists():
            shutil.rmtree(final)
        partial.rename(final)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return manifest
