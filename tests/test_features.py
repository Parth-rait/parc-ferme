"""parc.features: the one shared feature module (PLAN_TRACK_A.md Task A1, Features).

The synthetic races come from tests/synth.py, which never imports the code checked here.
"""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from parc.core import Cut
from parc.data.store import RaceStore
from parc.features import (
    LongRunParams,
    coasting_pct,
    feature_view,
    gap_ahead_s,
    integrated_distance_m,
    is_clean_lap,
    lap_distance,
    long_runs,
    positions_at_cut,
    tyre_age,
    zone_of,
    zones_of,
)
from synth import FIXTURE_CIRCUITS, TRACK_LENGTH_M

REPO = Path(__file__).resolve().parents[1]
LR = LongRunParams()


def cut_of(race, lap: int) -> Cut:
    return Cut(race_id=race.race_id, lap=lap)


def tables(race, lap: int | None = None):
    store = RaceStore(race.root)
    cut = cut_of(race, race.total_laps if lap is None else lap)
    return (
        store.table("laps", cut),
        store.table("race_control", cut),
        store.table("weather", cut),
    )


# ---- tyre_age, gap_ahead_s ----------------------------------------------------------------


def test_tyre_age_keeps_known_values_and_fills_gaps_within_a_stint():
    laps = pd.DataFrame(
        {
            "driver": ["A"] * 6 + ["B"] * 3,
            "lap": [1, 2, 3, 4, 5, 6, 1, 2, 3],
            "stint": [1, 1, 1, 2, 2, 2, 1, 1, 1],
            "tyre_age": [1.0, np.nan, 3.0, np.nan, 2.0, np.nan, np.nan, np.nan, np.nan],
        }
    )
    out = tyre_age(laps)
    assert out.tolist() == [1, 2, 3, 1, 2, 3, 1, 2, 3]
    assert out.index.equals(laps.index)


def test_tyre_age_of_a_row_never_reads_a_later_row():
    """A missing age is filled from earlier laps only, so adding later laps changes no row."""
    laps = pd.DataFrame(
        {
            "driver": ["A"] * 5,
            "lap": [1, 2, 3, 4, 5],
            "stint": [1] * 5,
            "tyre_age": [np.nan, np.nan, 7.0, np.nan, np.nan],  # a used set, age known from lap 3
        }
    )
    full = tyre_age(laps)
    for n in range(1, 6):
        pd.testing.assert_series_equal(tyre_age(laps.iloc[:n]), full.iloc[:n])
    assert full.tolist() == [1, 2, 7, 8, 9]


def test_gap_ahead_is_the_difference_of_lap_end_times_within_a_lap():
    laps = pd.DataFrame(
        {
            "driver": ["A", "B", "C", "A", "B", "C"],
            "lap": [1, 1, 1, 2, 2, 2],
            "lap_end_s": [100.0, 102.5, 101.0, 200.0, 203.0, 201.0],
        }
    )
    g = gap_ahead_s(laps)
    assert g.isna().tolist() == [True, False, False, True, False, False]
    assert g[[1, 2, 4, 5]].round(3).tolist() == [1.5, 1.0, 2.0, 1.0]


def test_gap_ahead_agrees_with_the_clean_table(synthetic_race):
    laps, _, _ = tables(synthetic_race)
    pd.testing.assert_series_equal(
        gap_ahead_s(laps).round(3), laps["gap_ahead_s"].round(3), check_names=False
    )


# ---- is_clean_lap -------------------------------------------------------------------------


def expected_clean(laps: pd.DataFrame) -> pd.Series:
    """Independent restatement of the rule from the plan, without rain or race control."""
    gap_ok = laps["gap_ahead_s"].isna() | (laps["gap_ahead_s"] > 1.5)
    return (
        (laps["lap"] > 1)
        & ~laps["pit_in"]
        & ~laps["pit_out"]
        & (laps["track_status"] == "1")
        & laps["compound"].isin(["SOFT", "MEDIUM", "HARD"])
        & gap_ok
        & laps["lap_time_s"].notna()
    )


