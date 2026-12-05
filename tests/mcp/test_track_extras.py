"""parc.mcp.views `track_outline.sectors` and `track_outline.pit_lane` (D78 amendment).

Synthetic races only. The synthetic cars never leave the racing line, so the pit-lane tests plant
an off-line run into a copy of the store around the first stop's in-lap end. The leak test
scrambles every race row after the cut moment and requires byte-identical blocks (invariant 3).
"""

from __future__ import annotations

import json
import shutil

import numpy as np
import pandas as pd
import pytest

from parc.core import Cut
from parc.data.store import RaceStore
from parc.mcp.views import PIT_LANE_MIN_POINTS, PIT_LANE_OFF_TRACK_M, race_state

OFFSET_SCALE = 1.15


def _state(root, race, lap):
    store = RaceStore(root)
    return race_state(store, Cut(race_id=race.race_id, lap=lap), weekend_prior_on=False)


def _block(root, race, lap, key):
    return _state(root, race, lap)["track_outline"][key]


def _first_stop(race):
    laps = race.laps
    stops = laps[laps.pit_in & laps.pit_lane_s.notna()].sort_values("lap_end_s")
    return stops.iloc[0]


@pytest.fixture(scope="module")
def planted(synthetic_race, tmp_path_factory):
    """A copy whose first stopper's samples leave the line around its in-lap end."""
    root = tmp_path_factory.mktemp("track_extras") / synthetic_race.race_id
    shutil.copytree(synthetic_race.root, root)
    stop = _first_stop(synthetic_race)
    path = root / "positions.parquet"
    pos = pd.read_parquet(path)
    lane = float(stop.pit_lane_s)
    near = (
        (pos.driver == stop.driver)
        & (pos.session_time_s >= stop.lap_end_s - lane / 2)
        & (pos.session_time_s <= stop.lap_end_s + lane / 2)
    )
    assert near.sum() >= PIT_LANE_MIN_POINTS
    pos.loc[near, ["x_m", "y_m"]] *= OFFSET_SCALE  # moves them outward, across the line
    pos.to_parquet(path, index=False)
    return root, int(stop.lap), int(near.sum())


def test_sectors_shape_and_evidence(synthetic_race):
    ol = _state(synthetic_race.root, synthetic_race, 3)["track_outline"]
    sec = ol["sectors"]
    assert sec["evidence"] == "INFERRED" and sec["mode"] == "ex_ante"
    assert sec["label"] and sec["source"] and sec["caveat"]
    i1, i2 = sec["ends"]
    assert 0 < i1 < i2 < len(ol["outline"]["values"]) - 1
    assert isinstance(i1, int) and isinstance(i2, int)


def test_sectors_match_the_lap_one_sector_times(synthetic_race):
    sec = _block(synthetic_race.root, synthetic_race, 3, "sectors")
    laps = synthetic_race.laps
    lead = laps[laps.lap == 1].sort_values("lap_end_s").iloc[0]
    pos = pd.read_parquet(synthetic_race.root / "positions.parquet")
    one = pos[(pos.driver == lead.driver) & (pos.lap == 1)]
    t = one.session_time_s.to_numpy()
    want2 = lead.lap_end_s - lead.s3_s
    want1 = want2 - lead.s2_s
    assert t[sec["ends"][0]] == pytest.approx(want1, abs=1.0)
    assert t[sec["ends"][1]] == pytest.approx(want2, abs=1.0)


def test_both_blocks_are_null_at_cut_zero(synthetic_race):
    ol = _state(synthetic_race.root, synthetic_race, 0)["track_outline"]
    assert ol["sectors"] is None and ol["pit_lane"] is None


def test_pit_lane_is_null_without_an_off_line_run(synthetic_race):
    stop = _first_stop(synthetic_race)
    ol = _state(synthetic_race.root, synthetic_race, int(stop.lap) + 3)["track_outline"]
    assert ol["pit_lane"] is None and ol["sectors"] is not None


def test_pit_lane_is_null_before_any_stop_is_completed(planted, synthetic_race):
    root, in_lap, _ = planted
    assert _block(root, synthetic_race, in_lap - 1, "pit_lane") is None
    assert _block(root, synthetic_race, 1, "pit_lane") is None


