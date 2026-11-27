"""RaceStore: the cut is enforced on every read, and it is a time cut. Builds its own tiny clean
directory.

The toy race: A leads; B crosses the line 30 s after A on every lap (so B's lap N ends after the
cut moment of lap N); laps are 100 s long from a start at 1000 s. B pits at the end of lap 2 and
leaves the pits during lap 3."""

import json

import numpy as np
import pandas as pd
import pytest

from parc.core import Cut
from parc.data.models import RaceNotEligible
from parc.data.store import RaceStore

RID = "9999_toy"
START = 1000.0
LAP = 100.0
B_BEHIND = 30.0


def leader_end(n: int) -> float:
    return START + LAP * n


def _write(root, eligibility="ok", total_laps=6):
    root.mkdir(parents=True)
    (root / "eligibility.json").write_text(json.dumps({"race": eligibility, "reasons": []}))
    (root / "manifest.json").write_text(json.dumps({"race_id": RID, "total_laps": total_laps}))
    laps = pd.DataFrame(
        {
            "driver": ["A", "B"] * total_laps,
            "lap": sorted(list(range(1, total_laps + 1)) * 2),
        }
    )
    laps["lap_end_s"] = leader_end(laps["lap"]) + np.where(laps["driver"] == "B", B_BEHIND, 0.0)
    laps["pit_in"] = (laps["driver"] == "B") & (laps["lap"] == 2)
    laps["pit_lane_s"] = np.where(laps["pit_in"], 21.0, np.nan)
    laps.to_parquet(root / "laps.parquet")
    pd.DataFrame({"driver": ["A", "B"], "position": [1, 2]}).to_parquet(root / "results.parquet")
    pd.DataFrame({"x_m": [0.0, 1.0]}).to_parquet(root / "track_outline.parquet")
    pd.DataFrame({"name": ["z1"]}).to_parquet(root / "zones.parquet")
    pd.DataFrame(
        {
            "session": ["P1", "P1", "Race", "Race"],
            "role": ["practice", "practice", "race", "race"],
            "lap": [1, 2, 1, 2],
            "driver": ["A"] * 4,
        }
    ).to_parquet(root / "weekend_laps.parquet")
    pd.DataFrame(
        {
            "session": ["P1", "Race", "Race", "Race"],
            "role": ["practice", "race", "race", "race"],
            "time_s": [10.0, 1050.0, leader_end(2) + 5.0, leader_end(5) - 1.0],
            "lap": [0, 1, 3, 5],
            "air": [1.0, 2.0, 3.0, 4.0],
        }
    ).to_parquet(root / "weather.parquet")
    pd.DataFrame(
        {
            "time_s": [900.0, leader_end(2) - 1.0, leader_end(2) + 1.0],
            "lap": [0, 2, 3],
            "message": ["GREEN LIGHT", "YELLOW", "SAFETY CAR DEPLOYED"],
        }
    ).to_parquet(root / "race_control.parquet")
    pd.DataFrame(
        {
            "driver": ["A", "B", "A", "B"],
            "lap": [2, 2, 2, 2],
            "session_time_s": [
                leader_end(2) - 1,
                leader_end(2) - 1,
                leader_end(2),
                leader_end(2) + 1,
            ],
            "x_m": [1.0, 2.0, 3.0, 4.0],
        }
    ).to_parquet(root / "positions.parquet")
    pd.DataFrame(
        {"driver": ["A", "B", "A", "B"], "lap": [2, 2, 3, 1], "speed_kmh": [1.0, 2.0, 3.0, 4.0]}
    ).to_parquet(root / "car_data_clean.parquet")


@pytest.fixture
def store(tmp_path):
    _write(tmp_path / RID)
    return RaceStore(tmp_path / RID)


def cut(lap: int) -> Cut:
    return Cut(race_id=RID, lap=lap)


def test_the_cut_moment_is_the_leaders_lap_end(store):
    assert store.cut_moment_s(cut(0)) is None
    for n in (1, 3, 6):
        assert store.cut_moment_s(cut(n)) == leader_end(n)