def test_is_clean_lap_follows_the_rule(synthetic_race):
    laps, rc, wx = tables(synthetic_race)
    clean = is_clean_lap(laps, rc, wx)
    assert clean.dtype == bool and clean.index.equals(laps.index)
    assert not clean[laps["lap"] == 1].any()
    assert not clean[laps["pit_in"] | laps["pit_out"]].any()
    neutral = laps["track_status"] != "1"
    assert neutral.any() and not clean[neutral].any()
    # laps that fail no rule are clean, except those that overlap the planted track-wide flag rows
    ok = expected_clean(laps)
    assert clean.sum() > 0.5 * ok.sum()
    assert (clean <= ok).all()


def test_is_clean_lap_gap_threshold():
    laps = pd.DataFrame(
        {
            "driver": ["A", "B", "C"],
            "lap": [5, 5, 5],
            "lap_time_s": [80.0, 80.1, 80.2],
            "lap_end_s": [500.0, 501.0, 502.6],
            "compound": ["MEDIUM"] * 3,
            "pit_in": [False] * 3,
            "pit_out": [False] * 3,
            "track_status": ["1"] * 3,
            "position": [1.0, 2.0, 3.0],
            "gap_ahead_s": [np.nan, 1.0, 1.6],
        }
    )
    rc = pd.DataFrame({"time_s": [], "lap": [], "category": [], "flag": [], "scope": []})
    wx = pd.DataFrame({"time_s": [0.0, 60.0], "rainfall": [False, False]})
    assert is_clean_lap(laps, rc, wx).tolist() == [True, False, True]
    assert is_clean_lap(laps, rc, wx, gap_threshold_s=0.5).tolist() == [True, True, True]
    assert is_clean_lap(laps, rc, wx, gap_threshold_s=2.0).tolist() == [True, False, False]


def test_is_clean_lap_drops_wet_compounds_and_non_green_laps():
    base = {
        "driver": ["A"] * 4,
        "lap": [4, 5, 6, 7],
        "lap_time_s": [80.0] * 4,
        "lap_end_s": [400.0, 480.0, 560.0, 640.0],
        "compound": ["MEDIUM", "INTERMEDIATE", "MEDIUM", None],
        "pit_in": [False] * 4,
        "pit_out": [False] * 4,
        "track_status": ["1", "1", "12", "1"],
        "position": [1.0] * 4,
        "gap_ahead_s": [np.nan] * 4,
    }
    rc = pd.DataFrame({"time_s": [], "lap": [], "category": [], "flag": [], "scope": []})
    wx = pd.DataFrame({"time_s": [0.0], "rainfall": [False]})
    assert is_clean_lap(pd.DataFrame(base), rc, wx).tolist() == [True, False, False, False]


def test_rain_on_slicks_drops_the_laps_run_in_the_rain(synthetic_race_factory):
    race = synthetic_race_factory(rain_laps=3, sc_laps=(), vsc_laps=())  # rain from lap 2, 3 laps
    laps, rc, wx = tables(race)
    assert wx["rainfall"].any()
    clean = is_clean_lap(laps, rc, wx)
    wet_laps = laps["lap"].between(2, 4)
    assert not clean[wet_laps].any()
    later = laps["lap"] >= 7
    ok = expected_clean(laps)
    # after the rain the laps are clean again exactly when they fail no other rule
    assert ok[later].any() and (clean[later] == ok[later]).all()


def test_race_control_red_flag_and_safety_car_rows_drop_the_laps_they_fall_in():
    laps = pd.DataFrame(
        {
            "driver": ["A"] * 3,
            "lap": [3, 4, 5],
            "lap_time_s": [80.0] * 3,
            "lap_end_s": [300.0, 380.0, 460.0],
            "compound": ["HARD"] * 3,
            "pit_in": [False] * 3,
            "pit_out": [False] * 3,
            "track_status": ["1"] * 3,
            "position": [1.0] * 3,
            "gap_ahead_s": [np.nan] * 3,
        }
    )
    wx = pd.DataFrame({"time_s": [0.0], "rainfall": [False]})
    rc = pd.DataFrame(
        {
            "time_s": [350.0],
            "lap": [4],
            "category": ["Flag"],
            "flag": ["RED"],
            "scope": ["Track"],
        }
    )
    assert is_clean_lap(laps, rc, wx).tolist() == [True, False, True]
    sector = rc.assign(flag="YELLOW", scope="Sector")  # a local yellow is the track status's job
    assert is_clean_lap(laps, sector, wx).tolist() == [True, True, True]
    sc = rc.assign(category="SafetyCar", flag=None, scope="Track")
    assert is_clean_lap(laps, sc, wx).tolist() == [True, False, True]
    vsc = rc.assign(category="Other", flag=None, message="VIRTUAL SAFETY CAR DEPLOYED")
    assert is_clean_lap(laps, vsc, wx).tolist() == [True, False, True]


