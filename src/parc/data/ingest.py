"""Offline FastF1 read (`load_weekend`) and the pure conversion to a RawWeekend (`to_raw`).

Only `load_weekend` touches FastF1, and only through its cache in offline mode: a missing item
raises CacheMiss and nothing is fetched. It never calls get_telemetry() and never reads a merged
telemetry file: car data and position data come from `session.car_data` and `session.pos_data`.

Nothing here names a circuit, driver or lap count.
"""

from __future__ import annotations

import dataclasses
import logging
import re
import warnings
from collections.abc import Iterable, Mapping
from pathlib import Path

import pandas as pd

from parc.data.eligibility import without_generated
from parc.data.models import (
    CacheMiss,
    RaceConfig,
    RawSession,
    RawWeekend,
)
from parc.data.sessions import session_roles

# --------------------------------------------------------------------------------------------
# Pure part

_EMPTY_KEYS = (
    "timing_app",
    "race_control",
    "track_status",
    "weather",
    "session_status",
    "driver_info",
)


def _frame(value) -> pd.DataFrame:
    return pd.DataFrame() if value is None else pd.DataFrame(value).reset_index(drop=True)


def _number_to_code(laps: pd.DataFrame) -> dict[str, str]:
    """Car number -> driver code, for the cars in the session's timing data."""
    if laps.empty or "DriverNumber" not in laps or "Driver" not in laps:
        return {}
    pairs = laps[["DriverNumber", "Driver"]].dropna().drop_duplicates()
    return {str(n): str(d) for n, d in zip(pairs["DriverNumber"], pairs["Driver"], strict=True)}


def _keep_timed_cars(
    streams: Mapping[str, pd.DataFrame] | None, numbers: dict[str, str]
) -> dict[str, pd.DataFrame]:
    """Telemetry streams of the cars in the timing data, keyed by driver code.

    A stream key is a car number (FastF1) or already a driver code. Streams of any other car
    (numbers that did not race, seen in the telemetry of some races) are dropped.
    """
    codes = set(numbers.values())
    kept: dict[str, pd.DataFrame] = {}
    for key, df in (streams or {}).items():
        code = numbers.get(str(key), str(key) if str(key) in codes else None)
        if code is not None:
            kept[code] = df
    return kept


def to_raw(frames: Mapping[str, Mapping], race: RaceConfig) -> RawWeekend:
    """Build a RawWeekend from plain frames. Pure: no cache, no network.

    `frames[session_name]` is a mapping with the keys laps, timing_app, race_control, track_status,
    weather, session_status, driver_info, car_data and position_data (dicts of car number or driver
    code -> frame), total_laps_at_start, scheduled_laps, circuit_info, misaligned. Only `laps` is
    required. Roles come from the event format and the session's position. Car and position data
    are kept for the race only, and only for cars present in its timing data.
    """
    roles = session_roles(race.event_format, race.sessions)
    sessions: dict[str, RawSession] = {}
    for name in race.sessions:
        if name not in frames:
            raise CacheMiss(f"no frames for session {name!r} of {race.race_id}")
        f = frames[name]
        if "laps" not in f:
            raise CacheMiss(f"no laps for session {name!r} of {race.race_id}")
        role = roles[name]
        laps = _frame(f["laps"])
        is_race = role == "race"
        numbers = _number_to_code(laps)
        extra = {}
        if "repaired_stints" in {fld.name for fld in dataclasses.fields(RawSession)}:
            extra["repaired_stints"] = dict(f.get("repaired_stints") or {})
        sessions[name] = RawSession(
            name=name,
            role=role,
            laps=laps,
            **{key: _frame(f.get(key)) for key in _EMPTY_KEYS},
            car_data=_keep_timed_cars(f.get("car_data"), numbers) if is_race else {},
            position_data=_keep_timed_cars(f.get("position_data"), numbers) if is_race else {},
            total_laps_at_start=f.get("total_laps_at_start") if is_race else None,
            scheduled_laps=f.get("scheduled_laps") if is_race else None,
            circuit_info=f.get("circuit_info") if is_race else None,
            misaligned=dict(f.get("misaligned") or {}),
            **extra,
        )
    return RawWeekend(config=race, sessions=sessions)


