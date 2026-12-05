"""The synthetic generators are themselves checked: they must be realistic enough to test against and
independent of the code they check."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import synth
from parc.data.ingest import to_raw

FORBIDDEN = (
    "parc.data.eligibility",
    "parc.data.clean",
    "parc.data.store",
    "parc.data.quality",
    "parc.data.history",
    "parc.features",
    "parc.data.ingest",
)


def test_generators_import_none_of_the_code_they_check():
    tree = ast.parse(Path(synth.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
            imported.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
    assert not [m for m in imported if m.startswith(FORBIDDEN)]


def test_default_weekend_has_the_fastf1_columns_and_shape():
    raw = synth.synthetic_weekend()
    assert list(raw.sessions) == ["Practice 1", "Practice 2", "Practice 3", "Qualifying", "Race"]
    laps = raw.race.laps
    assert laps.Driver.nunique() == 20 and laps.Team.nunique() == 10
    assert laps.LapNumber.max() == 16
    for col in (
        "Time",
        "Driver",
        "DriverNumber",
        "LapTime",
        "LapNumber",
        "Stint",
        "PitOutTime",
        "PitInTime",
        "Sector1Time",
        "Sector2Time",
        "Sector3Time",
        "Sector1SessionTime",
        "Sector2SessionTime",
        "Sector3SessionTime",
        "SpeedI1",
        "SpeedI2",
        "SpeedFL",
        "SpeedST",
        "IsPersonalBest",
        "Compound",
        "TyreLife",
        "FreshTyre",
        "Team",
        "LapStartTime",
        "LapStartDate",
        "TrackStatus",
        "Position",
        "Deleted",
        "DeletedReason",
        "FastF1Generated",
        "IsAccurate",
    ):
        assert col in laps.columns, col
    assert (
        str(laps.LapTime.dtype) == "timedelta64[ns]"
        and laps.Compound.isin(["SOFT", "MEDIUM", "HARD"]).all()
    )
    assert set(laps.TrackStatus) <= {"1", "2", "4", "5", "6", "7"}
    assert laps.PitInTime.notna().sum() == laps.PitOutTime.notna().sum() >= 20  # a couple of stops
    # sectors add up to the lap time
    ok = laps.dropna(subset=["Sector1Time", "LapTime"])
    assert (
        (ok.Sector1Time + ok.Sector2Time + ok.Sector3Time - ok.LapTime).abs() < pd.Timedelta("2ms")
    ).all()
    w = raw.race.weather
    assert {
        "Time",
        "AirTemp",
        "Humidity",
        "Pressure",
        "Rainfall",
        "TrackTemp",
        "WindDirection",
        "WindSpeed",
    } <= set(w.columns)
    assert {"Time", "Status", "Message"} <= set(raw.race.track_status.columns)
    assert raw.race.total_laps_at_start == raw.race.scheduled_laps == 16
    # telemetry for the race only, in FastF1's columns
    assert len(raw.race.car_data) == 20 and len(raw.race.position_data) == 20
    car = next(iter(raw.race.car_data.values()))
    assert {"Date", "SessionTime", "Speed", "RPM", "nGear", "Throttle", "Brake", "DRS"} <= set(
        car.columns
    )
    pos = next(iter(raw.race.position_data.values()))
    assert {"Date", "SessionTime", "X", "Y", "Z", "Status"} <= set(pos.columns)
    assert all(not s.car_data for s in raw.sessions.values() if s.role != "race")


def test_the_option_names_of_the_plan_drive_the_weekend():
    wet = synth.synthetic_weekend(wet_race_laps=3).race.laps
    assert wet.Compound.eq("INTERMEDIATE").any()
    solo = synth.synthetic_weekend(inter_laps=2).race.laps
    assert solo[solo.Compound == "INTERMEDIATE"].Driver.nunique() == 1
    rain = synth.synthetic_weekend(rain_laps=5, inter_laps=0)
    assert (
        rain.race.weather.Rainfall.any()
        and not rain.race.laps.Compound.isin(["INTERMEDIATE", "WET"]).any()
    )
    assert synth.synthetic_weekend(red_flag=True).race.track_status.Status.eq("5").any()
    assert (~synth.synthetic_weekend().race.track_status.Status.eq("5")).all()
    short = synth.synthetic_weekend(laps_run=7, laps_at_start=9, n_teams=2).race
    assert short.laps.LapNumber.max() == 7 and short.total_laps_at_start == 9
    cut_before = synth.synthetic_weekend(
        laps_run=7, laps_scheduled=9, laps_at_start=7, n_teams=2
    ).race
    assert (
        cut_before.laps.LapNumber.max(),
        cut_before.total_laps_at_start,
        cut_before.scheduled_laps,
    ) == (7, 7, 9)
    missing = synth.synthetic_weekend(missing_laps_pct=40).race.laps
    assert 0.35 < missing.LapTime.isna().mean() < 0.45
    wet_p3 = synth.synthetic_weekend(wet_session="Practice 3")
    assert wet_p3.sessions["Practice 3"].laps.Compound.eq("INTERMEDIATE").any()
    assert wet_p3.sessions["Practice 3"].weather.Rainfall.all()
    assert not wet_p3.sessions["Practice 2"].laps.Compound.eq("INTERMEDIATE").any()
    assert wet_p3.race.laps.Compound.ne("INTERMEDIATE").all()


def test_planted_telemetry_faults():
    car = next(
        iter(
            synth.synthetic_weekend(
                throttle_104=3, frozen_samples=5, gaps_over_1s=2, n_teams=1
            ).race.car_data.values()
        )
    )
    assert (car.Throttle == 104).sum() == 3
    frozen = car[(car.Speed == 250.0) & (car.RPM == 11000.0)]
    assert len(frozen) == 5
    gaps = car.SessionTime.diff().dt.total_seconds()
    assert (gaps > 1.0).sum() == 2
    clean = next(iter(synth.synthetic_weekend(n_teams=1).race.car_data.values()))
    assert (clean.Throttle <= 100).all() and not (
        clean.SessionTime.diff().dt.total_seconds() > 1.0
    ).any()
    # no accidental frozen run in clean data: 3 equal consecutive speed and RPM samples never occur
    same = (clean.Speed.diff() == 0) & (clean.RPM.diff() == 0)
    assert not (same & same.shift(1, fill_value=False)).any()


def test_frozen_fixture_plants_five_samples_at_250():
    df = synth.frozen_car_data()
    assert ((df.Speed == 250.0) & (df.RPM == 11000.0)).sum() == 5 and len(df) == 40


def test_sprint_weekends_have_the_right_sessions():
    for fmt, names in (
        ("sprint_qualifying", ["Practice 1", "Sprint Qualifying", "Sprint", "Qualifying", "Race"]),
        ("sprint", ["Practice 1", "Qualifying", "Practice 2", "Sprint", "Race"]),
        ("sprint_shootout", ["Practice 1", "Qualifying", "Sprint Shootout", "Sprint", "Race"]),
    ):
        raw = synth.synthetic_weekend(event_format=fmt, n_teams=2)
        assert list(raw.sessions) == names
        assert raw.sessions["Sprint"].role == "sprint" and not raw.sessions["Sprint"].car_data


def test_frames_round_trip_through_to_raw():
    frames = synth.synthetic_frames(n_teams=2)
    cfg = synth.synthetic_race_config(n_teams=2)
    via_to_raw = to_raw(frames, cfg)
    direct = synth.synthetic_weekend(n_teams=2)
    assert list(via_to_raw.sessions) == list(direct.sessions)
    for name in direct.sessions:
        pd.testing.assert_frame_equal(via_to_raw.sessions[name].laps, direct.sessions[name].laps)
        assert set(via_to_raw.sessions[name].car_data) == set(direct.sessions[name].car_data)


def test_synthetic_race_writes_the_clean_tables(synthetic_race):
    root = synthetic_race.root
    names = {p.name for p in root.iterdir()}
    assert {
        "laps.parquet",
        "weekend_laps.parquet",
        "race_control.parquet",
        "weather.parquet",
        "results.parquet",
        "car_data_clean.parquet",
        "zones.parquet",
        "track_outline.parquet",
        "positions.parquet",
        "eligibility.json",
        "manifest.json",
        "meta.json",
    } <= names
    laps = pd.read_parquet(root / "laps.parquet")
    assert list(laps.columns)[:22] == synth.LAP_COLUMNS and "lap_end_s" in laps.columns
    assert laps.driver.nunique() == 20 and laps.lap.max() == synthetic_race.total_laps == 16
    w = pd.read_parquet(root / "weekend_laps.parquet")
    assert "race" not in set(w.role) and {"session", "role"} <= set(w.columns)
    assert json.loads((root / "eligibility.json").read_text())["race"] == "ok"
    manifest = json.loads((root / "manifest.json").read_text())
    assert "laps.parquet" in manifest["files"] and manifest["race_id"] == synthetic_race.race_id
    meta = json.loads((root / "meta.json").read_text())
    assert set(meta) == {"race_id", "race_date", "circuit_key", "layout_id"}
    assert meta["layout_id"] == "fixture@2022"


def test_synthetic_race_internal_consistency(synthetic_race):
    root = synthetic_race.root
    cd = pd.read_parquet(root / "car_data_clean.parquet")
    lap = cd[(cd.driver == "D01") & (cd.lap == 5)]
    assert lap.distance_m.max() == pytest.approx(synthetic_race.circuit.official_length_m, abs=5)
    assert set(cd.zone) == {"Z1", "Z2", "Z3"}
    assert (cd.throttle.dropna() <= 100).all() and not cd.frozen.any()
    laps = pd.read_parquet(root / "laps.parquet")
    pits = laps[laps.pit_in]
    assert pits.pit_lane_s.between(15, 25).all() and laps[~laps.pit_in].pit_lane_s.isna().all()
    # the retirement: the last car stops at 60 percent and is not running afterwards
    last = synthetic_race.last_lap["D20"]
    assert last < synthetic_race.total_laps
    assert "D20" in synthetic_race.running_at(last) and "D20" not in synthetic_race.running_at(
        last + 1
    )
    # leader_lap_end_s is the first car across the line
    for n in (1, 10, 16):
        assert synthetic_race.leader_lap_end_s(n) == laps[laps.lap == n].lap_end_s.min()
    pos = pd.read_parquet(root / "positions.parquet")
    assert {"driver", "lap", "session_time_s", "x_m", "y_m", "z_m"} == set(pos.columns)
    res = pd.read_parquet(root / "results.parquet")
    assert res.position.tolist() == list(range(1, 21)) and res.gap_s.iloc[0] == 0.0
    assert pd.read_parquet(root / "track_outline.parquet").columns.tolist() == [
        "x_m",
        "y_m",
        "z_m",
    ]


def test_scramble_changes_only_rows_after_the_cut_moment(synthetic_race, tmp_path):
    """The cut is a time cut: rows that happened after the leader's lap-8 end are scrambled, even
    a rival's lap-8 row and its car data; rows before it are untouched."""
    out = synth.scramble_after(synthetic_race.root, lap=8, out=tmp_path / "s", seed=1)
    t_cut = synthetic_race.cut_moment_s(8)
    laps = pd.read_parquet(synthetic_race.root / "laps.parquet")
    vis = synthetic_race.visible_laps(8)
    shown = set(zip(vis.driver, vis.lap, strict=True))
    time_col = {
        "laps": "lap_end_s",
        "positions": "session_time_s",
        "race_control": "time_s",
        "weather": "time_s",
    }
    for name in ("laps", "car_data_clean", "positions", "race_control", "weather"):
        a = pd.read_parquet(synthetic_race.root / f"{name}.parquet")
        b = pd.read_parquet(out / f"{name}.parquet")
        race = a.role.eq("race") if "role" in a.columns else pd.Series(True, index=a.index)
        if name in time_col:
            keep = ~race | (a[time_col[name]] <= t_cut)
            assert (b[~keep][time_col[name]] > t_cut).all()  # future rows stay in the future
        else:
            keep = pd.Series([k in shown for k in zip(a.driver, a.lap, strict=True)], index=a.index)
            pd.testing.assert_frame_equal(a[~keep][["driver", "lap"]], b[~keep][["driver", "lap"]])
        pd.testing.assert_frame_equal(a[keep], b[keep])
        assert not a[~keep].reset_index(drop=True).equals(b[~keep].reset_index(drop=True)), name
    # a rival's lap-8 row ends after the leader's: it is a future row and was scrambled
    assert ((laps.lap == 8) & (laps.lap_end_s > t_cut)).any()
    wa, wb = (pd.read_parquet(p / "weekend_laps.parquet") for p in (synthetic_race.root, out))
    pd.testing.assert_frame_equal(wa, wb)