def test_track_clear_and_chequered_flags_are_not_stoppages():
    """M1: real race control sends track-wide CLEAR and CHEQUERED flags on green laps."""
    laps = pd.DataFrame(
        {
            "driver": ["A"] * 3,
            "lap": [3, 4, 5],
            "lap_time_s": [80.0] * 3,
            "lap_end_s": [300.0, 380.0, 460.0],
            "compound": ["HARD"] * 3,
            "pit_in": [False] * 3,
            "pit_out": [False] * 3,
            "track_status": ["1"] * 3,
            "position": [1.0] * 3,
            "gap_ahead_s": [np.nan] * 3,
        }
    )
    wx = pd.DataFrame({"time_s": [0.0], "rainfall": [False]})
    rc = pd.DataFrame(
        {
            "time_s": [350.0, 430.0],
            "lap": [4, 5],
            "category": ["Flag", "Flag"],
            "message": ["TRACK CLEAR", "CHEQUERED FLAG"],
            "flag": ["CLEAR", "CHEQUERED"],
            "scope": ["Track", "Track"],
        }
    )
    assert is_clean_lap(laps, rc, wx).tolist() == [True, True, True]


# ---- coasting_pct, zones, lap_distance -----------------------------------------------------


def test_coasting_pct_definition():
    trace = pd.DataFrame(
        {
            "throttle": [0.0, 50.0, 94.9, 95.0, 100.0, 10.0, np.nan, 20.0],
            "brake": [False, False, False, False, False, True, False, False],
            "speed_kmh": [200.0, 250.0, 181.0, 300.0, 300.0, 250.0, 250.0, 180.0],
        }
    )
    # NaN throttle row is excluded: 7 valid samples; coasting = rows 0, 1, 2
    assert coasting_pct(trace) == pytest.approx(100 * 3 / 7)
    assert np.isnan(coasting_pct(trace.iloc[0:0]))
    assert np.isnan(coasting_pct(trace.assign(throttle=np.nan)))


def test_coasting_pct_accepts_numeric_brake():
    trace = pd.DataFrame({"throttle": [0.0, 0.0], "brake": [0, 1], "speed_kmh": [200.0, 200.0]})
    assert coasting_pct(trace) == pytest.approx(50.0)


ZONES = pd.DataFrame(
    {
        "zone": ["Z1", "Z2", "Z3"],
        "start_m": [0.0, 1200.0, 2500.0],
        "end_m": [1200.0, 2500.0, 3600.0],
    }
)


def test_zone_of_accepts_a_table_or_config_dicts():
    cfg = FIXTURE_CIRCUITS["fixture"]["layouts"][0]["zones"]
    for zones in (ZONES, cfg):
        assert zone_of(0.0, zones) == "Z1"
        assert zone_of(1199.9, zones) == "Z1"
        assert zone_of(1200.0, zones) == "Z2"
        assert zone_of(2500.0, zones) == "Z3"
        assert zone_of(3600.0, zones) == "Z3"  # the finish line belongs to the last zone
    with pytest.raises(ValueError):
        zone_of(-5.0, ZONES)
    with pytest.raises(ValueError):
        zone_of(4000.0, ZONES)
    with pytest.raises(ValueError):
        zone_of(float("nan"), ZONES)
    assert list(zones_of(np.array([10.0, 1300.0, 3000.0]), ZONES)) == ["Z1", "Z2", "Z3"]