def distance_in_force(
    lap_count: pd.DataFrame, session_start: pd.Timedelta | None
) -> tuple[int | None, int | None]:
    """(scheduled, at_start) race distance from FastF1's lap-count data.

    The lap-count data is a list of (Time, TotalLaps, CurrentLap) rows; TotalLaps is only present
    when the intended distance is announced or changed. `scheduled` is the first value (the
    originally scheduled distance). `at_start` is the last value announced at or before
    `session_start`, the first "Started" in the session status, which FastF1 uses as the start of
    lap 1: the distance in force when racing began. A cut made later (a time limit, a red flag that
    was not resumed) does not change it. If nothing was announced before the start, the first value
    is the best known. FastF1's own `Session.total_laps` is the LAST value, so it is not used.
    """
    if lap_count is None or lap_count.empty or "TotalLaps" not in lap_count:
        return None, None
    rows = lap_count.dropna(subset=["TotalLaps"]).sort_values("Time", kind="stable")
    if rows.empty:
        return None, None
    scheduled = int(rows["TotalLaps"].iloc[0])
    if session_start is None or pd.isna(session_start):
        return scheduled, scheduled
    before = rows[rows["Time"] <= session_start]
    at_start = int(before["TotalLaps"].iloc[-1]) if len(before) else scheduled
    return scheduled, at_start


def misaligned_laps(
    laps: pd.DataFrame, integrity_failures: Mapping[str, int], role: str
) -> dict[str, int]:
    """Laps FastF1 could not align, per driver code.

    Two things count. FastF1's own lap-timing integrity check, which warns "Lap timing integrity
    check failed for N lap(s)" when the sector times do not add up to the lap time or the lap time
    does not match the gap between lap-end times (`integrity_failures`, already mapped to driver
    codes). And, in a race or a sprint, a lap with no lap time at all: FastF1 got no timing for it.

    Lap 1 is the exception. Its time comes from Ergast, which the offline cache often lacks, so lap 1
    is untimed for every car of many sessions and says nothing about the timing data (clean can
    recover it as the lap-end time minus the start of the session). An untimed lap 1 counts only
    for a car with no later lap, one that stopped on it (a car that crashed out of a sprint on its first lap). In
    practice and qualifying a lap without a time is normal (garage laps), so only integrity failures
    count there.

    The laps FastF1 invented (`FastF1Generated`) have no lap time by construction and are not laps
    it failed to align: they are left out.
    """
    out = {str(k): int(v) for k, v in integrity_failures.items() if v}
    laps = without_generated(laps)
    if role in ("race", "sprint") and not laps.empty and "LapTime" in laps:
        last = laps.groupby("Driver")["LapNumber"].transform("max")
        untimed = laps["LapTime"].isna() & ((laps["LapNumber"] > 1) | (last <= 1))
        for code, n in laps[untimed].groupby("Driver").size().items():
            out[str(code)] = out.get(str(code), 0) + int(n)
    return out


_INTEGRITY = re.compile(r"Driver\s+(\d+): Lap timing integrity check failed for (\d+) lap")
_REPAIRED = re.compile(r"Fixed incorrect tyre stint information for driver '(\w+)'")


def parse_fastf1_warnings(messages: Iterable[str]) -> tuple[dict[str, int], dict[str, int]]:
    """(integrity failures, repaired stints), each keyed by car number, from FastF1's warnings."""
    failures: dict[str, int] = {}
    repaired: dict[str, int] = {}
    for m in messages:
        if hit := _INTEGRITY.search(m):
            failures[hit.group(1)] = failures.get(hit.group(1), 0) + int(hit.group(2))
        elif hit := _REPAIRED.search(m):
            repaired[hit.group(1)] = repaired.get(hit.group(1), 0) + 1
    return failures, repaired


# --------------------------------------------------------------------------------------------
# Thin FastF1 read

# Cache items every session needs, and the ones only the race (or a race-like session) has. These are
# the files FastF1 writes under <cache>/<year>/<event>/<session>/ as <item>.ff1pkl.
_ITEMS_ALL = (
    "session_info",
    "driver_info",
    "session_status_data",
    "track_status_data",
    "_extended_timing_data",
    "timing_app_data",
    "weather_data",
    "race_control_messages",
)
_ITEMS_RACE = ("lap_count", "car_data", "position_data")


