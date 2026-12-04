"""to_raw is pure and needs no network; load_weekend reads the FastF1 cache offline."""

from __future__ import annotations

import socket
from pathlib import Path

import pandas as pd
import pytest

from parc.data.ingest import (
    _circuit_info,
    distance_in_force,
    load_weekend,
    misaligned_laps,
    parse_fastf1_warnings,
    to_raw,
)
from parc.data.models import CacheMiss, RawWeekend

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "fastf1_cache"


def fail_on_call(*args, **kwargs):
    raise AssertionError("a network connection was attempted")


def record_and_fail(calls: list):
    """A socket replacement that records every attempt, so the test can assert the list is empty:
    an AssertionError raised inside the code under test could be swallowed by a broad `except`."""

    def _record(*args, **kwargs):
        calls.append((args, kwargs))
        raise OSError("a network connection was attempted")

    return _record


def test_to_raw_makes_no_network_calls(monkeypatch, synthetic_frames, synthetic_race_cfg):
    monkeypatch.setattr(socket, "create_connection", fail_on_call)
    monkeypatch.setattr(socket.socket, "connect", fail_on_call)
    raw = to_raw(synthetic_frames, synthetic_race_cfg)
    assert isinstance(raw, RawWeekend)
    assert set(raw.sessions) == set(synthetic_race_cfg.sessions)
    assert list(raw.sessions) == synthetic_race_cfg.sessions  # schedule order kept
    assert [s.role for s in raw.sessions.values()] == [
        "practice",
        "practice",
        "practice",
        "qualifying",
        "race",
    ]


def test_telemetry_is_kept_for_the_race_only(synthetic_frames, synthetic_race_cfg):
    # Plant car data in a practice session: it must not survive.
    race_frames = synthetic_frames["Race"]
    synthetic_frames["Practice 1"]["car_data"] = dict(race_frames["car_data"])
    synthetic_frames["Practice 1"]["position_data"] = dict(race_frames["position_data"])
    raw = to_raw(synthetic_frames, synthetic_race_cfg)
    assert raw.race.car_data and raw.race.position_data
    assert all(
        not s.car_data and not s.position_data for s in raw.sessions.values() if s.role != "race"
    )


def test_only_cars_in_the_timing_data_are_kept(synthetic_frames, synthetic_race_cfg):
    race_frames = synthetic_frames["Race"]
    numbers = (
        race_frames["laps"].drop_duplicates("Driver").set_index("DriverNumber").Driver.to_dict()
    )
    ghost = next(iter(race_frames["car_data"].values())).copy()
    race_frames["car_data"]["99"] = ghost  # a number that did not race
    race_frames["position_data"]["99"] = ghost
    raw = to_raw(synthetic_frames, synthetic_race_cfg)
    assert set(raw.race.car_data) == set(numbers.values())  # keyed by driver code
    assert set(raw.race.position_data) == set(numbers.values())
    assert "99" not in raw.race.car_data


def test_a_session_missing_from_the_frames_is_a_cache_miss(synthetic_frames, synthetic_race_cfg):
    del synthetic_frames["Practice 3"]
    with pytest.raises(CacheMiss, match="Practice 3"):
        to_raw(synthetic_frames, synthetic_race_cfg)


def test_to_raw_does_not_change_its_input(synthetic_frames, synthetic_race_cfg):
    before = synthetic_frames["Race"]["laps"].copy()
    to_raw(synthetic_frames, synthetic_race_cfg)
    pd.testing.assert_frame_equal(before, synthetic_frames["Race"]["laps"])


def test_distance_in_force_is_the_value_when_racing_began():
    sec = pd.to_timedelta
    # 53 scheduled, cut to 51 before the start (aborted start): 51 was in force at the start
    cut_before = pd.DataFrame({"Time": sec([4, 3803, 4412], unit="s"), "TotalLaps": [53, 52, 51]})
    assert distance_in_force(cut_before, sec(4942, unit="s")) == (53, 51)
    # cut after the start (time limit): 71 was in force when racing began
    cut_after = pd.DataFrame({"Time": sec([4, 3423, 6035], unit="s"), "TotalLaps": [71, 70, 69]})
    assert distance_in_force(cut_after, sec(4315, unit="s")) == (71, 70)
    # no value before the start: the first value is the best known
    late = pd.DataFrame({"Time": sec([101], unit="s"), "TotalLaps": [57]})
    assert distance_in_force(late, sec(60, unit="s")) == (57, 57)
    assert distance_in_force(pd.DataFrame({"Time": [], "TotalLaps": []}), None) == (None, None)
    # rows that carry only CurrentLap have no TotalLaps and are skipped
    sparse = pd.DataFrame({"Time": sec([2, 50, 90], unit="s"), "TotalLaps": [53, None, None]})
    assert distance_in_force(sparse, sec(3000, unit="s")) == (53, 53)