def one_lap(race, driver: str, lap: int) -> pd.DataFrame:
    cd = RaceStore(race.root).table("car_data_clean", cut_of(race, race.total_laps))
    return cd[(cd.driver == driver) & (cd.lap == lap)].reset_index(drop=True)


def test_lap_distance_lands_on_the_official_length_and_matches_the_clean_table(synthetic_race):
    lap = one_lap(synthetic_race, "D01", 4)
    d = lap_distance(lap, TRACK_LENGTH_M)
    assert d.shape == (len(lap),) and d[-1] == pytest.approx(TRACK_LENGTH_M)
    assert (np.diff(d) >= 0).all()
    np.testing.assert_allclose(d, lap["distance_m"].to_numpy(), rtol=1e-9)
    # the raw integral is close to, but not exactly, the official length: rescaling matters
    raw = integrated_distance_m(lap)
    assert raw[-1] != pytest.approx(TRACK_LENGTH_M, abs=1e-6)
    assert d[-1] / raw[-1] == pytest.approx(TRACK_LENGTH_M / raw[-1])


def test_lap_distance_on_a_steady_toy_lap():
    t = np.arange(1, 101) * 1.0
    trace = pd.DataFrame({"t_lap_s": t, "speed_kmh": np.full(100, 180.0)})
    assert integrated_distance_m(trace)[-1] == pytest.approx(5000.0)  # 50 m/s for 100 s
    d = lap_distance(trace, 4000.0)
    assert d[-1] == pytest.approx(4000.0) and d[49] == pytest.approx(2000.0)


def test_lap_distance_sectors_land_on_their_bounds():
    # 20 s at 100 km/h, 20 s at 200 km/h, 20 s at 100 km/h; sector ends at 20 s and 40 s
    t = np.arange(1, 61) * 1.0
    speed = np.where((t > 20) & (t <= 40), 200.0, 100.0)
    trace = pd.DataFrame({"t_lap_s": t, "speed_kmh": speed, "s1_s": 20.0, "s2_s": 20.0})
    d = lap_distance(trace, 3000.0, sector_bounds_m=[900.0, 2100.0])
    assert d[19] == pytest.approx(900.0) and d[39] == pytest.approx(2100.0)
    assert d[-1] == pytest.approx(3000.0) and (np.diff(d) > 0).all()
    with pytest.raises(ValueError):  # bounds without the sector times to place them
        lap_distance(trace[["t_lap_s", "speed_kmh"]], 3000.0, sector_bounds_m=[900.0, 2100.0])


# ---- positions_at_cut ----------------------------------------------------------------------


def test_positions_at_cut_read_nothing_after_the_leaders_lap_end(synthetic_race):
    store = RaceStore(synthetic_race.root)
    cut = cut_of(synthetic_race, 10)
    p = positions_at_cut(store.table("positions", cut), store.table("laps", cut), cut)
    assert (p.session_time_s <= synthetic_race.leader_lap_end_s(10)).all()
    assert set(p.driver) == synthetic_race.running_at(10) and p.evidence.eq("MEASURED").all()
    assert p.driver.is_unique
    # its last sample at or before the cut moment, for each car
    pos = store.table("positions", cut)
    for _, row in p.iterrows():
        mine = pos[(pos.driver == row.driver) & (pos.session_time_s <= p.attrs["cut_moment_s"])]
        assert row.session_time_s == mine.session_time_s.max()
    # the retired car is left out and listed with its last lap
    running = synthetic_race.running_at(10)
    retired = {d: last for d, last in synthetic_race.last_lap.items() if d not in running}
    assert retired and p.attrs["retired"] == retired