def test_scramble_at_lap_zero_permutes_every_race_row_and_no_weekend_row(synthetic_race, tmp_path):
    out = synth.scramble_after(synthetic_race.root, lap=0, out=tmp_path / "s0", seed=2)
    wa, wb = (pd.read_parquet(p / "weekend_laps.parquet") for p in (synthetic_race.root, out))
    pd.testing.assert_frame_equal(wa, wb)
    la, lb = (pd.read_parquet(p / "laps.parquet") for p in (synthetic_race.root, out))
    assert not la.equals(lb)
    ra, rb = (pd.read_parquet(p / "results.parquet") for p in (synthetic_race.root, out))
    assert not ra.equals(rb)


def test_sprint_race_has_a_sprint_in_the_weekend_tables(synthetic_sprint_race):
    w = pd.read_parquet(synthetic_sprint_race.root / "weekend_laps.parquet")
    assert set(w.role) == {"practice", "sprint_qualifying", "sprint", "qualifying"}
    assert set(w[w.role == "sprint"].lap) == set(range(1, 7))


def test_a_wet_weekend_session_is_excluded_in_the_clean_eligibility(tmp_path):
    race = synth.synthetic_race(tmp_path / "r", wet_session="Practice 3", n_teams=2)
    elig = json.loads((race.root / "eligibility.json").read_text())
    assert elig["sessions"]["Practice 3"] == "excluded" and elig["race"] == "ok"
    assert "Practice 3" not in set(pd.read_parquet(race.root / "weekend_laps.parquet").session)


