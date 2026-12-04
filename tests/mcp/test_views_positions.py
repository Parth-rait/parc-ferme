"""parc.mcp.views.position_samples (D69): the real position samples of every car between the end
of the leader's lap N-1 and the end of the leader's lap N, read at Cut(lap=N).

Synthetic races only (tests/synth.py, which never imports the code checked here). No network, no
model. The leak test scrambles every race row after the cut moment in a copy of the store and
requires byte-identical JSON (invariant 3).
"""

from __future__ import annotations

import json
import shutil

import numpy as np
import pandas as pd
import pytest

from parc.core import Cut
from parc.data.store import RaceStore
from parc.mcp import views
from parc.mcp.views import position_samples


def _dump(obj) -> str:
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def _cut(race, lap: int) -> Cut:
    return Cut(race_id=race.race_id, lap=lap)


def _ps(root, race, lap: int) -> dict:
    return position_samples(RaceStore(root), _cut(race, lap))


def _lap_end(race, lap: int) -> float:
    return float(race.laps.loc[race.laps.lap == lap, "lap_end_s"].min())


def _raw(root) -> pd.DataFrame:
    return pd.read_parquet(root / "positions.parquet")


def _window(race, lap: int) -> tuple[float, float]:
    """(start, end) of the window, computed here from the race's own tables."""
    end = _lap_end(race, lap)
    start = float(_raw(race.root)["session_time_s"].min()) if lap == 1 else _lap_end(race, lap - 1)
    return start, end