def test_a_car_that_retires_after_the_cut_moment_is_running(synthetic_race):
    """Running or retired is decided by time: at the cut where the retiring car's last lap is not
    yet visible (it ends after the leader's), the car is still running."""
    store = RaceStore(synthetic_race.root)
    (d, last), *_ = [
        (d, n) for d, n in synthetic_race.last_lap.items() if d in synthetic_race.retired_at
    ]
    cut = cut_of(synthetic_race, last)
    assert synthetic_race.retired_at[d] > synthetic_race.cut_moment_s(last)
    laps = store.table("laps", cut)
    assert not ((laps.driver == d) & (laps.lap == last)).any()  # its last lap row is hidden
    p = positions_at_cut(store.table("positions", cut), laps, cut)
    assert d in set(p.driver) and d in synthetic_race.running_at(last)
    assert p.attrs["retired"] == {}
    # one lap later it has stopped on the line, and is retired
    later = cut_of(synthetic_race, last + 1)
    p2 = positions_at_cut(store.table("positions", later), store.table("laps", later), later)
    assert d not in set(p2.driver) and p2.attrs["retired"] == {d: last}


def test_a_stationary_car_is_retired_only_after_it_has_stopped_for_long_enough():
    from parc.features import STOPPED_FOR_S

    laps = pd.DataFrame(
        {"driver": ["A", "B", "A", "B"], "lap": [1, 1, 2, 2], "lap_end_s": [100, 105, 200, 400]}
    )
    t = np.arange(100.5, 201.0, 1.0)
    moving = pd.DataFrame({"driver": "A", "lap": 2, "session_time_s": t, "x_m": t, "y_m": 0.0})
    parked = pd.DataFrame(  # B stops 40 s into its lap 2 and keeps sending the same position
        {
            "driver": "B",
            "lap": 2,
            "session_time_s": t + 5.0,
            "x_m": np.minimum(t + 5.0, 145.0),
            "y_m": 0.0,
        }
    )
    pos = pd.concat([moving, parked], ignore_index=True).assign(z_m=0.0)
    p = positions_at_cut(pos, laps, Cut(race_id="x", lap=2))  # cut moment 200 s
    assert set(p.driver) == {"A"} and p.attrs["retired"] == {"B": 1}
    assert 200.0 - 145.0 > STOPPED_FOR_S
    # had B stopped only 20 s before the cut moment, it would still count as running
    stop_late = np.minimum(pos.session_time_s, 180.0)
    pos2 = pos.assign(x_m=np.where(pos.driver == "B", stop_late, pos.x_m))
    p2 = positions_at_cut(pos2, laps, Cut(race_id="x", lap=2))
    assert set(p2.driver) == {"A", "B"} and p2.attrs["retired"] == {}


def test_positions_at_cut_samples_after_the_cut_moment_are_planted(synthetic_race):
    """Handed the whole race (every sample and lap row, past the cut too), positions_at_cut still
    reads nothing after the cut moment: the answer equals the one from the cut tables."""
    store = RaceStore(synthetic_race.root)
    cut = cut_of(synthetic_race, 10)
    t_cut = synthetic_race.leader_lap_end_s(10)
    pos = pd.read_parquet(synthetic_race.root / "positions.parquet")
    laps = pd.read_parquet(synthetic_race.root / "laps.parquet")
    assert (pos.session_time_s > t_cut).any() and (laps.lap_end_s > t_cut).any()
    p = positions_at_cut(pos, laps, cut)
    assert p.session_time_s.max() <= t_cut
    pd.testing.assert_frame_equal(
        p, positions_at_cut(store.table("positions", cut), store.table("laps", cut), cut)
    )
    # and the answer is the same whatever those samples hold
    spoiled = pos.copy()
    late = spoiled.session_time_s > t_cut
    spoiled.loc[late, ["x_m", "y_m", "z_m"]] = 1.0e6
    pd.testing.assert_frame_equal(p, positions_at_cut(spoiled, laps, cut))


def test_positions_at_cut_zero_returns_no_rows(synthetic_race):
    store = RaceStore(synthetic_race.root)
    cut = cut_of(synthetic_race, 0)
    p = positions_at_cut(store.table("positions", cut), store.table("laps", cut), cut)
    assert p.empty and {"driver", "session_time_s", "x_m", "y_m", "z_m", "evidence"} <= set(
        p.columns
    )