def test_a_lap_row_is_shown_once_it_has_ended(store):
    t = store.table("laps", cut(3))
    # A's laps 1-3 and B's laps 1-2: B's lap 3 ends 30 s after the leader's, so it is hidden
    assert sorted(zip(t.driver, t.lap, strict=True)) == [
        ("A", 1),
        ("A", 2),
        ("A", 3),
        ("B", 1),
        ("B", 2),
    ]
    assert (t.lap_end_s <= leader_end(3)).all()


def test_cut_zero_has_no_race_rows(store):
    for name in ("laps", "weather", "race_control", "positions", "car_data_clean"):
        assert store.table(name, cut(0)).empty, name


def test_timed_rows_are_cut_by_time_not_by_their_lap_label(store):
    rc = store.table("race_control", cut(2))
    # the safety car comes 1 s after the leader's lap-2 end: hidden, whatever its lap label
    assert rc.message.tolist() == ["GREEN LIGHT", "YELLOW"]
    w = store.table("weather", cut(2))
    assert w.session.tolist() == ["Race"] and w.time_s.max() <= leader_end(2)
    p = store.table("positions", cut(2))
    assert p.x_m.tolist() == [1.0, 2.0, 3.0]  # B's sample 1 s after the cut moment is hidden


def test_car_data_follows_its_lap_row(store):
    cd = store.table("car_data_clean", cut(2))
    # A's lap 2 ended at the cut moment; B's lap 2 ends 30 s later; A's lap 3 is in the future
    assert sorted(zip(cd.driver, cd.lap, strict=True)) == [("A", 2), ("B", 1)]
    cd3 = store.table("car_data_clean", cut(3))
    assert sorted(zip(cd3.driver, cd3.lap, strict=True)) == [("A", 2), ("A", 3), ("B", 1), ("B", 2)]


def test_pit_lane_time_waits_for_the_out_lap(store):
    """B's pit exit happens during its lap 3: the lap-2 pit_lane_s is hidden until lap 3 ends."""
    at3 = store.table("laps", cut(3)).set_index(["driver", "lap"])
    assert at3.loc[("B", 2), "pit_in"] and np.isnan(at3.loc[("B", 2), "pit_lane_s"])
    at4 = store.table("laps", cut(4)).set_index(["driver", "lap"])
    assert at4.loc[("B", 2), "pit_lane_s"] == 21.0


def test_results_hidden_before_the_last_lap(store):
    assert store.table("results", cut(5)).empty
    assert len(store.table("results", cut(6))) == 2


def test_outline_hidden_before_the_start(store):
    assert store.table("track_outline", cut(0)).empty
    assert len(store.table("track_outline", cut(1))) == 2


def test_a_cut_past_the_last_lap_is_refused(store):
    with pytest.raises(ValueError):
        store.table("laps", cut(7))


def test_mixed_tables_split_by_role(store):
    race = store.table("weather", cut(2))
    assert set(race.role) == {"race"}
    week = store.weekend_table("weather", cut(0))
    assert set(week.role) == {"practice"}


def test_weekend_table_has_no_race_rows_at_any_cut(store):
    for lap in (0, 3, 6):
        assert "race" not in set(store.weekend_table("weekend_laps", cut(lap)).role)


def test_weekend_only_table_cannot_be_read_as_a_race_table(store):
    with pytest.raises(ValueError):
        store.table("weekend_laps", cut(3))


def test_a_race_table_cannot_be_read_as_weekend(store):
    with pytest.raises(ValueError):
        store.weekend_table("laps", cut(3))


def test_cut_for_another_race_is_refused(store):
    with pytest.raises(ValueError):
        store.table("laps", Cut(race_id="other", lap=1))


@pytest.mark.parametrize("code", ["UNSUPPORTED_RACE_CONDITION", "INSUFFICIENT_DATA"])
def test_ineligible_race_raises_with_its_code(tmp_path, code):
    _write(tmp_path / RID, eligibility=code)
    s = RaceStore(tmp_path / RID)
    with pytest.raises(RaceNotEligible) as e:
        s.table("laps", Cut(race_id=RID, lap=1))
    assert e.value.code == code
    with pytest.raises(RaceNotEligible):
        s.weekend_table("weekend_laps", Cut(race_id=RID, lap=1))