class _Collect(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def _session_dir(cache_dir: Path, api_path: str) -> Path:
    return cache_dir / api_path.removeprefix("/static/").strip("/")


def _check_cache(cache_dir: Path, api_path: str, session: str, is_race: bool) -> None:
    folder = _session_dir(cache_dir, api_path)
    for item in (*_ITEMS_ALL, *(_ITEMS_RACE if is_race else ())):
        path = folder / f"{item}.ff1pkl"
        if not path.is_file():
            raise CacheMiss(f"{session}: missing cache item {path}")


def load_weekend(cache_dir: Path, race: RaceConfig) -> RawWeekend:
    """Read every session of the weekend from the FastF1 cache, offline, into a RawWeekend.

    The race is loaded with laps, weather, race-control messages, car data and position data (from
    `session.car_data` and `session.pos_data` only) and its circuit information; the other sessions
    without car and position data. Only cars in the session's timing data keep their telemetry.
    A missing cache item raises CacheMiss naming it; nothing is fetched.
    """
    import fastf1

    fastf1.set_log_level(logging.WARNING)  # FastF1 logs every cache hit at INFO
    try:
        return _load_weekend(Path(cache_dir), race)
    finally:
        fastf1.set_log_level(logging.INFO)  # FastF1's default


def _circuit_info(session) -> dict | None:
    """The circuit's corners and rotation, or None when FastF1 has them nowhere offline.

    Offline, a circuit that is not in the cache comes back from FastF1 as None (its request is
    answered 504 and the helper returns None); the map then falls back, with no guess. Any other
    failure is a real error and propagates.
    """
    info = session.get_circuit_info()
    if info is None:
        return None
    return {"corners": info.corners.copy(), "rotation": float(info.rotation)}


def _load_weekend(cache_dir: Path, race: RaceConfig) -> RawWeekend:
    import fastf1
    from fastf1 import api

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # enable_cache is deprecated in 3.9
        fastf1.Cache.enable_cache(str(cache_dir))
    fastf1.Cache.offline_mode(True)

    roles = session_roles(race.event_format, race.sessions)
    frames: dict[str, dict] = {}
    logger = logging.getLogger("fastf1")
    for name in race.sessions:
        role = roles[name]
        is_race = role == "race"
        try:
            session = fastf1.get_session(race.year, race.round, name)
            api_path = session.api_path
        except Exception as exc:  # offline schedule or session not cached
            raise CacheMiss(
                f"{race.race_id} {name}: event schedule or session not in the cache ({exc})"
            ) from exc
        _check_cache(cache_dir, api_path, f"{race.race_id} {name}", is_race)

        collector, handlers = _Collect(), list(logger.handlers)
        logger.handlers = [collector]  # collect the warnings; keep FastF1 quiet
        try:
            session.load(laps=True, telemetry=is_race, weather=True, messages=True)
        except Exception as exc:
            raise CacheMiss(
                f"{race.race_id} {name}: loading from the cache failed ({exc})"
            ) from exc
        finally:
            logger.handlers = handlers

        laps = pd.DataFrame(session.laps).reset_index(drop=True)
        if laps.empty:
            raise CacheMiss(f"{race.race_id} {name}: the cache holds no laps")
        numbers = _number_to_code(laps)
        failures_by_number, repaired_by_number = parse_fastf1_warnings(collector.messages)
        failures = {numbers[n]: v for n, v in failures_by_number.items() if n in numbers}
        repaired = {numbers[n]: v for n, v in repaired_by_number.items() if n in numbers}

        scheduled = at_start = None
        circuit_info = None
        if is_race:
            lap_count = pd.DataFrame(api.lap_count(api_path))
            scheduled, at_start = distance_in_force(lap_count, session.session_start_time)
            circuit_info = _circuit_info(session)

        frames[name] = {
            "laps": laps,
            "timing_app": api.timing_app_data(api_path),
            "race_control": pd.DataFrame(session.race_control_messages),
            "track_status": pd.DataFrame(session.track_status),
            "weather": pd.DataFrame(session.weather_data),
            "session_status": pd.DataFrame(session.session_status),
            "driver_info": pd.DataFrame(session.results),
            "car_data": dict(session.car_data) if is_race else {},
            "position_data": dict(session.pos_data) if is_race else {},
            "total_laps_at_start": at_start,
            "scheduled_laps": scheduled,
            "circuit_info": circuit_info,
            "misaligned": misaligned_laps(laps, failures, role),
            "repaired_stints": repaired,
        }
    return to_raw(frames, race)