def test_a_lapped_car_is_shown_where_it_is():
    laps = pd.DataFrame(
        {
            "driver": ["A", "B", "A", "B", "C", "A", "B", "C", "C"],
            "lap": [1, 1, 2, 2, 1, 3, 3, 2, 3],
            "lap_end_s": [100.0, 110.0, 200.0, 215.0, 150.0, 300.0, 330.0, 290.0, 420.0],
        }
    )
    # C is slow: it ends its lap 2 at 290 s and its lap 3 at 420 s, long after the leader's 300 s
    pos = pd.DataFrame(
        {
            "driver": ["A", "A", "B", "B", "C", "C", "C"],
            "lap": [3, 3, 3, 3, 1, 2, 3],
            "session_time_s": [290.0, 300.0, 295.0, 310.0, 140.0, 280.0, 301.0],
            "x_m": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
            "y_m": 0.0,
            "z_m": 0.0,
        }
    )
    p = positions_at_cut(pos, laps, Cut(race_id="x", lap=3)).set_index("driver")
    assert p.loc["A", "x_m"] == 2.0  # the leader at its own lap end
    assert p.loc["B", "x_m"] == 3.0  # 310 s is past the cut moment (300 s)
    assert p.loc["C", "x_m"] == 6.0 and p.loc["C", "lap"] == 2  # an earlier lap, last sample <= 300
    assert p.attrs["retired"] == {}


def test_a_car_whose_laps_stop_is_retired_and_a_lapped_finisher_is_not():
    laps = pd.DataFrame(
        {
            "driver": ["A", "B", "A", "B", "A", "B", "C", "C"],
            "lap": [1, 1, 2, 2, 3, 3, 1, 2],
            "lap_end_s": [100.0, 105.0, 200.0, 210.0, 300.0, 330.0, 140.0, 310.0],
        }
    )
    pos = pd.DataFrame(
        {
            "driver": ["A", "B", "C", "D"],
            "lap": [3, 3, 2, 1],
            "session_time_s": [300.0, 299.0, 299.5, 120.0],
            "x_m": [1.0, 2.0, 3.0, 4.0],
            "y_m": 0.0,
            "z_m": 0.0,
        }
    )
    laps = pd.concat([laps, pd.DataFrame({"driver": ["D"], "lap": [1], "lap_end_s": [120.0]})])
    p = positions_at_cut(pos, laps, Cut(race_id="x", lap=3))
    # C ended its lap 2 at 310 s, after the leader's lap 3 (300 s): lapped and running
    assert set(p.driver) == {"A", "B", "C"} and p.attrs["retired"] == {"D": 1}


# ---- long_runs -----------------------------------------------------------------------------


def stint_rows(session, role, driver, stint, compound, times, start_lap=2, temp=40.0, **over):
    rows = []
    for k, t in enumerate(times):
        rows.append(
            {
                "session": session,
                "role": role,
                "driver": driver,
                "lap": start_lap + k,
                "stint": stint,
                "compound": compound,
                "lap_time_s": t,
                "pit_in": False,
                "pit_out": False,
                "is_accurate": True,
                "track_status": "1",
                "track_temp_c": temp + k,
            }
        )
    return rows


def test_long_runs_keeps_stints_with_enough_representative_laps():
    good = stint_rows(
        "Practice 2", "practice", "A", 1, "MEDIUM", [90.0 + 0.1 * k for k in range(8)]
    )
    short = stint_rows("Practice 2", "practice", "B", 1, "HARD", [90.0] * 5)
    # 10 laps, of which 3 are over 7 percent slower than the median (traffic)
    slow = stint_rows("Practice 1", "practice", "C", 1, "SOFT", [90.0] * 7 + [100.0, 101.0, 102.0])
    out = long_runs(pd.DataFrame(good + short + slow), LongRunParams(min_laps=6, max_ratio=1.07))
    got = out.set_index(["session", "driver"])
    assert set(got.index) == {("Practice 2", "A"), ("Practice 1", "C")}
    assert got.loc[("Practice 2", "A"), "laps"] == 8
    assert got.loc[("Practice 1", "C"), "laps"] == 7
    assert got.loc[("Practice 2", "A"), "compound"] == "MEDIUM"
    assert got.loc[("Practice 2", "A"), "track_temp_c"] == pytest.approx(40.0 + 3.5)
    assert {"session", "role", "driver", "compound", "laps", "track_temp_c"} <= set(out.columns)