def test_history_fixtures(clean_root_three_seasons, clean_root_layout_change):
    metas = {
        p.name: json.loads((p / "meta.json").read_text())
        for p in sorted(clean_root_three_seasons.iterdir())
    }
    assert list(metas) == ["2022_monza", "2023_monza", "2024_monza"]
    assert {m["layout_id"] for m in metas.values()} == {"monza@2022"}
    assert [m["race_date"] for m in metas.values()] == ["2022-09-11", "2023-09-03", "2024-09-01"]
    laps = pd.read_parquet(clean_root_three_seasons / "2022_monza" / "laps.parquet")
    assert {"pit_in", "pit_lane_s", "track_status"} <= set(laps.columns) and laps.pit_in.sum() == 4
    changed = {
        p.name: json.loads((p / "meta.json").read_text())["layout_id"]
        for p in sorted(clean_root_layout_change.iterdir())
    }
    assert changed == {
        "2022_layout_fixture": "layout_fixture@2022",
        "2023_layout_fixture": "layout_fixture@2023",
    }
    for p in clean_root_layout_change.iterdir():
        assert (p / "eligibility.json").is_file() and (p / "manifest.json").is_file()
    cfg = synth.race_cfg("2023_layout_fixture")
    assert cfg.circuit_key == "layout_fixture" and np.asarray(cfg.sessions).size == 5
