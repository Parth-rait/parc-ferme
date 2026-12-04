"""parc.mcp.views, the A5 dashboard additions to `race_state`: `gap_trace`, `pace_by_tyre_age`,
`track_outline` and `not_yet_timed`.

Synthetic races only (tests/synth.py, which never imports the code checked here). No network, no
model. The leak tests scramble every race row after the cut moment in a copy of the store and
require byte-identical JSON for each new key (invariant 3).
"""

from __future__ import annotations

import json
import shutil

import numpy as np
import pandas as pd
import pytest

from parc.core import Cut
from parc.data.store import RaceStore
from parc.features import feature_view, positions_at_cut
from parc.mcp.views import race_state

NEW_KEYS = ("gap_trace", "pace_by_tyre_age", "track_outline", "not_yet_timed")


def _dump(obj) -> str:
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def _leader(race, lap: int) -> str:
    rows = race.laps[race.laps.lap == lap].sort_values("lap_end_s")
    return str(rows.driver.iloc[0])


def _figures(obj, path="$"):
    if isinstance(obj, dict):
        if "evidence" in obj:
            yield path, obj
        for k, v in obj.items():
            yield from _figures(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _figures(v, f"{path}[{i}]")


def _state(store, race, lap):
    return race_state(store, Cut(race_id=race.race_id, lap=lap), weekend_prior_on=False)


def _pace_laps(out) -> list[int]:
    return [
        p["lap"]["figure"]["value"]
        for d in out["pace_by_tyre_age"]
        for s in d["stints"]
        for p in s["points"]
    ]


def _scrambled(race, tmp_path_factory, lap):
    import synth

    out = tmp_path_factory.mktemp(f"a5_scr{lap}") / race.race_id
    return synth.scramble_after(race.root, lap, out, 11)


@pytest.fixture(scope="module")
def scrambled(synthetic_race, tmp_path_factory):
    """Scrambled copies after the cut moments of laps 0, 1 and 8."""
    return {lap: _scrambled(synthetic_race, tmp_path_factory, lap) for lap in (0, 1, 8)}


# ---- scramble after the cut: one test per new key -----------------------------------------


@pytest.mark.parametrize("key", NEW_KEYS)
@pytest.mark.parametrize("lap", [0, 1, 8])
def test_new_key_is_identical_after_a_scramble_past_the_cut(synthetic_race, scrambled, key, lap):
    a = _state(RaceStore(synthetic_race.root), synthetic_race, lap)
    b = _state(RaceStore(scrambled[lap]), synthetic_race, lap)
    assert key in a
    assert _dump(a[key]) == _dump(b[key]), f"{key} differs at lap {lap} after a scramble"


@pytest.mark.parametrize("key", ["gap_trace", "pace_by_tyre_age"])
def test_the_scramble_was_real(synthetic_race, scrambled, key):
    # at a later cut the scrambled rows are visible, so the key must differ
    a = _state(RaceStore(synthetic_race.root), synthetic_race, 12)
    b = _state(RaceStore(scrambled[8]), synthetic_race, 12)
    assert _dump(a[key]) != _dump(b[key])


# ---- no lap after the cut -----------------------------------------------------------------


@pytest.mark.parametrize("lap", [1, 2, 5, 8, 12])
def test_no_lap_after_the_cut(synthetic_race, lap):
    out = _state(RaceStore(synthetic_race.root), synthetic_race, lap)
    laps = [p["lap"] for p in out["gap_trace"]]
    assert max(laps) == lap
    assert laps == sorted(laps) and len(set(laps)) == len(laps)
    assert all(v <= lap for v in _pace_laps(out))


def test_last_lap_of_the_race(synthetic_race):
    n = synthetic_race.total_laps
    out = _state(RaceStore(synthetic_race.root), synthetic_race, n)
    assert max(p["lap"] for p in out["gap_trace"]) == n


# ---- cut 0 --------------------------------------------------------------------------------


def test_cut_zero(synthetic_race):
    out = _state(RaceStore(synthetic_race.root), synthetic_race, 0)
    assert out["gap_trace"] == []
    assert out["pace_by_tyre_age"] == []
    tm = out["track_outline"]
    assert tm["outline"]["values"] == []
    assert tm["cars"] == []
    assert tm["message"] == "race not started"
    assert out["not_yet_timed"] == []
    # consistent with the positions block
    assert out["positions"]["cars"] == [] and out["positions"]["note"] == "race not started"


# ---- cut 1 --------------------------------------------------------------------------------


def test_cut_one(synthetic_race):
    store = RaceStore(synthetic_race.root)
    out = _state(store, synthetic_race, 1)
    lead = _leader(synthetic_race, 1)
    # the tower still lists only the leader
    assert [r["driver"] for r in out["timing_tower"]["rows"]] == [lead]
    # the others are listed as not yet timed, from the positions visible at the cut
    cut = Cut(race_id=synthetic_race.race_id, lap=1)
    pos = positions_at_cut(store.table("positions", cut), store.table("laps", cut), cut)
    seen = set(pos["driver"]) | set(pos.attrs["no_position"])
    expected = sorted(seen - {lead})
    assert expected, "the fixture has cars on lap 1 at the cut"
    assert out["not_yet_timed"] == expected
    assert lead not in out["not_yet_timed"]
    # gap trace: lap 1 only, the leader only
    assert [p["lap"] for p in out["gap_trace"]] == [1]
    assert [g["driver"] for g in out["gap_trace"][0]["gaps"]] == [lead]
    # lap 1 is never a clean lap: no pace points
    assert _pace_laps(out) == []
    # the outline (the leader's lap 1) and the cars are shown from cut 1
    tm = out["track_outline"]
    assert len(tm["outline"]["values"]) > 0
    assert tm["message"] is None
    assert tm["cars"] == out["positions"]["cars"] and tm["cars"]


# ---- contents -----------------------------------------------------------------------------


def test_gap_trace_values_are_feature_view_gaps(synthetic_race):
    store = RaceStore(synthetic_race.root)
    cut = Cut(race_id=synthetic_race.race_id, lap=8)
    out = race_state(store, cut, weekend_prior_on=False)
    fv = feature_view(store, cut)
    got = {
        (g["driver"], p["lap"]): (g["gap_to_leader"] or {}).get("figure", {}).get("value")
        for p in out["gap_trace"]
        for g in p["gaps"]
    }
    want = set(zip(fv["driver"], fv["lap"].astype(int), strict=True))
    assert set(got) == want
    for r in fv.itertuples(index=False):
        v = got[(r.driver, int(r.lap))]
        if r.gap_leader_s != r.gap_leader_s:  # NaN
            assert v is None
        else:
            assert v == pytest.approx(r.gap_leader_s)
    fig = out["gap_trace"][-1]["gaps"][0]["gap_to_leader"]["figure"]
    assert fig["evidence"] == "MEASURED" and fig["unit"] == "s" and fig["mode"] == "ex_ante"


def test_pace_points_are_the_clean_laps_of_feature_view(synthetic_race):
    store = RaceStore(synthetic_race.root)
    cut = Cut(race_id=synthetic_race.race_id, lap=12)
    out = race_state(store, cut, weekend_prior_on=False)
    fv = feature_view(store, cut)
    clean = fv[fv["is_clean_lap"].astype(bool)]
    want = {
        (str(r.driver), int(r.lap)): (float(r.tyre_age), float(r.lap_time_s), str(r.compound))
        for r in clean.itertuples(index=False)
    }
    got = {}
    for d in out["pace_by_tyre_age"]:
        for s in d["stints"]:
            comp = s["compound"]["figure"]["value"]
            for p in s["points"]:
                got[(d["driver"], p["lap"]["figure"]["value"])] = (
                    p["tyre_age"]["figure"]["value"],
                    p["lap_time"]["figure"]["value"],
                    comp,
                )
    assert want, "the fixture has clean laps by lap 12"
    assert got.keys() == want.keys()
    for k, (age, t, comp) in want.items():
        assert got[k][0] == pytest.approx(age)
        assert got[k][1] == pytest.approx(t)
        assert got[k][2] == comp


def test_track_outline_is_the_stores_outline(synthetic_race):
    store = RaceStore(synthetic_race.root)
    cut = Cut(race_id=synthetic_race.race_id, lap=8)
    out = race_state(store, cut, weekend_prior_on=False)
    ref = store.table("track_outline", cut)
    ol = out["track_outline"]["outline"]
    assert ol["columns"] == ["x_m", "y_m", "z_m"]
    assert ol["evidence"] == "MEASURED" and ol["mode"] == "ex_ante" and ol["unit"] == "m"
    want = ref[["x_m", "y_m", "z_m"]].to_numpy().tolist()
    assert len(ol["values"]) == len(want) > 0
    for got, ref_xyz in zip(ol["values"], want, strict=True):
        assert len(got) == 3
        assert got == pytest.approx(ref_xyz)


def test_track_outline_without_z_is_exactly_the_two_column_output(synthetic_race, tmp_path):
    root = tmp_path / "old_store"
    shutil.copytree(synthetic_race.root, root)
    path = root / "track_outline.parquet"
    full = pd.read_parquet(path)
    full[["x_m", "y_m"]].to_parquet(path, index=False)
    cut = Cut(race_id=synthetic_race.race_id, lap=8)
    ol = race_state(RaceStore(root), cut, weekend_prior_on=False)["track_outline"]["outline"]
    assert ol["columns"] == ["x_m", "y_m"]
    want = full[["x_m", "y_m"]].to_numpy()
    assert all(len(p) == 2 for p in ol["values"]) and len(ol["values"]) == len(want) > 0
    assert np.allclose(ol["values"], want)


def test_new_keys_label_every_number(synthetic_race):
    store = RaceStore(synthetic_race.root)
    for lap in (1, 8):
        out = _state(store, synthetic_race, lap)
        n = 0
        for key in NEW_KEYS:
            for path, fig in _figures(out[key], f"$.{key}"):
                n += 1
                assert fig["mode"] == "ex_ante", path
                assert fig["evidence"] in {"MEASURED", "INFERRED"}, path
                if fig["evidence"] != "MEASURED":
                    assert fig.get("caveat"), path
        assert n > 5