def test_long_runs_drops_pit_laps_inaccurate_laps_non_green_and_lap_one():
    rows = stint_rows("Practice 2", "practice", "A", 1, "MEDIUM", [90.0] * 10, start_lap=1)
    df = pd.DataFrame(rows)  # laps 1..10
    df.loc[df.lap == 4, "pit_in"] = True
    df.loc[df.lap == 5, "pit_out"] = True
    df.loc[df.lap == 6, "is_accurate"] = False
    df.loc[df.lap == 7, "track_status"] = "4"
    # remaining representative laps: 2, 3, 8, 9, 10 -> 5 < 6
    assert long_runs(df, LR).empty
    assert len(long_runs(df, LongRunParams(min_laps=5, max_ratio=1.07))) == 1
    # lap 1 is never representative even when it looks fine
    only_lap1 = pd.DataFrame(stint_rows("S", "practice", "A", 1, "HARD", [90.0] * 6, start_lap=1))
    assert long_runs(only_lap1, LR).empty


def test_long_runs_defaults_match_the_plan():
    assert LongRunParams().min_laps == 6 and LongRunParams().max_ratio == 1.07
    with pytest.raises(ValidationError):
        LongRunParams().min_laps = 3  # frozen


def test_long_runs_on_a_synthetic_weekend(synthetic_race):
    w = RaceStore(synthetic_race.root).weekend_table("weekend_laps", cut_of(synthetic_race, 0))
    assert "track_temp_c" in w.columns
    out = long_runs(w, LongRunParams(min_laps=6, max_ratio=1.07))
    assert not out.empty and "race" not in set(out.role)
    assert out["laps"].ge(6).all() and out.track_temp_c.notna().all()
    # practice runs here are one out-lap, flying laps and an in-lap: 8 flying laps from 10
    p = out[out.session == "Practice 1"]
    assert (p["laps"] <= 8).all() and len(p) == 20
    # the track temperature is the mean over the stint's representative laps
    row = p.iloc[0]
    mine = w[(w.session == row.session) & (w.driver == row.driver)]
    mine = mine[~mine.pit_in & ~mine.pit_out & (mine.lap > 1)]
    assert row.track_temp_c == pytest.approx(mine.track_temp_c.mean(), abs=0.5)


def clean_dir(race_id: str) -> Path:
    path = REPO / "data" / "clean" / race_id
    if not (path / "manifest.json").exists():
        pytest.skip(f"needs the clean tables of {race_id} (make data)")
    return path


@pytest.mark.needs_cache
def test_long_runs_match_the_weekend_checks():  # counts from the 26 November checks
    monza, miami = clean_dir("2024_monza"), clean_dir("2024_miami")
    m = long_runs(
        RaceStore(monza).weekend_table("weekend_laps", Cut(race_id="2024_monza", lap=0)), LR
    )
    assert (
        "HARD" not in set(m.compound)
        and (m[m.session == "Practice 2"].compound == "MEDIUM").sum() == 13
    )
    i = long_runs(
        RaceStore(miami).weekend_table("weekend_laps", Cut(race_id="2024_miami", lap=0)), LR
    )
    assert (i[i.session == "Practice 1"].compound == "HARD").sum() == 9


# ---- feature_view --------------------------------------------------------------------------


def test_features_identical_on_both_paths(synthetic_race):  # Lab 11: one definition, no skew
    store = RaceStore(synthetic_race.root)
    for lap in (1, 10, synthetic_race.total_laps):
        cut = cut_of(synthetic_race, lap)
        pipeline = pd.read_parquet(synthetic_race.root / "features.parquet")
        if lap == synthetic_race.total_laps:
            pd.testing.assert_frame_equal(pipeline, feature_view(store, cut))
        assert feature_view(store, cut).lap.max() <= lap