def _figures(obj, path="$"):
    if isinstance(obj, dict):
        if "evidence" in obj:
            yield path, obj
        for k, v in obj.items():
            yield from _figures(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _figures(v, f"{path}[{i}]")


def _copy_with_positions(race, tmp_path, edit) -> object:
    """A copy of the race whose positions table is `edit(positions)`."""
    root = tmp_path / race.race_id
    shutil.copytree(race.root, root)
    pos = _raw(root)
    edit(pos).reset_index(drop=True).to_parquet(root / "positions.parquet")
    return root


@pytest.fixture(scope="module")
def scrambled(synthetic_race, tmp_path_factory):
    import synth

    out = {}
    for lap in (0, 1, 2, 8, synthetic_race.total_laps):
        dst = tmp_path_factory.mktemp(f"pos_scr{lap}") / synthetic_race.race_id
        out[lap] = synth.scramble_after(synthetic_race.root, lap, dst, 11)
    return out


# ---- the leak test ------------------------------------------------------------------------


@pytest.mark.parametrize("lap", ["0", "1", "2", "8", "last"])
def test_identical_after_a_scramble_past_the_cut(synthetic_race, scrambled, lap):
    n = synthetic_race.total_laps if lap == "last" else int(lap)
    a = _ps(synthetic_race.root, synthetic_race, n)
    b = _ps(scrambled[n], synthetic_race, n)
    assert _dump(a) == _dump(b), f"position samples differ at lap {n} after a scramble"


def test_the_scramble_was_real(synthetic_race, scrambled):
    # at the next cut the scrambled samples are inside the window, so the answer must differ
    a = _ps(synthetic_race.root, synthetic_race, 9)
    b = _ps(scrambled[8], synthetic_race, 9)
    assert _dump(a) != _dump(b)


# ---- cut 0, cut 1, the last lap -----------------------------------------------------------


def test_cut_zero(synthetic_race):
    out = _ps(synthetic_race.root, synthetic_race, 0)
    assert out["drivers"] == []
    assert out["message"] == "race not started"
    assert out["lap"] == 0 and out["from_lap"] is None and out["cut_lap"] == 0
    assert out["window_start_s"] is None and out["window_end_s"] is None
    assert out["label"].endswith("[ex_ante]")


def test_cut_one_runs_from_the_race_start(synthetic_race):
    out = _ps(synthetic_race.root, synthetic_race, 1)
    start, end = _window(synthetic_race, 1)
    assert out["lap"] == 1 and out["from_lap"] == 0 and out["message"] is None
    assert out["window_start_s"]["figure"]["value"] == pytest.approx(start)
    assert out["window_end_s"]["figure"]["value"] == pytest.approx(end)
    drivers = sorted(set(_raw(synthetic_race.root)["driver"]))
    assert [d["driver"] for d in out["drivers"]] == drivers
    for d in out["drivers"]:
        t = [v[0] for v in d["samples"]["values"]]
        assert t[0] >= 0.0 and t[-1] <= end - start + 1e-9


def test_last_lap(synthetic_race):
    n = synthetic_race.total_laps
    out = _ps(synthetic_race.root, synthetic_race, n)
    start, end = _window(synthetic_race, n)
    assert out["lap"] == n and out["from_lap"] == n - 1
    assert out["drivers"]
    for d in out["drivers"]:
        for t, _x, _y in d["samples"]["values"]:
            assert 0.0 < t <= end - start + 1e-9


# ---- window, order, no interpolation ------------------------------------------------------


@pytest.mark.parametrize("lap", [1, 2, 8, 12])
def test_every_sample_is_a_raw_sample_inside_the_window_in_order(synthetic_race, lap):
    out = _ps(synthetic_race.root, synthetic_race, lap)
    start, end = _window(synthetic_race, lap)
    raw = _raw(synthetic_race.root)
    for d in out["drivers"]:
        mine = raw[raw.driver == d["driver"]]
        assert d["samples"]["columns"] == ["t_s", "x_m", "y_m"]
        values = d["samples"]["values"]
        assert values, d["driver"]
        t = np.array([v[0] for v in values])
        assert np.all(np.diff(t) > 0), "samples are in time order, no duplicate"
        lo = start if lap == 1 else np.nextafter(start, np.inf)
        assert np.all(start + t >= lo - 1e-6) and np.all(start + t <= end + 1e-6)
        if lap > 1:
            assert np.all(t > 0), "the window is open at its start"
        # no interpolation: each sample is a raw sample (time and place)
        for tt, x, y in values:
            hit = mine[np.isclose(mine["session_time_s"], start + tt, atol=1e-3)]
            assert len(hit) == 1, (d["driver"], tt)
            assert hit["x_m"].iloc[0] == pytest.approx(x, abs=0.006)
            assert hit["y_m"].iloc[0] == pytest.approx(y, abs=0.006)
        # with no downsampling every raw sample in the window is there
        inside = mine[(mine.session_time_s > start) | (lap == 1)]
        inside = inside[inside.session_time_s <= end]
        if d["stride"]["figure"]["value"] == 1:
            assert len(values) == len(inside) == d["raw_count"]["figure"]["value"]


def test_window_bounds_open_start_closed_end(synthetic_race, tmp_path):
    """A sample exactly at the end of lap N-1 belongs to the previous window; one exactly at the
    end of lap N belongs to this one."""
    lap = 5
    start, end = _window(synthetic_race, lap)

    def edit(pos):
        extra = pd.DataFrame(
            {
                "driver": ["D01", "D01"],
                "lap": [lap - 1, lap],
                "session_time_s": [start, end],
                "x_m": [1.0, 2.0],
                "y_m": [3.0, 4.0],
                "z_m": [0.0, 0.0],
            }
        )
        return pd.concat([pos, extra]).sort_values(["driver", "session_time_s"], kind="stable")

    root = _copy_with_positions(synthetic_race, tmp_path, edit)
    out = _ps(root, synthetic_race, lap)
    d01 = next(d for d in out["drivers"] if d["driver"] == "D01")["samples"]["values"]
    assert [0.0, 1.0, 3.0] not in d01
    assert d01[-1] == pytest.approx([end - start, 2.0, 4.0])


def test_gaps_are_marked_never_filled(synthetic_race, tmp_path):
    lap = 6
    start, end = _window(synthetic_race, lap)
    hole = (start + 20.0, start + 26.0)

    def edit(pos):
        cut_out = (
            (pos.driver == "D03") & (pos.session_time_s > hole[0]) & (pos.session_time_s < hole[1])
        )
        return pos[~cut_out]

    root = _copy_with_positions(synthetic_race, tmp_path, edit)
    out = _ps(root, synthetic_race, lap)
    d03 = next(d for d in out["drivers"] if d["driver"] == "D03")
    t = [v[0] for v in d03["samples"]["values"]]
    assert not any(hole[0] - start < x < hole[1] - start for x in t), "nothing inside the hole"
    assert len(d03["gaps_before"]) == 1
    i = d03["gaps_before"][0]
    assert t[i] - t[i - 1] > views.POSITION_GAP_S
    assert t[i - 1] < hole[0] - start + 1e-6 and t[i] > hole[1] - start - 1e-6
    others = [d for d in out["drivers"] if d["driver"] != "D03"]
    assert all(d["gaps_before"] == [] for d in others)


def test_downsampling_only_drops_samples(synthetic_race, tmp_path, monkeypatch):
    lap = 6
    start, _end = _window(synthetic_race, lap)
    hole = (start + 20.0, start + 26.0)

    def edit(pos):
        cut_out = (
            (pos.driver == "D03") & (pos.session_time_s > hole[0]) & (pos.session_time_s < hole[1])
        )
        return pos[~cut_out]

    root = _copy_with_positions(synthetic_race, tmp_path, edit)
    full = _ps(root, synthetic_race, lap)
    monkeypatch.setattr(views, "POSITION_MAX_SAMPLES", 10)
    small = _ps(root, synthetic_race, lap)
    for a, b in zip(full["drivers"], small["drivers"], strict=True):
        assert a["driver"] == b["driver"]
        raw_rows = [tuple(v) for v in a["samples"]["values"]]
        kept = [tuple(v) for v in b["samples"]["values"]]
        assert set(kept) <= set(raw_rows), "a kept sample is a raw sample"
        assert kept == sorted(kept)
        assert kept[0] == raw_rows[0] and kept[-1] == raw_rows[-1], "first and last are kept"
        n_gaps = len(a["gaps_before"])
        assert len(kept) <= 10 + 1 + 2 * n_gaps
        k = b["stride"]["figure"]["value"]
        assert k == -(-len(raw_rows) // 10) and k > 1
        assert b["raw_count"]["figure"]["value"] == len(raw_rows)
    # the gap is still marked, at the same pair of raw samples
    a3 = next(d for d in full["drivers"] if d["driver"] == "D03")
    b3 = next(d for d in small["drivers"] if d["driver"] == "D03")
    i, j = a3["gaps_before"][0], b3["gaps_before"][0]
    assert b3["samples"]["values"][j - 1 : j + 1] == a3["samples"]["values"][i - 1 : i + 1]
    assert len(b3["gaps_before"]) == 1


def test_no_position_table(synthetic_race, tmp_path):
    root = tmp_path / synthetic_race.race_id
    shutil.copytree(synthetic_race.root, root)
    (root / "positions.parquet").unlink()
    out = _ps(root, synthetic_race, 4)
    assert out["drivers"] == [] and out["message"] == "no position data for this race"


# ---- labels -------------------------------------------------------------------------------


def test_every_number_is_labelled(synthetic_race):
    out = _ps(synthetic_race.root, synthetic_race, 8)
    assert out["label"].endswith("[ex_ante]")
    n = 0
    for path, fig in _figures(out):
        n += 1
        assert fig["mode"] == "ex_ante", path
        assert fig["evidence"] in {"MEASURED", "INFERRED", "ASSUMED"}, path
        if fig["evidence"] != "MEASURED":
            assert fig.get("caveat"), path
    assert n > 20
    s = out["drivers"][0]["samples"]
    assert s["evidence"] == "MEASURED" and s["source"].startswith("positions")
    assert s["label"].endswith("[ex_ante]")