def test_misaligned_laps_counts_integrity_failures_and_untimed_race_laps():
    laps = pd.DataFrame(
        {
            "Driver": ["AAA", "AAA", "AAA", "BBB", "BBB", "CCC"],
            "LapNumber": [1.0, 2.0, 3.0, 1.0, 2.0, 1.0],
            "LapTime": [
                pd.NaT,
                pd.Timedelta(seconds=90),
                pd.NaT,
                pd.NaT,
                pd.Timedelta(seconds=92),
                pd.NaT,
            ],
        }
    )
    # lap 1 untimed for a car that went on is the offline-Ergast gap, not a timing fault;
    # lap 3 of AAA is untimed, and CCC stopped on lap 1
    assert misaligned_laps(laps, {"AAA": 2}, "race") == {"AAA": 3, "CCC": 1}
    assert misaligned_laps(laps, {"BBB": 1}, "sprint") == {"AAA": 1, "BBB": 1, "CCC": 1}
    # an untimed lap is normal in practice and qualifying: only integrity failures count there
    assert misaligned_laps(laps, {"BBB": 1}, "practice") == {"BBB": 1}
    assert misaligned_laps(laps, {}, "qualifying") == {}


def test_misaligned_laps_ignores_the_laps_fastf1_invented():
    """FastF1's invented laps (a "retired on track" lap, a lap 1 for a car with no timing) have no
    lap time by construction: they are not laps FastF1 failed to align."""
    laps = pd.DataFrame(
        {
            "Driver": ["AAA", "AAA", "AAA", "CCC"],
            "LapNumber": [1.0, 2.0, 3.0, 1.0],
            "LapTime": [pd.NaT, pd.Timedelta(seconds=90), pd.NaT, pd.NaT],
            "FastF1Generated": [False, False, True, True],
        }
    )
    assert misaligned_laps(laps, {}, "race") == {}
    assert misaligned_laps(laps, {"AAA": 1}, "race") == {"AAA": 1}


def test_parse_fastf1_warnings():
    msgs = [
        "Driver 63: Lap timing integrity check failed for 2 lap(s)",
        "Driver  1: Lap timing integrity check failed for 1 lap(s)",
        "Fixed incorrect tyre stint information for driver '23'",
        "Fixed incorrect tyre stint information for driver '23'",
        "Using cached data for lap_count",
    ]
    failures, repaired = parse_fastf1_warnings(msgs)
    assert failures == {"63": 2, "1": 1}
    assert repaired == {"23": 2}


def test_to_raw_records_no_socket_attempts(monkeypatch, synthetic_frames, synthetic_race_cfg):
    calls: list = []
    monkeypatch.setattr(socket, "create_connection", record_and_fail(calls))
    monkeypatch.setattr(socket.socket, "connect", record_and_fail(calls))
    to_raw(synthetic_frames, synthetic_race_cfg)
    assert calls == []


@pytest.mark.needs_cache
def test_offline_load_makes_no_network_calls(monkeypatch, monza_race_cfg):
    if not (CACHE / "2024").is_dir():
        pytest.skip("no FastF1 cache in data/fastf1_cache")
    calls: list = []
    monkeypatch.setattr(socket, "create_connection", record_and_fail(calls))
    monkeypatch.setattr(socket.socket, "connect", record_and_fail(calls))
    raw = load_weekend(CACHE, monza_race_cfg)
    assert calls == [], f"load_weekend tried to connect: {calls}"
    assert raw.race.laps.LapNumber.max() == 53
    assert list(raw.sessions) == monza_race_cfg.sessions
    assert raw.race.total_laps_at_start == 53 and raw.race.scheduled_laps == 53
    assert len(raw.race.car_data) == 20 and len(raw.race.position_data) == 20
    assert set(raw.race.car_data) == set(raw.race.laps.Driver.unique())
    assert {"Date", "SessionTime", "Speed", "RPM", "nGear", "Throttle", "Brake", "DRS"} <= set(
        next(iter(raw.race.car_data.values())).columns
    )
    assert raw.race.circuit_info is None or "rotation" in raw.race.circuit_info
    assert all(not s.car_data for s in raw.sessions.values() if s.role != "race")


@pytest.mark.needs_cache
def test_a_missing_cache_item_is_a_cache_miss(tmp_path, monza_race_cfg):
    with pytest.raises(CacheMiss):
        load_weekend(tmp_path, monza_race_cfg)  # an empty folder: nothing is fetched


class _Info:
    corners = pd.DataFrame({"Distance": [100.0]})
    rotation = 12.5


class _FakeSession:
    def __init__(self, result=None, error=None):
        self._result, self._error = result, error

    def get_circuit_info(self):
        if self._error:
            raise self._error
        return self._result


def test_circuit_info_is_none_only_when_fastf1_has_none_offline():
    # FastF1 returns None (after a 504 from its offline cache) when the circuit info is not cached
    assert _circuit_info(_FakeSession(result=None)) is None
    got = _circuit_info(_FakeSession(result=_Info()))
    assert got is not None and got["rotation"] == 12.5 and len(got["corners"]) == 1


def test_circuit_info_does_not_swallow_real_errors():
    with pytest.raises(RuntimeError, match="boom"):
        _circuit_info(_FakeSession(error=RuntimeError("boom")))
    with pytest.raises(KeyError):
        _circuit_info(_FakeSession(error=KeyError("Meeting")))
