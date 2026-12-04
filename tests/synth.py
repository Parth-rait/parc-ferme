"""Synthetic race weekends and clean-table races for Track A tests.

Two generators share one small race model and never import the code they check
(parc.data.eligibility, clean, store, quality, history, parc.features): the checks run against a
second implementation.

- `synthetic_weekend(**opts)` returns a RawWeekend in FastF1's own column names and dtypes.
- `synthetic_frames(**opts)` returns the frames dict `to_raw` takes (car data keyed by car number).
- `synthetic_race(root, **opts)` writes a clean-tables directory straight with pandas, in the
  schema of PLAN_TRACK_A.md Task A1 "Clean", and returns a SyntheticRace.
- `scramble_after(root, lap, out, seed)` copies a clean directory and permutes every race row that
  happened after the cut moment of `lap` (the session time at which the leader completed it), so a
  test can prove nothing past the cut is read. The knowledge cut is a time cut: a row is "after the
  cut" by its time, not by its lap label.

The race is small and fast (10 teams of 2 cars, 16 laps by default, one lap of about 80 s on a
3600 m fixture circuit), with pit stops, a retirement option, neutralisations, rain and wet tyres,
and planted telemetry faults on request. A retired car stops on the line at the end of its last
lap and, as real feeds do, keeps sending its unmoving position until the leader finishes. Nothing
here is real data.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from parc.data.models import CircuitConfig, RaceConfig, RawSession, RawWeekend

REPO = Path(__file__).resolve().parents[1]

TRACK_LENGTH_M = 3600.0
ZONE_BOUNDS_M = (1200.0, 2500.0)
FIXTURE_CIRCUITS: dict[str, dict] = {
    "fixture": {
        "name": "Fixture Ring",
        "layouts": [
            {
                "from": 2022,
                "to": None,
                "official_length_m": TRACK_LENGTH_M,
                "sector_bounds_m": list(ZONE_BOUNDS_M),
                "zones": [
                    {"name": "Z1", "start_m": 0.0, "end_m": ZONE_BOUNDS_M[0]},
                    {"name": "Z2", "start_m": ZONE_BOUNDS_M[0], "end_m": ZONE_BOUNDS_M[1]},
                    {"name": "Z3", "start_m": ZONE_BOUNDS_M[1], "end_m": TRACK_LENGTH_M},
                ],
            }
        ],
    },
    # the same circuit with a new layout from 2023: history must stop at the change
    "layout_fixture": {
        "name": "Layout Fixture Ring",
        "layouts": [
            {"from": 2022, "to": 2022, "official_length_m": 4000.0},
            {"from": 2023, "to": None, "official_length_m": 3900.0},
        ],
    },
}

SESSION_PLANS: dict[str, list[tuple[str, str]]] = {
    "conventional": [
        ("Practice 1", "practice"),
        ("Practice 2", "practice"),
        ("Practice 3", "practice"),
        ("Qualifying", "qualifying"),
        ("Race", "race"),
    ],
    "sprint": [
        ("Practice 1", "practice"),
        ("Qualifying", "qualifying"),
        ("Practice 2", "practice"),
        ("Sprint", "sprint"),
        ("Race", "race"),
    ],
    "sprint_shootout": [
        ("Practice 1", "practice"),
        ("Qualifying", "qualifying"),
        ("Sprint Shootout", "sprint_qualifying"),
        ("Sprint", "sprint"),
        ("Race", "race"),
    ],
    "sprint_qualifying": [
        ("Practice 1", "practice"),
        ("Sprint Qualifying", "sprint_qualifying"),
        ("Sprint", "sprint"),
        ("Qualifying", "qualifying"),
        ("Race", "race"),
    ],
}

DT_CAR = 0.5  # seconds between car-data samples
DT_POS = 1.0  # seconds between position samples
RACE_START_S = 3600.0  # session time at which the race starts
SPRINT_START_S = (
    1800.0  # the sprint runs the day before the race: every weekend session precedes it
)
T0 = datetime(2024, 6, 9, 12, 0, 0)  # session time zero as a wall-clock time

COMPOUND_OFFSET = {"SOFT": -0.7, "MEDIUM": 0.0, "HARD": 0.5, "INTERMEDIATE": 8.0, "WET": 14.0}
COMPOUND_DEG = {"SOFT": 0.09, "MEDIUM": 0.05, "HARD": 0.03, "INTERMEDIATE": 0.04, "WET": 0.04}
# A race stop: the in-lap is IN_LAP_EXTRA_S slower than the same lap without the stop, and the
# out-lap is the pit-lane time plus OUT_LAP_EXTRA_S slower. So the generator's true loss of a stop
# (on the same tyre) is pit_lane_s + IN_LAP_EXTRA_S + OUT_LAP_EXTRA_S (D64 tests read it so).
IN_LAP_EXTRA_S = 3.0
OUT_LAP_EXTRA_S = -1.0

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


# --------------------------------------------------------------------------------------------
# Options


@dataclass
class Spec:
    event_format: str = "conventional"
    year: int = 2024
    round: int = 9
    circuit_key: str = "fixture"
    race_date: date = date(2024, 6, 9)
    n_teams: int = 10
    drivers_per_team: int = 2
    laps_scheduled: int | None = None  # originally scheduled distance
    laps_at_start: int | None = None  # distance in force when racing began
    laps_run: int | None = None  # laps the leader actually ran
    session_laps: int = 10
    sprint_laps: int = 6
    wet_race_laps: int = 0  # every car on intermediates for this many laps from lap 2
    inter_laps: int = 0  # the first car alone on intermediates for this many laps
    rain_laps: int = 0  # rainfall recorded for this many laps from lap 2, slicks all round
    wet_session: str | None = None  # a weekend session run on intermediates, with rain
    red_flag: bool = False  # red flag in the race
    red_session: str | None = None  # a weekend session red-flagged for most of its length
    missing_laps_pct: float = 0.0  # share of race driver-laps with no lap time
    misaligned_pct: float = 0.0  # share of race laps FastF1 could not align
    sc_laps: tuple[int, ...] = ()  # leader laps run under the safety car
    vsc_laps: tuple[int, ...] = ()  # leader laps run under the virtual safety car
    retirements: dict[str, int] = field(default_factory=dict)  # driver -> last completed lap
    stops: dict[str, list[int]] | None = None  # driver -> in-laps; default pattern
    throttle_104: int = 0  # throttle samples set to 104 per car
    frozen_samples: int = 0  # length of a frozen run at 250 km/h planted per car
    gaps_over_1s: int = 0  # gaps of 2 s planted per car
    telemetry: bool = True
    seed: int = 0
    race_id: str | None = (
        None  # override of <year>_<circuit_key>, for fixtures that need a fixed id
    )
    driver_codes: tuple[str, ...] | None = None  # override of D01, D02, ...; one code per car

    def resolved(self) -> tuple[int, int, int]:
        """(scheduled, at_start, run). Each defaults to the next one set, then to 16."""
        sched = self.laps_scheduled
        start = self.laps_at_start
        run = self.laps_run
        base = next((v for v in (sched, start, run) if v is not None), 16)
        sched = base if sched is None else sched
        start = sched if start is None else start
        run = start if run is None else run
        return sched, start, run


@dataclass
class Driver:
    code: str
    number: str
    team: str
    index: int
    team_index: int


def _drivers(spec: Spec) -> list[Driver]:
    n = spec.n_teams * spec.drivers_per_team
    if spec.driver_codes is not None and len(spec.driver_codes) != n:
        raise ValueError(f"{len(spec.driver_codes)} driver codes for {n} cars")
    out = []
    for t in range(spec.n_teams):
        for k in range(spec.drivers_per_team):
            i = t * spec.drivers_per_team + k
            code = spec.driver_codes[i] if spec.driver_codes else f"D{i + 1:02d}"
            out.append(Driver(code, str(i + 11), f"Team {t + 1:02d}", i, t))
    return out


def _ms(x):
    return np.round(x, 3)


# --------------------------------------------------------------------------------------------
# The model: per-driver lap tables for each session


def _default_stops(spec: Spec, drivers: list[Driver], n: int) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    if n < 8:
        return {d.code: [] for d in drivers}
    for d in drivers:
        first = int(round(n * 0.4)) + (d.index % 5) - 2
        stops = [min(max(first, 3), n - 3)]
        if d.index < 3 and n >= 12:
            stops.append(min(max(int(round(n * 0.75)), stops[0] + 3), n - 1))
        out[d.code] = stops
    return out


def _stint_compound(d: Driver, stint: int) -> str:
    plans = (("MEDIUM", "HARD", "MEDIUM"), ("SOFT", "HARD", "MEDIUM"))
    return plans[d.index % 2][min(stint - 1, 2)]


def _sim_race_like(
    rng,
    spec: Spec,
    drivers: list[Driver],
    n_laps: int,
    stops: dict[str, list[int]],
    *,
    start_s: float,
    role: str,
    neutral: bool,
    compound_override: dict[tuple[str, int], str],
) -> pd.DataFrame:
    rows = []
    for d in drivers:
        last = min(n_laps, spec.retirements.get(d.code, n_laps)) if neutral else n_laps
        t_end_prev = start_s
        stint, tyre_age, lane = 1, 0, 0.0
        base = 80.0 + 0.12 * d.team_index + 0.05 * (d.index % 2)
        pit_out_at = np.nan  # session time the car left the pit lane, set on the out-lap row
        pit_out_next = False
        for lap in range(1, last + 1):
            tyre_age += 1
            compound = compound_override.get((d.code, lap), _stint_compound(d, stint))
            t = base + COMPOUND_OFFSET[compound] + COMPOUND_DEG[compound] * (tyre_age - 1)
            t += rng.normal(0.0, 0.08)
            if lap == 1:
                t += 4.0 + 0.25 * d.index
            status = "1"
            if neutral and lap in spec.sc_laps:
                t, status = base * 1.35, "4"
            elif neutral and lap in spec.vsc_laps:
                t, status = base * 1.25, "6"
            if neutral and spec.red_flag and lap == max(2, n_laps // 2):
                status = "5"
            pit_in = lap in stops.get(d.code, []) and lap < last
            pit_out = pit_out_next
            if pit_in:
                t += IN_LAP_EXTRA_S
            if pit_out:
                t += lane + OUT_LAP_EXTRA_S
            t = float(_ms(t))
            start = float(_ms(t_end_prev))
            end = float(_ms(start + t))
            s1 = float(_ms(t * 0.30 + rng.normal(0, 0.03)))
            s2 = float(_ms(t * 0.38 + rng.normal(0, 0.03)))
            s3 = float(_ms(t - s1 - s2))
            row = {
                "driver": d.code,
                "number": d.number,
                "team": d.team,
                "lap": lap,
                "start_s": start,
                "end_s": end,
                "lap_time_s": t,
                "s1_s": s1,
                "s2_s": s2,
                "s3_s": s3,
                "speed_i1": float(round(300 + rng.normal(0, 6))),
                "speed_i2": float(round(290 + rng.normal(0, 6))),
                "speed_fl": float(round(280 + rng.normal(0, 6))),
                "speed_st": float(round(320 + rng.normal(0, 6))),
                "compound": compound,
                "tyre_age": float(tyre_age),
                "fresh_tyre": True,
                "stint": float(stint),
                "pit_in": pit_in,
                "pit_out": pit_out,
                "pit_in_s": np.nan,
                "pit_out_s": pit_out_at if pit_out else np.nan,
                "pit_lane_s": np.nan,
                "track_status": status,
                "role": role,
            }
            if pit_in:
                lane = float(_ms(20.0 + rng.normal(0.0, 0.4)))
                row["pit_in_s"] = float(_ms(end - 1.0))
                row["pit_lane_s"] = lane  # on the in-lap row: pit_out minus pit_in
                pit_out_at = float(_ms(end - 1.0 + lane))
                stint += 1
                tyre_age = 0
            pit_out_next = pit_in
            rows.append(row)
            t_end_prev = end
    df = pd.DataFrame(rows)
    # position: rank by crossing time within each lap number
    df["position"] = df.groupby("lap")["end_s"].rank(method="first").astype(float)
    lead = df.groupby("lap")["end_s"].transform("min")
    df["gap_leader_s"] = _ms(df["end_s"] - lead)
    df = df.sort_values(["lap", "position"]).reset_index(drop=True)
    ahead = df.groupby("lap")["end_s"].shift(1)
    df["gap_ahead_s"] = _ms(df["end_s"] - ahead)
    df["is_accurate"] = (
        ~df["pit_in"] & ~df["pit_out"] & df["track_status"].isin(["1", "2"]) & (df["lap"] > 1)
    )
    return df.sort_values(["driver", "lap"]).reset_index(drop=True)


def _sim_run_session(
    rng, spec: Spec, drivers: list[Driver], n_laps: int, *, role: str, wet: bool
) -> pd.DataFrame:
    """Practice or qualifying: an out-lap, flying laps, an in-lap. One run per car."""
    rows = []
    for d in drivers:
        t_prev = 600.0 + 5.0 * d.index
        compound = (
            "SOFT"
            if role in ("qualifying", "sprint_qualifying")
            else ("MEDIUM", "HARD", "SOFT")[d.index % 3]
        )
        base = 80.0 + 0.12 * d.team_index + 0.05 * (d.index % 2)
        for lap in range(1, n_laps + 1):
            comp = "INTERMEDIATE" if (wet and 3 <= lap <= 5) else compound
            t = base + COMPOUND_OFFSET[comp] + COMPOUND_DEG[comp] * (lap - 1) + rng.normal(0, 0.08)
            pit_out, pit_in = lap == 1, lap == n_laps
            if pit_out:
                t += 40.0
            if pit_in:
                t += 25.0
            t = float(_ms(t))
            start, end = float(_ms(t_prev)), float(_ms(t_prev + t))
            s1, s2 = float(_ms(t * 0.30)), float(_ms(t * 0.38))
            rows.append(
                {
                    "driver": d.code,
                    "number": d.number,
                    "team": d.team,
                    "lap": lap,
                    "start_s": start,
                    "end_s": end,
                    "lap_time_s": t,
                    "s1_s": s1,
                    "s2_s": s2,
                    "s3_s": float(_ms(t - s1 - s2)),
                    "speed_i1": float(round(300 + rng.normal(0, 6))),
                    "speed_i2": 290.0,
                    "speed_fl": 280.0,
                    "speed_st": 320.0,
                    "compound": comp,
                    "tyre_age": float(lap),
                    "fresh_tyre": True,
                    "stint": 1.0,
                    "pit_in": pit_in,
                    "pit_out": pit_out,
                    "pit_in_s": end - 1.0 if pit_in else np.nan,
                    "pit_out_s": start + 20.0 if pit_out else np.nan,
                    "pit_lane_s": 20.0 if pit_in else np.nan,
                    "track_status": "1",
                    "role": role,
                    "position": np.nan,
                    "gap_leader_s": np.nan,
                    "gap_ahead_s": np.nan,
                }
            )
            t_prev = end
    df = pd.DataFrame(rows)
    df["is_accurate"] = ~df["pit_in"] & ~df["pit_out"]
    return df


# --------------------------------------------------------------------------------------------
# The whole weekend


@dataclass
class SessionSim:
    name: str
    role: str
    laps: pd.DataFrame
    weather: pd.DataFrame
    track_status: pd.DataFrame
    race_control: pd.DataFrame
    session_status: pd.DataFrame
    wet: bool = False
    red: bool = False
    telemetry: dict | None = None  # race only: per driver arrays


@dataclass
class World:
    spec: Spec
    race: RaceConfig
    drivers: list[Driver]
    sessions: dict[str, SessionSim]
    scheduled: int
    at_start: int
    run: int

    @property
    def race_sim(self) -> SessionSim:
        return next(s for s in self.sessions.values() if s.role == "race")


def _weather(
    rng, t_end: float, rain_windows: list[tuple[float, float]], lap_of=None
) -> pd.DataFrame:
    t = np.arange(0.0, t_end + 60.0, 60.0)
    rain = np.zeros(len(t), dtype=bool)
    for a, b in rain_windows:
        rain |= (t >= a) & (t <= b)
    return pd.DataFrame(
        {
            "time_s": t,
            "air_temp_c": 28.0 + 0.002 * t,
            "humidity": 45.0 + 0.0 * t,
            "pressure": 1005.0 + 0.0 * t,
            "rainfall": rain,
            "track_temp_c": 38.0 + 0.003 * t,
            "wind_direction": 180.0 + 0.0 * t,
            "wind_speed": 2.0 + 0.0 * t,
        }
    )


def _track_status_frame(
    spec: Spec,
    leader_start: dict[int, float],
    leader_end: dict[int, float],
    n_laps: int,
    red: bool,
    neutral: bool,
) -> pd.DataFrame:
    rows = [(0.0, "1", "AllClear")]
    for laps, code, on, off in (
        (spec.sc_laps if neutral else (), "4", "SCDeployed", "AllClear"),
        (spec.vsc_laps if neutral else (), "6", "VSCDeployed", "AllClear"),
    ):
        laps = sorted(n for n in laps if n in leader_start)
        if laps:
            rows.append((leader_start[laps[0]], code, on))
            rows.append((leader_end[laps[-1]], "1", off))
    if red:
        lap = max(2, n_laps // 2)
        rows.append((leader_end[lap], "5", "Red"))
        rows.append((leader_end[lap] + 600.0, "1", "AllClear"))
    rows.sort()
    return pd.DataFrame(rows, columns=["time_s", "Status", "Message"])


def build_world(**opts) -> World:
    spec = Spec(**opts)
    if spec.event_format not in SESSION_PLANS:
        raise ValueError(f"unknown event format {spec.event_format!r}")
    rng = np.random.default_rng(spec.seed)
    drivers = _drivers(spec)
    sched, at_start, run = spec.resolved()
    plan = SESSION_PLANS[spec.event_format]
    race = RaceConfig(
        race_id=spec.race_id or f"{spec.year}_{spec.circuit_key}",
        year=spec.year,
        round=spec.round,
        event_name=f"Fixture Grand Prix {spec.year}",
        circuit_key=spec.circuit_key,
        event_format=spec.event_format,
        sessions=[n for n, _ in plan],
        race_date=spec.race_date,
    )
    sessions: dict[str, SessionSim] = {}
    for name, role in plan:
        wet = spec.wet_session == name
        red = spec.red_session == name
        if role == "race":
            stops = spec.stops or _default_stops(spec, drivers, run)
            override: dict[tuple[str, int], str] = {}
            for lap in range(2, 2 + spec.wet_race_laps):
                for d in drivers:
                    override[(d.code, lap)] = "INTERMEDIATE"
            for lap in range(2, 2 + spec.inter_laps):
                override[(drivers[0].code, lap)] = "INTERMEDIATE"
            laps = _sim_race_like(
                rng,
                spec,
                drivers,
                run,
                stops,
                start_s=RACE_START_S,
                role="race",
                neutral=True,
                compound_override=override,
            )
            n_for_window = run
        elif role == "sprint":
            laps = _sim_race_like(
                rng,
                spec,
                drivers,
                spec.sprint_laps,
                {},
                start_s=SPRINT_START_S,
                role="sprint",
                neutral=False,
                compound_override={},
            )
            n_for_window = spec.sprint_laps
        else:
            n = spec.session_laps if role == "practice" else max(4, spec.session_laps // 2)
            laps = _sim_run_session(rng, spec, drivers, n, role=role, wet=wet)
            n_for_window = n
        # leader timeline (first to complete each lap)
        lead_end = laps.groupby("lap")["end_s"].min().to_dict()
        lead_start = {
            lap: (lead_end[lap - 1] if lap > 1 else float(laps["start_s"].min()))
            for lap in lead_end
        }
        t_end = float(laps["end_s"].max())
        windows: list[tuple[float, float]] = []
        n_rain = (spec.rain_laps + spec.wet_race_laps) if role == "race" else 0
        if n_rain:
            hi = min(1 + n_rain, max(lead_end))
            windows.append((lead_start[2], lead_end[hi]))
        if wet:
            windows.append((0.0, t_end + 60.0))
        weather = _weather(rng, t_end, windows)
        track = _track_status_frame(
            spec,
            lead_start,
            lead_end,
            n_for_window,
            spec.red_flag and role == "race",
            role == "race",
        )
        if red:
            track = pd.DataFrame(
                [(0.0, "1", "AllClear"), (0.1 * t_end, "5", "Red")],
                columns=["time_s", "Status", "Message"],
            )
        first_start = float(laps["start_s"].min())
        status_rows = [(5.0, "Inactive"), (first_start, "Started")]
        if role == "race" and spec.red_flag:
            lap = max(2, n_for_window // 2)
            status_rows += [(lead_end[lap] + 1.0, "Aborted"), (lead_end[lap] + 600.0, "Started")]
        status_rows += [
            (t_end + 30.0, "Finished"),
            (t_end + 60.0, "Finalised"),
            (t_end + 60.0, "Ends"),
        ]
        sessions[name] = SessionSim(
            name=name,
            role=role,
            laps=laps,
            weather=weather,
            track_status=track,
            race_control=_race_control(spec, role, lead_start, lead_end, n_for_window),
            session_status=pd.DataFrame(status_rows, columns=["time_s", "Status"]),
            wet=wet,
            red=red,
        )
        if role == "race" and spec.telemetry:
            sessions[name].telemetry = _telemetry(rng, spec, drivers, laps)
    return World(spec, race, drivers, sessions, sched, at_start, run)


def _race_control(
    spec: Spec, role: str, lead_start: dict, lead_end: dict, n_laps: int
) -> pd.DataFrame:
    rows = [(5.0, 0, "Other", "GREEN LIGHT - PIT EXIT OPEN", None, None, None, None)]
    if role == "race":
        for laps, deployed, ended in (
            (spec.sc_laps, "SAFETY CAR DEPLOYED", "SAFETY CAR IN THIS LAP"),
            (spec.vsc_laps, "VIRTUAL SAFETY CAR DEPLOYED", "VIRTUAL SAFETY CAR ENDING"),
        ):
            laps = sorted(n for n in laps if n in lead_start)
            if laps:
                cat = "SafetyCar"
                rows.append(
                    (lead_start[laps[0]] + 1.0, laps[0], cat, deployed, None, "Track", None, None)
                )
                rows.append((lead_end[laps[-1]], laps[-1], cat, ended, None, "Track", None, None))
        if spec.red_flag:
            lap = max(2, n_laps // 2)
            rows.append((lead_end[lap] + 1.0, lap, "Flag", "RED FLAG", "RED", "Track", None, None))
        rows.append(
            (
                lead_end[min(3, max(lead_end))] - 5.0,
                min(3, max(lead_end)),
                "Flag",
                "YELLOW IN TRACK SECTOR 7",
                "YELLOW",
                "Sector",
                7,
                None,
            )
        )
    rows.sort(key=lambda r: r[0])
    return pd.DataFrame(
        rows,
        columns=[
            "time_s",
            "lap",
            "category",
            "message",
            "flag",
            "scope",
            "sector",
            "racing_number",
        ],
    )


def _shape(f, phase):
    return 1.0 + 0.45 * np.sin(4 * np.pi * f + phase) + 0.15 * np.sin(14 * np.pi * f)


def _telemetry(rng, spec: Spec, drivers: list[Driver], laps: pd.DataFrame) -> dict:
    """Per driver: a car-data table and a position table, with planted faults, plus clean versions.

    The clean versions are built here by a second, independent implementation of the rules: throttle
    104 becomes NaN, frozen spans and gap samples are absent, distance is integrated and rescaled
    to the official length, nothing is interpolated.
    """
    out: dict[str, dict] = {}
    n_laps = int(laps["lap"].max())
    finish = float(laps.loc[laps["lap"] == n_laps, "end_s"].min())  # the leader's chequered flag
    for d in drivers:
        dl = laps[laps.driver == d.code].sort_values("lap")
        starts, ends, times = (
            dl["start_s"].to_numpy(),
            dl["end_s"].to_numpy(),
            dl["lap_time_s"].to_numpy(),
        )
        lap_no = dl["lap"].to_numpy()
        phase = 0.3 * d.index
        # car data
        t = np.arange(starts[0] + 0.13, ends[-1], DT_CAR)
        li = np.minimum(np.searchsorted(ends, t, side="left"), len(ends) - 1)
        f = np.clip((t - starts[li]) / times[li], 0.0, 1.0)
        eps = 1.0 + rng.normal(0.0, 0.005, size=len(lap_no))
        v = 3.6 * TRACK_LENGTH_M / times[li] * _shape(f, phase) * eps[li] + rng.normal(
            0, 0.4, len(t)
        )
        gear = np.clip(np.floor(v / 45.0) + 1, 1, 8).astype(int)
        rpm = 5000.0 + 7000.0 * ((v % 45.0) / 45.0) + rng.normal(0, 8.0, len(t))
        thr = np.clip(
            55.0 + 60.0 * np.sin(4 * np.pi * f + phase + 1.2) + rng.normal(0, 1.0, len(t)),
            0.0,
            100.0,
        )
        brake = thr < 3.0
        drs = np.where((f > 0.6) & (f < 0.75), 12, 0)
        frozen = np.zeros(len(t), dtype=bool)
        drop = np.zeros(len(t), dtype=bool)
        thr104 = np.zeros(len(t), dtype=bool)
        plant_lap = min(3, int(lap_no.max()))
        ids = np.where(li == plant_lap - 1)[0]
        if len(ids) > 120:
            if spec.throttle_104:
                sel = ids[10 : 10 + spec.throttle_104]
                thr[sel] = 104.0
                thr104[sel] = True
            if spec.frozen_samples:
                sel = ids[40 : 40 + spec.frozen_samples]
                v[sel], rpm[sel], gear[sel] = 250.0, 11000.0, 7
                frozen[sel] = True
            for g in range(spec.gaps_over_1s):
                start = 70 + 12 * g
                drop[ids[start : start + 3]] = True
        car = pd.DataFrame(
            {
                "Date": [T0 + timedelta(seconds=float(x)) for x in t],
                "RPM": rpm,
                "Speed": v,
                "nGear": gear,
                "Throttle": thr,
                "Brake": brake,
                "DRS": drs.astype(int),
                "Source": "car",
                "Time": pd.to_timedelta(t - t[0], unit="s"),
                "SessionTime": pd.to_timedelta(t, unit="s"),
            }
        )[~drop].reset_index(drop=True)
        # clean car data
        keep = ~drop & ~frozen
        tk, lk, vk = t[keep], li[keep], v[keep]
        dt = np.diff(np.concatenate([[starts[0]], tk]))
        dt = np.where(np.concatenate([[True], lk[1:] != lk[:-1]]), tk - starts[lk], dt)
        step = vk / 3.6 * dt
        dist = np.zeros(len(tk))
        for k in np.unique(lk):
            m = lk == k
            cum = np.cumsum(step[m])
            dist[m] = cum * TRACK_LENGTH_M / cum[-1]
        zone = np.where(
            dist < ZONE_BOUNDS_M[0], "Z1", np.where(dist < ZONE_BOUNDS_M[1], "Z2", "Z3")
        )
        thr_clean = np.where(thr104[keep], np.nan, thr[keep])
        clean_car = pd.DataFrame(
            {
                "driver": d.code,
                "lap": lap_no[lk].astype(int),
                "t_lap_s": tk - starts[lk],
                "speed_kmh": vk,
                "rpm": rpm[keep],
                "gear": gear[keep],
                "throttle": thr_clean,
                "brake": brake[keep],
                "drs": drs[keep].astype(int),
                "distance_m": dist,
                "frozen": False,
                "zone": zone,
            }
        )
        # positions; a retired car (fewer laps than the race) stays where it stopped
        tp = np.arange(starts[0] + 0.21, ends[-1], DT_POS)
        retired = int(lap_no.max()) < n_laps
        if retired:
            tp = np.concatenate([tp, np.arange(ends[-1] + DT_POS / 2, finish + 30.0, DT_POS)])
        lp = np.minimum(np.searchsorted(ends, tp, side="left"), len(ends) - 1)
        fp = np.clip((tp - starts[lp]) / times[lp], 0.0, 1.0)
        tail = tp > ends[-1]
        fp[tail] = 1.0
        ang = 2 * np.pi * fp
        x = 700.0 * np.cos(ang) + 0.5 * d.index
        y = 420.0 * np.sin(ang) + 0.5 * d.index
        z = 4.0 * np.sin(ang)
        # a sample belongs to the lap that ends at or after it; after the last lap, the next one
        pos_lap = np.where(tail, lap_no[-1] + 1, lap_no[lp]).astype(int)
        pos = pd.DataFrame(
            {
                "Date": [T0 + timedelta(seconds=float(s)) for s in tp],
                "Status": "OnTrack",
                "X": x * 10.0,
                "Y": y * 10.0,
                "Z": z * 10.0,
                "Source": "pos",
                "Time": pd.to_timedelta(tp - tp[0], unit="s"),
                "SessionTime": pd.to_timedelta(tp, unit="s"),
            }
        )
        until = tp <= finish  # nothing after the last cut moment is ever visible: not kept
        clean_pos = pd.DataFrame(
            {
                "driver": d.code,
                "lap": pos_lap[until],
                "session_time_s": tp[until],
                "x_m": x[until],
                "y_m": y[until],
                "z_m": z[until],
            }
        )
        out[d.code] = {"car": car, "pos": pos, "clean_car": clean_car, "clean_pos": clean_pos}
    return out


# --------------------------------------------------------------------------------------------
# Raw (FastF1-shaped) rendering


def _td(seconds) -> pd.Series:
    sec = pd.Series(seconds, dtype="float64")
    return pd.to_timedelta(sec.fillna(0.0), unit="s").where(sec.notna(), pd.NaT)


def _raw_laps(world: World, sim: SessionSim, rng) -> pd.DataFrame:
    L = sim.laps.copy()
    spec = world.spec
    nat = pd.Series(pd.NaT, index=L.index, dtype="timedelta64[ns]")
    lap1 = L["lap"] == 1
    race_like = sim.role in ("race", "sprint")
    s1 = _td(L["s1_s"]).where(~(lap1 & race_like), pd.NaT)
    s1_end = _td(L["start_s"] + L["s1_s"]).where(~(lap1 & race_like), pd.NaT)
    df = pd.DataFrame(
        {
            "Time": _td(L["end_s"]),
            "Driver": L["driver"],
            "DriverNumber": L["number"],
            "LapTime": _td(L["lap_time_s"]),
            "LapNumber": L["lap"].astype(float),
            "Stint": L["stint"].astype(float),
            "PitOutTime": _td(L["pit_out_s"]) if L["pit_out"].any() else nat,
            "PitInTime": _td(L["pit_in_s"]) if L["pit_in"].any() else nat,
            "Sector1Time": s1,
            "Sector2Time": _td(L["s2_s"]),
            "Sector3Time": _td(L["s3_s"]),
            "Sector1SessionTime": s1_end,
            "Sector2SessionTime": _td(L["start_s"] + L["s1_s"] + L["s2_s"]),
            "Sector3SessionTime": _td(L["end_s"]),
            "SpeedI1": L["speed_i1"],
            "SpeedI2": L["speed_i2"],
            "SpeedFL": L["speed_fl"],
            "SpeedST": L["speed_st"],
            "IsPersonalBest": False,
            "Compound": L["compound"],
            "TyreLife": L["tyre_age"],
            "FreshTyre": L["fresh_tyre"].astype(bool),
            "Team": L["team"],
            "LapStartTime": _td(L["start_s"]),
            "LapStartDate": pd.Series([T0 + timedelta(seconds=float(s)) for s in L["start_s"]]),
            "TrackStatus": L["track_status"],
            "Position": L["position"],
            "Deleted": False,
            "DeletedReason": "",
            "FastF1Generated": False,
            "IsAccurate": L["is_accurate"].astype(bool),
        }
    )
    if sim.role == "race" and spec.missing_laps_pct > 0:
        n = int(round(len(df) * spec.missing_laps_pct / 100.0))
        sel = rng.choice(len(df), size=n, replace=False)
        for col in ("LapTime", "Sector1Time", "Sector2Time", "Sector3Time"):
            df.loc[sel, col] = pd.NaT
        df.loc[sel, "IsAccurate"] = False
    df["PitOutTime"] = df["PitOutTime"].where(L["pit_out"].to_numpy(), pd.NaT)
    df["PitInTime"] = df["PitInTime"].where(L["pit_in"].to_numpy(), pd.NaT)
    return df


GENERATED_LAP_S = 150.0  # FastF1's assumed length of the lap it invents for a car that stopped


def _appended(laps: pd.DataFrame, row: dict) -> pd.DataFrame:
    """`laps` with one more row on a new index label; columns not in `row` are empty."""
    full = {}
    for col, dtype in laps.dtypes.items():
        if col in row:
            full[col] = row[col]
        elif pd.api.types.is_bool_dtype(dtype):
            full[col] = False
        elif pd.api.types.is_float_dtype(dtype):
            full[col] = np.nan
        elif pd.api.types.is_timedelta64_dtype(dtype) or pd.api.types.is_datetime64_any_dtype(
            dtype
        ):
            full[col] = pd.NaT
        else:
            full[col] = None
    index = [int(laps.index.max()) + 1]
    new = pd.DataFrame({c: pd.Series([full[c]], index=index, dtype=laps[c].dtype) for c in full})
    out = pd.concat([laps, new])
    return out.sort_values(["Driver", "LapNumber"], kind="stable")


def with_generated_retired_lap(laps: pd.DataFrame, driver: str) -> pd.DataFrame:
    """`laps` plus the row FastF1's `_fix_missing_laps_retired_on_track` invents for `driver`.

    FastF1 adds it for a car that stops on the track and never completes another lap, but only when
    a later "Finished" session status exists: so the row exists because of what happened after the
    car stopped. Shaped as FastF1 builds it: the next lap number, `FastF1Generated` True, no lap
    time, started at the car's last lap end and ending 150 s after the last time the car was heard
    from, the last lap's tyre information carried over (tyre life plus one) and no position.
    """
    mine = laps[laps["Driver"] == driver].sort_values("LapNumber")
    last = mine.iloc[-1]
    ref = last["Time"] if pd.notna(last["Time"]) else last["LapStartTime"]
    start = last["Time"]
    row = last.to_dict()
    row.update(
        {
            "LapNumber": float(last["LapNumber"]) + 1.0,
            "LapStartTime": start,
            "LapStartDate": T0 + start.to_pytimedelta() if pd.notna(start) else pd.NaT,
            "Time": ref + pd.Timedelta(seconds=GENERATED_LAP_S),
            "TyreLife": last["TyreLife"] + 1.0,
            "TrackStatus": "1",
            "Position": np.nan,
            "FastF1Generated": True,
            "IsAccurate": False,
            "IsPersonalBest": False,
            "PitInTime": pd.NaT,
            "PitOutTime": pd.NaT,
        }
    )
    for col in (
        "LapTime",
        "Sector1Time",
        "Sector2Time",
        "Sector3Time",
        "Sector1SessionTime",
        "Sector2SessionTime",
        "Sector3SessionTime",
    ):
        row[col] = pd.NaT
    for col in ("SpeedI1", "SpeedI2", "SpeedFL", "SpeedST"):
        row[col] = np.nan
    return _appended(laps, row)


def with_generated_first_lap(
    laps: pd.DataFrame, driver: str, number: str, team: str, at_s: float, compound: str = "MEDIUM"
) -> pd.DataFrame:
    """`laps` plus the lap 1 FastF1 invents for a car with no timing laps at all (a car that crashed
    on the first lap): lap number 1, `Time` the earliest time of the session's timing data, no lap
    time, stint 0, the first tyre of the timing app, `FastF1Generated` True. `at_s` is that time."""
    assert not (laps["Driver"] == driver).any(), "the car must have no timing laps"
    row = {
        "Driver": driver,
        "DriverNumber": number,
        "Team": team,
        "LapNumber": 1.0,
        "Stint": 0.0,
        "Time": pd.Timedelta(seconds=at_s),
        "Compound": compound,
        "TyreLife": 1.0,
        "FreshTyre": True,
        "TrackStatus": "1",
        "Deleted": False,
        "DeletedReason": "",
        "FastF1Generated": True,
        "IsAccurate": False,
        "IsPersonalBest": False,
    }
    return _appended(laps, row)


def _raw_timing_app(laps: pd.DataFrame, total: int | None) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "LapNumber": laps["LapNumber"],
            "Driver": laps["DriverNumber"],
            "LapTime": laps["LapTime"],
            "Stint": laps["Stint"],
            "TotalLaps": total,
            "Compound": laps["Compound"],
            "New": True,
            "TyresNotChanged": 0.0,
            "Time": laps["Time"],
            "LapFlags": 0.0,
            "LapCountTime": None,
            "StartLaps": laps["TyreLife"] - 1,
            "Outlap": None,
        }
    )


def _raw_weather(w: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Time": pd.to_timedelta(w["time_s"], unit="s"),
            "AirTemp": w["air_temp_c"],
            "Humidity": w["humidity"],
            "Pressure": w["pressure"],
            "Rainfall": w["rainfall"].astype(bool),
            "TrackTemp": w["track_temp_c"],
            "WindDirection": w["wind_direction"].astype(int),
            "WindSpeed": w["wind_speed"],
        }
    )


def _raw_race_control(rc: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Time": [T0 + timedelta(seconds=float(s)) for s in rc["time_s"]],
            "Category": rc["category"],
            "Message": rc["message"],
            "Status": None,
            "Flag": rc["flag"],
            "Scope": rc["scope"],
            "Sector": rc["sector"],
            "RacingNumber": rc["racing_number"],
            "Lap": rc["lap"],
        }
    )


def _driver_info(world: World, sim: SessionSim) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "DriverNumber": [d.number for d in world.drivers],
            "Abbreviation": [d.code for d in world.drivers],
            "TeamName": [d.team for d in world.drivers],
        }
    )


def synthetic_frames(**opts) -> dict[str, dict]:
    """The `frames` argument of parc.data.ingest.to_raw: frames[session_name] is a dict with keys
    laps, timing_app, race_control, track_status, weather, session_status, driver_info, car_data,
    position_data (both keyed by car number, as FastF1 does), total_laps_at_start, scheduled_laps,
    circuit_info, misaligned."""
    return _frames(build_world(**opts))


def _frames(world: World) -> dict[str, dict]:
    rng = np.random.default_rng(world.spec.seed + 1)
    by_code = {d.code: d.number for d in world.drivers}
    frames: dict[str, dict] = {}
    for name, sim in world.sessions.items():
        laps = _raw_laps(world, sim, rng)
        is_race = sim.role == "race"
        misaligned: dict[str, int] = {}
        if is_race and world.spec.misaligned_pct > 0:
            n = int(round(len(laps) * world.spec.misaligned_pct / 100.0))
            for d in world.drivers:
                if n <= 0:
                    break
                k = min(n, int(world.run))
                misaligned[d.code] = k
                n -= k
        frames[name] = {
            "laps": laps,
            "timing_app": _raw_timing_app(laps, world.at_start if is_race else None),
            "race_control": _raw_race_control(sim.race_control),
            "track_status": pd.DataFrame(
                {
                    "Time": pd.to_timedelta(sim.track_status["time_s"], unit="s"),
                    "Status": sim.track_status["Status"],
                    "Message": sim.track_status["Message"],
                }
            ),
            "weather": _raw_weather(sim.weather),
            "session_status": pd.DataFrame(
                {
                    "Time": pd.to_timedelta(sim.session_status["time_s"], unit="s"),
                    "Status": sim.session_status["Status"],
                }
            ),
            "driver_info": _driver_info(world, sim),
            "car_data": {by_code[c]: v["car"] for c, v in (sim.telemetry or {}).items()},
            "position_data": {by_code[c]: v["pos"] for c, v in (sim.telemetry or {}).items()},
            "total_laps_at_start": world.at_start if is_race else None,
            "scheduled_laps": world.scheduled if is_race else None,
            "circuit_info": (
                {
                    "corners": pd.DataFrame(
                        {
                            "X": [0.0],
                            "Y": [0.0],
                            "Number": [1],
                            "Letter": [""],
                            "Angle": [0.0],
                            "Distance": [100.0],
                        }
                    ),
                    "rotation": 0.0,
                }
                if is_race
                else None
            ),
            "misaligned": misaligned,
        }
    return frames


def synthetic_race_config(**opts) -> RaceConfig:
    return build_world(**{**opts, "telemetry": False}).race


def synthetic_weekend(**opts) -> RawWeekend:
    """A RawWeekend built directly (not through to_raw), car and position data keyed by driver code.

    Options: see `Spec`. The ones the plan's tests use: wet_race_laps, red_flag, laps_run,
    laps_at_start, laps_scheduled, missing_laps_pct, rain_laps, inter_laps, wet_session,
    event_format, n_teams, drivers_per_team, throttle_104, frozen_samples, gaps_over_1s.
    """
    world = build_world(**opts)
    frames = _frames(world)
    numbers = {d.number: d.code for d in world.drivers}
    sessions: dict[str, RawSession] = {}
    for name, sim in world.sessions.items():
        fr = frames[name]
        is_race = sim.role == "race"
        sessions[name] = RawSession(
            name=name,
            role=sim.role,
            laps=fr["laps"],
            timing_app=fr["timing_app"],
            race_control=fr["race_control"],
            track_status=fr["track_status"],
            weather=fr["weather"],
            session_status=fr["session_status"],
            driver_info=fr["driver_info"],
            car_data={numbers[n]: v for n, v in fr["car_data"].items()} if is_race else {},
            position_data={numbers[n]: v for n, v in fr["position_data"].items()}
            if is_race
            else {},
            total_laps_at_start=fr["total_laps_at_start"],
            scheduled_laps=fr["scheduled_laps"],
            circuit_info=fr["circuit_info"],
            misaligned=fr["misaligned"],
        )
    return RawWeekend(config=world.race, sessions=sessions)


def frozen_car_data(n_samples: int = 40, frozen_at: int = 10, frozen_len: int = 5) -> pd.DataFrame:
    """One lap of raw car data (FastF1 columns) with a frozen run at 250 km/h planted in it."""
    t = np.arange(n_samples) * DT_CAR
    v = 150.0 + 40.0 * np.sin(t / 3.0)
    rpm = 9000.0 + 80.0 * t
    sel = slice(frozen_at, frozen_at + frozen_len)
    v[sel], rpm[sel] = 250.0, 11000.0
    return pd.DataFrame(
        {
            "Date": [T0 + timedelta(seconds=float(s)) for s in t],
            "RPM": rpm,
            "Speed": v,
            "nGear": 6,
            "Throttle": 80.0,
            "Brake": False,
            "DRS": 0,
            "Source": "car",
            "Time": pd.to_timedelta(t, unit="s"),
            "SessionTime": pd.to_timedelta(t, unit="s"),
        }
    )


# --------------------------------------------------------------------------------------------
# Clean-table rendering


@dataclass
class SyntheticRace:
    root: Path
    race_id: str
    total_laps: int
    race: RaceConfig
    circuit: CircuitConfig
    circuits: dict
    drivers: list[str]
    team_of: dict[str, str]
    laps: pd.DataFrame
    last_lap: dict[str, int]
    sessions: list[str]
    retired_at: dict[str, float] = field(default_factory=dict)  # driver -> session time it stopped

    def leader_lap_end_s(self, lap: int) -> float:
        """Session time at which the first car completes `lap`."""
        return float(self.laps[self.laps.lap == lap].lap_end_s.min())

    def cut_moment_s(self, lap: int) -> float | None:
        """The cut moment: when the leader completes `lap`; None at cut 0 (before the start)."""
        return None if lap == 0 else self.leader_lap_end_s(lap)

    def visible_laps(self, lap: int) -> pd.DataFrame:
        """The lap rows that ended at or before the cut moment of `lap`."""
        t = self.cut_moment_s(lap)
        return self.laps.iloc[0:0] if t is None else self.laps[self.laps.lap_end_s <= t]

    def running_at(self, lap: int) -> set[str]:
        """Cars still running at the cut moment of `lap`: every car that has not retired before it
        (a retired car stops at the end of its last lap). A car that retires after the cut moment
        is running at the cut, even when its lap `lap` row is not yet visible."""
        t = self.cut_moment_s(lap)
        if t is None:
            return set(self.drivers)
        return {d for d in self.drivers if self.retired_at.get(d, np.inf) >= t}

    def pit_laps(self) -> dict[str, list[int]]:
        pits = self.laps[self.laps.pit_in]
        return {d: sorted(g.lap.tolist()) for d, g in pits.groupby("driver")}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def finalise_manifest(root: Path, race_id: str) -> None:
    """(Re)write manifest.json for every other file in `root`."""
    files = {
        p.name: _sha256(p)
        for p in sorted(Path(root).iterdir())
        if p.is_file() and p.name != "manifest.json"
    }
    laps_path = Path(root) / "laps.parquet"
    total_laps = (
        int(pd.read_parquet(laps_path, columns=["lap"])["lap"].max()) if laps_path.exists() else 0
    )
    (Path(root) / "manifest.json").write_text(
        json.dumps(
            {"race_id": race_id, "origin": "synthetic", "total_laps": total_laps, "files": files},
            indent=2,
        ),
        encoding="utf-8",
    )


def _clean_laps(sim: SessionSim, with_end: bool) -> pd.DataFrame:
    L = sim.laps
    df = pd.DataFrame(
        {
            "driver": L["driver"],
            "lap": L["lap"].astype(int),
            "lap_time_s": L["lap_time_s"],
            "s1_s": L["s1_s"],
            "s2_s": L["s2_s"],
            "s3_s": L["s3_s"],
            "speed_i1": L["speed_i1"],
            "speed_i2": L["speed_i2"],
            "speed_fl": L["speed_fl"],
            "speed_st": L["speed_st"],
            "compound": L["compound"],
            "tyre_age": L["tyre_age"],
            "fresh_tyre": L["fresh_tyre"].astype(bool),
            "stint": L["stint"].astype(int),
            "pit_in": L["pit_in"].astype(bool),
            "pit_out": L["pit_out"].astype(bool),
            "pit_lane_s": L["pit_lane_s"],
            "position": L["position"],
            "gap_ahead_s": L["gap_ahead_s"],
            "gap_leader_s": L["gap_leader_s"],
            "track_status": L["track_status"],
            "is_accurate": L["is_accurate"].astype(bool),
        }
    )
    if sim.role in ("race", "sprint"):
        df.loc[df["lap"] == 1, "s1_s"] = np.nan
    if with_end:
        df["lap_end_s"] = L["end_s"].to_numpy()
    return df


def _results(world: World) -> pd.DataFrame:
    L = world.race_sim.laps
    last = L.sort_values("lap").groupby("driver").tail(1).set_index("driver")
    leader_laps = int(L["lap"].max())
    order = last.assign(done=last["lap"]).sort_values(["done", "end_s"], ascending=[False, True])
    win_end = float(order.iloc[0]["end_s"])
    rows = []
    for pos, (code, r) in enumerate(order.iterrows(), start=1):
        retired = r["lap"] < leader_laps - 1 or (
            r["lap"] < leader_laps and code in world.spec.retirements
        )
        status = (
            "Retired"
            if retired
            else ("Finished" if r["lap"] == leader_laps else f"+{leader_laps - int(r['lap'])} Lap")
        )
        rows.append(
            {
                "driver": code,
                "team": r["team"],
                "position": pos,
                "laps": int(r["lap"]),
                "gap_s": float(_ms(r["end_s"] - win_end)) if r["lap"] == leader_laps else np.nan,
                "finish_time_s": float(r["end_s"]),
                "status": status,
                # FIA: at least 90 percent of the winner's laps, rounded down (integers, no float)
                "classified": int(r["lap"]) >= (9 * leader_laps) // 10,
            }
        )
    return pd.DataFrame(rows)


def synthetic_race(root: Path | None = None, *, tables: str = "all", **opts) -> SyntheticRace:
    """Write a clean-tables directory for one synthetic race and return it.

    `tables="all"` writes every table of PLAN_TRACK_A.md Task A1 "Clean" except features.parquet
    (which only `parc.features.feature_view` can make; the conftest fixture adds it) plus
    eligibility.json, manifest.json and meta.json. `tables="laps"` writes only laps.parquet and the
    three json files: enough for history tests.
    Default for the race: one car retires at 60 percent of the distance, a safety car runs at 55
    percent (two laps) and a virtual safety car at 80 percent (one lap).
    """
    root = Path(tempfile.mkdtemp(prefix="synthetic_race_")) if root is None else Path(root)
    root.mkdir(parents=True, exist_ok=True)
    spec_probe = Spec(**opts)
    _, _, run = spec_probe.resolved()
    if "retirements" not in opts:
        last_driver = _drivers(spec_probe)[-1].code
        opts = {**opts, "retirements": {last_driver: max(2, int(run * 0.6))}}
    if "sc_laps" not in opts and "vsc_laps" not in opts and run >= 10:
        sc = max(3, int(run * 0.55))
        opts = {**opts, "sc_laps": (sc, sc + 1), "vsc_laps": (max(sc + 3, int(run * 0.8)),)}
    world = build_world(**opts)
    rsim = world.race_sim
    cfg = world.race
    circuits = FIXTURE_CIRCUITS
    entry = circuits[cfg.circuit_key]
    layout = next(
        lay
        for lay in entry["layouts"]
        if lay["from"] <= cfg.year and (lay["to"] is None or cfg.year <= lay["to"])
    )
    circuit = CircuitConfig(
        circuit_key=cfg.circuit_key,
        name=entry["name"],
        layout_id=f"{cfg.circuit_key}@{layout['from']}",
        official_length_m=layout["official_length_m"],
        sector_bounds_m=layout.get("sector_bounds_m"),
        zones=layout.get("zones"),
    )

    def write(name: str, df: pd.DataFrame) -> None:
        df.to_parquet(root / f"{name}.parquet", index=False)

    write("laps", _clean_laps(rsim, with_end=True))
    if tables == "all":
        weekend = []
        for name, sim in world.sessions.items():
            if sim.role == "race" or sim.wet or sim.red:
                continue
            part = _clean_laps(sim, with_end=True)
            part.insert(len(part.columns), "session", name)
            part.insert(len(part.columns), "role", sim.role)
            # track temperature at lap end: the last weather sample at or before the lap end
            wt = sim.weather["time_s"].to_numpy()
            idx = np.searchsorted(wt, part["lap_end_s"].to_numpy(), side="right") - 1
            part["track_temp_c"] = np.where(
                idx >= 0, sim.weather["track_temp_c"].to_numpy()[np.maximum(idx, 0)], np.nan
            )
            weekend.append(part)
        write("weekend_laps", pd.concat(weekend, ignore_index=True))
        rc = rsim.race_control.copy()
        rc["racing_number"] = rc["racing_number"].astype("object")
        write("race_control", rc)
        wx = []
        for name, sim in world.sessions.items():
            w = sim.weather.copy()
            w.insert(0, "session", name)
            w.insert(1, "role", sim.role)
            if sim.role == "race":
                ends = sorted(rsim.laps.groupby("lap")["end_s"].min().items())
                bounds = np.array([e for _, e in ends])
                w.insert(3, "lap", np.searchsorted(bounds, w["time_s"].to_numpy(), side="left") + 1)
                w["lap"] = np.where(w["time_s"] < RACE_START_S, 0, w["lap"].clip(upper=len(bounds)))
            else:
                w.insert(3, "lap", 0)
            wx.append(w)
        write("weather", pd.concat(wx, ignore_index=True))
        write("results", _results(world))
        write(
            "zones",
            pd.DataFrame(
                [
                    {
                        "zone": z["name"],
                        "start_m": z["start_m"],
                        "end_m": z["end_m"],
                        "source": "config",
                    }
                    for z in circuit.zones
                ]
            ),
        )
        if rsim.telemetry:
            write(
                "car_data_clean",
                pd.concat([v["clean_car"] for v in rsim.telemetry.values()], ignore_index=True),
            )
            write(
                "positions",
                pd.concat([v["clean_pos"] for v in rsim.telemetry.values()], ignore_index=True),
            )
            leader = rsim.laps[(rsim.laps.lap == 1) & (rsim.laps.position == 1)].driver.iloc[0]
            lap1 = rsim.telemetry[leader]["clean_pos"]
            lap1 = lap1[lap1.lap == 1]
            write("track_outline", lap1[["x_m", "y_m", "z_m"]].reset_index(drop=True))
    excluded = {
        n: ("wet" if s.wet else "red_flagged") for n, s in world.sessions.items() if s.wet or s.red
    }
    (root / "eligibility.json").write_text(
        json.dumps(
            {
                "race": "ok",
                "reasons": [],
                "sessions": {n: ("excluded" if n in excluded else "ok") for n in cfg.sessions},
                "session_reasons": excluded,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / "meta.json").write_text(json.dumps(meta_for(cfg, circuit), indent=2), encoding="utf-8")
    finalise_manifest(root, cfg.race_id)
    last = rsim.laps.groupby("driver")["lap"].max().to_dict()
    run_laps = int(rsim.laps["lap"].max())
    stopped = {
        d: float(rsim.laps[(rsim.laps.driver == d) & (rsim.laps.lap == n)].end_s.iloc[0])
        for d, n in last.items()
        if n < run_laps
    }
    return SyntheticRace(
        root=root,
        race_id=cfg.race_id,
        total_laps=world.run,
        race=cfg,
        circuit=circuit,
        circuits=circuits,
        drivers=[d.code for d in world.drivers],
        team_of={d.code: d.team for d in world.drivers},
        laps=_clean_laps(rsim, with_end=True),
        last_lap={k: int(v) for k, v in last.items()},
        sessions=list(cfg.sessions),
        retired_at=stopped,
    )


def meta_for(race: RaceConfig, circuit: CircuitConfig) -> dict:
    """meta.json: {race_id, race_date (ISO), circuit_key, layout_id}."""
    return {
        "race_id": race.race_id,
        "race_date": race.race_date.isoformat(),
        "circuit_key": race.circuit_key,
        "layout_id": circuit.layout_id,
    }


# --------------------------------------------------------------------------------------------
# History fixtures: small clean directories, laps only. Lap times follow the race generator's stop
# rule (IN_LAP_EXTRA_S, OUT_LAP_EXTRA_S) on a constant pace, so a green stop's true loss is
# pit_lane_s + IN_LAP_EXTRA_S + OUT_LAP_EXTRA_S.


def _history_root(parent: Path, entries: list[tuple]) -> Path:
    """entries: (circuit_key, year, layout_id, race_date[, race_id]). One subfolder per race_id,
    which defaults to <year>_<circuit_key>."""
    parent.mkdir(parents=True, exist_ok=True)
    for i, (key, year, layout_id, rdate, *rest) in enumerate(entries):
        race_id = rest[0] if rest else f"{year}_{key}"
        sub = parent / race_id
        sub.mkdir(parents=True, exist_ok=True)
        rng = np.random.default_rng(year)
        lap_rng = np.random.default_rng(
            year + 1000
        )  # lap noise; keeps the pit-lane draws as before
        rows = []
        for d, drv in enumerate(("D01", "D02", "D03", "D04")):
            base, end, lane = 80.0 + 0.2 * d, 2.5 * d, np.nan
            for lap in range(1, 13):
                pit = lap == 4 + d
                out = lap == 5 + d
                sc = lap in (6, 7) and i % 2 == 0  # neutralisations in some seasons only
                t = base * 1.35 if sc else base + lap_rng.normal(0, 0.05)
                t += 4.0 if lap == 1 else 0.0
                if pit:
                    lane = float(_ms(20.0 + (year - 2020) + rng.normal(0, 0.2)))
                    t += IN_LAP_EXTRA_S
                if out:
                    t += lane + OUT_LAP_EXTRA_S
                t = float(_ms(t))
                end = float(_ms(end + t))
                rows.append(
                    {
                        "driver": drv,
                        "lap": lap,
                        "lap_time_s": t,
                        "lap_end_s": end,
                        "compound": "MEDIUM",
                        "pit_in": pit,
                        "pit_out": out,
                        "pit_lane_s": lane if pit else np.nan,
                        "track_status": "4" if sc else "1",
                    }
                )
        laps = pd.DataFrame(rows)
        laps["position"] = laps.groupby("lap")["lap_end_s"].rank(method="first")
        laps.to_parquet(sub / "laps.parquet", index=False)
        (sub / "eligibility.json").write_text(
            json.dumps({"race": "ok", "reasons": [], "sessions": {}, "session_reasons": {}}),
            encoding="utf-8",
        )
        (sub / "meta.json").write_text(
            json.dumps(
                {
                    "race_id": race_id,
                    "race_date": rdate.isoformat(),
                    "circuit_key": key,
                    "layout_id": layout_id,
                }
            ),
            encoding="utf-8",
        )
        finalise_manifest(sub, race_id)
    return parent


def history_three_seasons(parent: Path) -> Path:
    """The same circuit and layout in 2022, 2023 and 2024 (ids 2022_monza, 2023_monza, 2024_monza)."""
    return _history_root(
        parent,
        [
            ("monza", 2022, "monza@2022", date(2022, 9, 11)),
            ("monza", 2023, "monza@2022", date(2023, 9, 3)),
            ("monza", 2024, "monza@2022", date(2024, 9, 1)),
        ],
    )


def history_layout_change(parent: Path) -> Path:
    """The same circuit in 2022 (old layout) and 2023 (new layout): ids 2022_layout_fixture, 2023_layout_fixture."""
    return _history_root(
        parent,
        [
            ("layout_fixture", 2022, "layout_fixture@2022", date(2022, 6, 5)),
            ("layout_fixture", 2023, "layout_fixture@2023", date(2023, 6, 4)),
        ],
    )


FIXTURE_RACES: dict[str, RaceConfig] = {
    f"{y}_layout_fixture": RaceConfig(
        race_id=f"{y}_layout_fixture",
        year=y,
        round=1,
        event_name=f"Layout Fixture {y}",
        circuit_key="layout_fixture",
        event_format="conventional",
        sessions=[n for n, _ in SESSION_PLANS["conventional"]],
        race_date=date(y, 6, 5),
    )
    for y in (2022, 2023)
}


def race_cfg(race_id: str) -> RaceConfig:
    """A RaceConfig by id: the committed config/races files first, then the fixture ones."""
    if race_id in FIXTURE_RACES:
        return FIXTURE_RACES[race_id]
    from parc.data.sessions import load_race_configs

    return load_race_configs(REPO / "config" / "races")[race_id]


# --------------------------------------------------------------------------------------------
# Scrambling


def scramble_after(root: Path, lap: int, out: Path, seed: int) -> Path:
    """Copy the clean directory `root` to `out` and permute every race row that happened after the
    cut moment of `lap`: the session time at which the leader completed lap `lap` (cut 0: before
    the start, so every race row).

    "After" is by time, the store's rule: a lap row (or a features row) whose `lap_end_s` is later,
    a position sample whose `session_time_s` is later, a race-control or weather row whose `time_s`
    is later, and a car-data or quality row whose driver lap ended later. A rival's lap-`lap` row
    that ended after the leader's is therefore scrambled, and so is its car data. Within each table
    the future rows swap their values column by column, so any row read past the cut differs from
    the original; the time columns are swapped among future rows only, so they stay after the cut.
    The driver and lap of a car-data or quality row are kept, so it stays a row of a lap that ended
    after the cut. Rows before the cut, weekend rows (role != race) and the json files are not
    touched. Results are permuted when the race is unfinished at `lap`, the track outline when
    `lap` is 0. Returns `out`.
    """
    root, out = Path(root), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root, out, dirs_exist_ok=True)
    rng = np.random.default_rng(seed)
    laps = pd.read_parquet(root / "laps.parquet")
    total = int(laps["lap"].max())
    t_cut = None if lap == 0 else float(laps.loc[laps["lap"] == lap, "lap_end_s"].min())

    def before(times: pd.Series) -> pd.Series:
        if t_cut is None:
            return pd.Series(False, index=times.index)
        return times.le(t_cut).fillna(False)

    shown = laps[before(laps["lap_end_s"])]
    shown_keys = set(zip(shown["driver"], shown["lap"].astype(int), strict=True))
    for path in sorted(out.glob("*.parquet")):
        df = pd.read_parquet(path)
        if "role" in df.columns:
            is_race = df["role"].eq("race")
        elif "session" in df.columns:
            is_race = df["session"].eq("Race")
        else:
            is_race = pd.Series(True, index=df.index)
        fixed: list[str] = []
        if path.stem == "results":
            future = is_race & (lap < total)
        elif path.stem == "track_outline":
            future = is_race & (lap < 1)
        elif "lap_end_s" in df.columns:
            future = is_race & ~before(df["lap_end_s"])
        elif "session_time_s" in df.columns:
            future = is_race & ~before(df["session_time_s"])
        elif "time_s" in df.columns:
            future = is_race & ~before(df["time_s"])
        elif {"driver", "lap"} <= set(df.columns):
            keys = zip(df["driver"], df["lap"].astype(int), strict=True)
            future = is_race & ~pd.Series([k in shown_keys for k in keys], index=df.index)
            fixed = ["driver", "lap"]
        else:
            continue
        idx = np.flatnonzero(future.to_numpy())
        if len(idx) < 2:
            continue
        for col in df.columns:
            if col in fixed:
                continue
            vals = df[col].to_numpy(copy=True)
            vals[idx] = vals[rng.permutation(idx)]
            df[col] = pd.Series(vals, index=df.index).astype(df[col].dtype)
        df.to_parquet(path, index=False)
    return out


def circuits_yaml_text() -> str:
    """The fixture circuits as config/circuits.yaml text, for tests that load a file."""
    return yaml.safe_dump({"circuits": FIXTURE_CIRCUITS}, sort_keys=False)


# --------------------------------------------------------------------------------------------
# Strategy fixtures (Task A2): a small clean root of conventional races on the fixture circuit.
#
# The ids and driver codes are fixture names only. Every race here is on the one fixture circuit
# and its one layout, so an id such as "2024_monza" tells the engine nothing: circuit and layout
# come from meta.json, as they do for real races. The races in one clean root share a race date, so
# none of them is "earlier" than another and none enters another's circuit history. The earlier
# races (2022 and 2023) are written on request by `write_earlier_strategy_races`.

STRATEGY_REAL_LIKE_DRIVERS = ("PIA", "LEC", "NOR")
STRATEGY_TOY_DRIVERS = ("AAA", "BBB", "CCC")
STRATEGY_RACE_DATE = date(2024, 9, 1)

_STRATEGY_BASE = {
    "year": 2024,
    "circuit_key": "fixture",
    "race_date": STRATEGY_RACE_DATE,
    "n_teams": 3,
    "drivers_per_team": 1,
    "telemetry": False,
    "retirements": {},
    "sc_laps": (),
    "vsc_laps": (),
}

# race_id -> (synthetic race options, refusal code written to eligibility.json or None)
STRATEGY_RACES: dict[str, tuple[dict, str | None]] = {
    # 53 laps, two stops each, a two-lap safety car; the first stop is lap 15 or later
    "2024_monza": (
        {
            "laps_scheduled": 53,
            "driver_codes": STRATEGY_REAL_LIKE_DRIVERS,
            "stops": {"PIA": [19, 40], "LEC": [15, 36], "NOR": [22, 41]},
            "sc_laps": (28, 29),
        },
        None,
    ),
    # 12 laps, 3 cars, one stop each
    "2024_small_fixture": (
        {
            "laps_scheduled": 12,
            "driver_codes": STRATEGY_TOY_DRIVERS,
            "stops": {"AAA": [5], "BBB": [6], "CCC": [4]},
        },
        None,
    ),
    # 36 laps, two stops each: long enough for a 20-lap stint limit to bite
    "2024_toy_rules": (
        {
            "laps_scheduled": 36,
            "driver_codes": STRATEGY_TOY_DRIVERS,
            "stops": {"AAA": [10, 24], "BBB": [12, 26], "CCC": [9, 25]},
        },
        None,
    ),
    # refused races: the verdicts are the ones `parc.data.eligibility` gives these weekends
    "2024_wet_fixture": (
        {"laps_scheduled": 12, "driver_codes": STRATEGY_TOY_DRIVERS, "wet_race_laps": 3},
        "UNSUPPORTED_RACE_CONDITION",
    ),
    "2024_red_fixture": (
        {"laps_scheduled": 12, "driver_codes": STRATEGY_TOY_DRIVERS, "red_flag": True},
        "UNSUPPORTED_RACE_CONDITION",
    ),
    "2024_thin_fixture": (
        {"laps_scheduled": 12, "driver_codes": STRATEGY_TOY_DRIVERS, "missing_laps_pct": 30.0},
        "INSUFFICIENT_DATA",
    ),
}


def strategy_options(race_id: str) -> dict:
    """The full options of one strategy fixture race (usable with synthetic_weekend too)."""
    opts, _ = STRATEGY_RACES[race_id]
    return {**_STRATEGY_BASE, **opts, "race_id": race_id}


def write_strategy_race(parent: Path, race_id: str) -> SyntheticRace:
    """Write one strategy fixture race as `parent / race_id`. A refused race gets its refusal code
    in eligibility.json (and a new manifest), as the pipeline would have written it."""
    _, code = STRATEGY_RACES[race_id]
    race = synthetic_race(Path(parent) / race_id, **strategy_options(race_id))
    if code is not None:
        (race.root / "eligibility.json").write_text(
            json.dumps(
                {
                    "race": code,
                    "reasons": [f"fixture: {code}"],
                    "sessions": {},
                    "session_reasons": {},
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        finalise_manifest(race.root, race.race_id)
    return race


def write_earlier_strategy_races(parent: Path) -> Path:
    """2022_monza and 2023_monza (laps only) on the same circuit and layout as the strategy
    fixture races, dated before them: the circuit history of `2024_monza`. Pit-lane times of
    about 22 and 23 s, against about 20 s in the 2024 race; stop losses (pit-lane time plus
    IN_LAP_EXTRA_S + OUT_LAP_EXTRA_S) of about 24 and 25 s, against about 22 s. In 2022 laps 6 and
    7 are under the safety car, so only D01's stop (in-lap 4, out-lap 5) is green there."""
    entries = [
        ("fixture", 2022, "fixture@2022", date(2022, 9, 11), "2022_monza"),
        ("fixture", 2023, "fixture@2022", date(2023, 9, 3), "2023_monza"),
    ]
    return _history_root(Path(parent), entries)