def test_feature_view_columns_and_shape(synthetic_race):
    store = RaceStore(synthetic_race.root)
    fv = feature_view(store, cut_of(synthetic_race, 10))
    assert list(fv.columns) == [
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
    laps = store.table("laps", cut_of(synthetic_race, 10))
    assert len(fv) == len(laps) and fv.index.equals(pd.RangeIndex(len(fv)))
    assert fv[["driver", "lap"]].equals(
        laps[["driver", "lap"]].sort_values(["driver", "lap"]).reset_index(drop=True)
    )
    assert fv["is_clean_lap"].dtype == bool and fv["is_clean_lap"].any()
    assert fv["track_temp_c"].notna().all()
    assert fv["coasting_pct"].between(0, 100).all()


def test_feature_view_coasting_matches_the_function(synthetic_race):
    store = RaceStore(synthetic_race.root)
    cut = cut_of(synthetic_race, 5)
    fv = feature_view(store, cut)
    cd = store.table("car_data_clean", cut)
    one = cd[(cd.driver == "D03") & (cd.lap == 4)]
    got = fv[(fv.driver == "D03") & (fv.lap == 4)].coasting_pct.iloc[0]
    assert got == pytest.approx(coasting_pct(one))


def test_feature_view_without_car_data_has_nan_coasting(synthetic_race_factory):
    race = synthetic_race_factory(telemetry=False)
    fv = feature_view(RaceStore(race.root), cut_of(race, 6))
    assert "coasting_pct" in fv.columns and fv["coasting_pct"].isna().all()


def test_feature_view_reads_nothing_after_the_cut(synthetic_race, tmp_path, scramble_after):
    scrambled = scramble_after(synthetic_race.root, lap=8, out=tmp_path / "scr", seed=3)
    for lap in (3, 8):
        cut = cut_of(synthetic_race, lap)
        a = feature_view(RaceStore(synthetic_race.root), cut)
        b = feature_view(RaceStore(scrambled), cut)
        pd.testing.assert_frame_equal(a, b)
    # the later cut does differ, so the scramble was real
    cut = cut_of(synthetic_race, 12)
    a = feature_view(RaceStore(synthetic_race.root), cut)
    b = feature_view(RaceStore(scrambled), cut)
    assert not a.equals(b)


def test_feature_view_rows_do_not_change_when_the_cut_moves(synthetic_race):
    """Every column of a row is the same at every cut that shows it, is_clean_lap included, up to
    the final lap (so features.parquet holds no hindsight value for a row visible earlier)."""
    store = RaceStore(synthetic_race.root)
    key = ["driver", "lap"]
    final = feature_view(store, cut_of(synthetic_race, synthetic_race.total_laps)).set_index(key)
    for lap in (6, 8, 9, 12):
        early = feature_view(store, cut_of(synthetic_race, lap)).set_index(key)
        assert early["is_clean_lap"].any() and (~early["is_clean_lap"]).any()
        pd.testing.assert_frame_equal(early, final.loc[early.index])


def test_the_features_table_is_cut_with_the_same_rule(synthetic_race):
    """features.parquet (feature_view at the last lap) is cut by lap_end_s, which gives exactly
    feature_view at the cut: never a hindsight value."""
    store = RaceStore(synthetic_race.root)
    for lap in (0, 1, 8, synthetic_race.total_laps):
        cut = cut_of(synthetic_race, lap)
        pd.testing.assert_frame_equal(store.table("features", cut), feature_view(store, cut))


def test_feature_view_at_cut_zero_is_empty(synthetic_race):
    fv = feature_view(RaceStore(synthetic_race.root), cut_of(synthetic_race, 0))
    assert fv.empty and "is_clean_lap" in fv.columns


# ---- structure -----------------------------------------------------------------------------


def test_features_imports_only_core_and_data_and_never_get_telemetry():
    src = (REPO / "src" / "parc" / "features.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for n in names:
            if n.split(".")[0] == "parc":
                assert n.split(".")[1] in {"core", "data"}, n
            assert n.split(".")[0] not in {"fastf1", "requests", "httpx", "socket"}, n
    assert "get_telemetry(" not in src
    # no race, circuit, driver or lap-count constant
    for token in (str(int(TRACK_LENGTH_M)), "monza", "miami", "5793"):
        assert token not in src.lower()