def test_pit_lane_is_null_at_the_in_lap_before_the_out_lap_is_visible(synthetic_race, tmp_path):
    """At cut = the in-lap number the in-lap row is visible but the out-lap row, which ends after
    the in-lap end, is not, so the stop is not completed and the block is None. The planted run
    lies inside the in-lap: its 15 latest samples before the in-lap end are off the line, so they
    are visible at the cut.

    Mutation check: this test fails if `_track_pit_lane` read `laps` without the cut (for example
    `store.table("laps", Cut(race_id=cut.race_id, lap=store.total_laps))`). The out-lap end would
    then be visible, the 15 visible off-line samples would form a pit lane and `pit_lane` would be
    a non-None block.
    """
    stop = _first_stop(synthetic_race)
    in_lap, in_end, lane = int(stop.lap), float(stop.lap_end_s), float(stop.pit_lane_s)
    root = tmp_path / synthetic_race.race_id
    shutil.copytree(synthetic_race.root, root)
    path = root / "positions.parquet"
    pos = pd.read_parquet(path)
    before = (
        (pos.driver == stop.driver)
        & (pos.session_time_s < in_end)
        & (pos.session_time_s >= in_end - lane)
    )
    idx = pos[before].sort_values("session_time_s").index[-15:]
    assert len(idx) == 15 and (pos.loc[idx, "session_time_s"] < in_end).all()
    pos.loc[idx, ["x_m", "y_m"]] *= OFFSET_SCALE
    pos.to_parquet(path, index=False)
    assert _block(root, synthetic_race, in_lap, "pit_lane") is None


def test_pit_lane_shape_and_evidence(planted, synthetic_race):
    root, in_lap, n_planted = planted
    ol = _state(root, synthetic_race, in_lap + 3)["track_outline"]
    pl = ol["pit_lane"]
    assert pl is not None
    assert pl["evidence"] == "INFERRED" and pl["mode"] == "ex_ante" and pl["unit"] == "m"
    assert pl["label"] and pl["source"] and pl["caveat"]
    assert pl["columns"] == ol["outline"]["columns"]
    vals = pl["values"]
    assert PIT_LANE_MIN_POINTS <= len(vals) <= n_planted
    assert all(len(v) == len(pl["columns"]) for v in vals)
    track = np.asarray(ol["outline"]["values"])[:, :2]
    for v in vals:
        d = np.sqrt(((track - np.asarray(v[:2])) ** 2).sum(1)).min()
        assert d > PIT_LANE_OFF_TRACK_M


@pytest.mark.parametrize("key", ["sectors", "pit_lane"])
def test_blocks_are_identical_after_a_scramble_past_the_cut(
    planted, synthetic_race, tmp_path_factory, key
):
    import synth

    root, in_lap, _ = planted
    cut = in_lap + 3
    out = tmp_path_factory.mktemp(f"extras_scr_{key}") / synthetic_race.race_id
    scrambled = synth.scramble_after(root, cut, out, 13)
    a = _block(root, synthetic_race, cut, key)
    b = _block(scrambled, synthetic_race, cut, key)
    assert a is not None
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_pit_lane_ignores_laps_that_do_not_exist_yet(planted, synthetic_race, tmp_path):
    """A store holding only the rows visible at the cut gives the same two blocks."""
    root, in_lap, _ = planted
    cut = in_lap + 3
    t_cut = float(synthetic_race.laps[synthetic_race.laps.lap == cut].lap_end_s.min())
    short = tmp_path / synthetic_race.race_id
    shutil.copytree(root, short)
    laps = pd.read_parquet(short / "laps.parquet")
    laps = laps[laps.lap_end_s <= t_cut]
    laps.to_parquet(short / "laps.parquet", index=False)
    pos = pd.read_parquet(short / "positions.parquet")
    pos[pos.session_time_s <= t_cut].to_parquet(short / "positions.parquet", index=False)
    for key in ("sectors", "pit_lane"):
        a = _block(root, synthetic_race, cut, key)
        b = _block(short, synthetic_race, cut, key)
        assert a is not None and json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
