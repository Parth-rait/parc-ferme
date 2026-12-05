"""parc.mcp.views: the cut-safe race-state and lap-comparison views behind the A4 MCP tools.

Synthetic races only (tests/synth.py, which never imports the code checked here). No network, no
model. The leak tests scramble every race row after the cut moment in a copy of the store and
require byte-identical JSON output.
"""

from __future__ import annotations

import json
import shutil

import pandas as pd
import pytest

from parc.core import Cut
from parc.data.models import RaceNotEligible
from parc.data.quality import QualityReport
from parc.data.store import RaceStore
from parc.features import coasting_pct, feature_view, positions_at_cut
from parc.mcp import views
from parc.mcp.views import LapNotVisible, compare_laps, race_state


def _dump(obj) -> str:
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def _leader(race, lap: int) -> str:
    rows = race.laps[race.laps.lap == lap].sort_values("lap_end_s")
    return str(rows.driver.iloc[0])


def _second(race, lap: int) -> str:
    rows = race.laps[race.laps.lap == lap].sort_values("lap_end_s")
    return str(rows.driver.iloc[1])


def _figures(obj, path="$"):
    """Every figure-like dict (one with an `evidence` key) in the output, with its path."""
    if isinstance(obj, dict):
        if "evidence" in obj:
            yield path, obj
        for k, v in obj.items():
            yield from _figures(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _figures(v, f"{path}[{i}]")


def _labelled(obj, path="$"):
    """Every {label, figure} pair in the output."""
    if isinstance(obj, dict):
        if set(obj) >= {"label", "figure"} and isinstance(obj["figure"], dict):
            yield path, obj
        for k, v in obj.items():
            yield from _labelled(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _labelled(v, f"{path}[{i}]")


@pytest.fixture(scope="module")
def scrambled8(synthetic_race, tmp_path_factory):
    import synth

    out = tmp_path_factory.mktemp("views_scr") / synthetic_race.race_id
    return synth.scramble_after(synthetic_race.root, 8, out, 5)


@pytest.fixture(scope="module")
def scrambled9(synthetic_race, tmp_path_factory):
    """Scrambled after the cut moment of compare_laps for selections up to lap 8: 8 + 1 = 9."""
    import synth

    out = tmp_path_factory.mktemp("views_scr9") / synthetic_race.race_id
    return synth.scramble_after(synthetic_race.root, 9, out, 5)


def _selections_at(race, lap: int) -> list[tuple[str, int]]:
    """Selections whose largest lap is `lap` (the cut is then lap + 1): the leader's lap `lap` and
    two earlier ones."""
    return [(_leader(race, lap), lap), (_second(race, lap), lap - 1), (_leader(race, 3), 3)]


# ---- race_state ---------------------------------------------------------------------------


def test_race_state_is_cut_safe(synthetic_race, scrambled8):
    a_store, b_store = RaceStore(synthetic_race.root), RaceStore(scrambled8)
    for lap in (0, 3, 8):
        for on in (False, True):
            cut = Cut(race_id=synthetic_race.race_id, lap=lap)
            a = race_state(a_store, cut, weekend_prior_on=on)
            b = race_state(b_store, cut, weekend_prior_on=on)
            assert _dump(a) == _dump(b), f"race_state differs at lap {lap} after a scramble"
    # the scramble was real: a later cut differs
    cut = Cut(race_id=synthetic_race.race_id, lap=12)
    late_a = race_state(a_store, cut, weekend_prior_on=False)
    late_b = race_state(b_store, cut, weekend_prior_on=False)
    assert _dump(late_a) != _dump(late_b)


def test_race_state_reads_feature_columns_through_feature_view(synthetic_race, monkeypatch):
    calls = []
    real = views.feature_view

    def spy(store, cut):
        calls.append(cut)
        return real(store, cut)

    monkeypatch.setattr(views, "feature_view", spy)
    store = RaceStore(synthetic_race.root)
    cut = Cut(race_id=synthetic_race.race_id, lap=8)
    out = race_state(store, cut, weekend_prior_on=False)
    assert calls == [cut]
    # the tower's lap time, tyre age and gap ahead are feature_view's own values (no skew)
    fv = feature_view(store, cut)
    last = fv.sort_values("lap").groupby("driver").tail(1).set_index("driver")
    for row in out["timing_tower"]["rows"]:
        ref = last.loc[row["driver"]]
        assert row["lap"]["figure"]["value"] == int(ref["lap"])
        assert row["last_lap_time"]["figure"]["value"] == pytest.approx(ref["lap_time_s"])
        assert row["tyre_age"]["figure"]["value"] == pytest.approx(ref["tyre_age"])


def test_race_state_contents_at_a_mid_race_cut(synthetic_race):
    store = RaceStore(synthetic_race.root)
    cut = Cut(race_id=synthetic_race.race_id, lap=8)
    out = race_state(store, cut, weekend_prior_on=False)
    assert out["race_id"] == synthetic_race.race_id and out["cut_lap"] == 8
    assert out["eligibility"]["race"] == "ok"
    tower = out["timing_tower"]
    assert tower["kind"] == "race"
    # the first row is the leader at the cut, on lap 8
    assert tower["rows"][0]["driver"] == _leader(synthetic_race, 8)
    assert tower["rows"][0]["lap"]["figure"]["value"] == 8
    # a car shown in the tower has no lap after the cut
    assert all(r["lap"]["figure"]["value"] <= 8 for r in tower["rows"])
    # positions equal positions_at_cut
    ref = positions_at_cut(store.table("positions", cut), store.table("laps", cut), cut)
    got = out["positions"]
    assert [p["driver"] for p in got["cars"]] == list(ref["driver"])
    assert got["cars"][0]["x_m"]["figure"]["evidence"] == "MEASURED"
    # stints, weather and track status are present
    assert out["stints"] and all(s["stints"] for s in out["stints"])
    assert out["weather"]["track_temp_c"]["figure"]["evidence"] == "MEASURED"
    assert out["track_status"]["code"]["figure"]["evidence"] == "MEASURED"
    assert "weekend_coverage" not in out or out["weekend_coverage"] is None


def _status_frame(codes_by_lap: dict[int, str], n_laps: int) -> pd.DataFrame:
    rows = []
    for lap in range(1, n_laps + 1):
        for i, d in enumerate(("AAA", "BBB")):  # AAA leads (earliest lap_end_s); BBB's code differs
            rows.append(
                {
                    "lap": lap,
                    "driver": d,
                    "lap_end_s": 90.0 * lap + i,
                    "track_status": codes_by_lap.get(lap, "1") if i == 0 else "2",
                }
            )
    return pd.DataFrame(rows)


def test_track_status_history_is_laps_one_to_cut_from_the_leader():
    cut = Cut(race_id="r", lap=6)
    out = views._track_status(
        _status_frame({3: "4", 4: "4", 6: "6"}, 9), cut
    )  # frame runs past cut
    assert [h["lap"] for h in out["history"]] == [1, 2, 3, 4, 5, 6]
    assert [h["code"] for h in out["history"]] == ["1", "1", "4", "4", "1", "6"]
    assert out["history"][2]["meaning"] == [views.TRACK_STATUS_MEANING["4"]]
    assert out["history_evidence"] == "MEASURED" and out["history_source"]
    assert out["code"]["figure"]["value"] == "6"


def test_track_status_history_is_empty_at_cut_zero():
    out = views._track_status(_status_frame({}, 3), Cut(race_id="r", lap=0))
    assert out["history"] == []


def test_track_status_at_the_cut_is_identical_whatever_happens_after():
    # two races identical up to lap 5; the second has a safety car from lap 6
    a = _status_frame({}, 10)
    b = _status_frame({6: "4", 7: "4", 8: "4"}, 10)
    cut = Cut(race_id="r", lap=5)
    assert _dump(views._track_status(a, cut)) == _dump(views._track_status(b, cut))
    # and the same when each frame is already cut-filtered
    assert _dump(views._track_status(a[a.lap <= 5], cut)) == _dump(
        views._track_status(b[b.lap <= 5], cut)
    )
    later = Cut(race_id="r", lap=7)
    assert _dump(views._track_status(a, later)) != _dump(views._track_status(b, later))


def test_race_state_at_cut_zero_shows_qualifying_labelled_as_qualifying(synthetic_race):
    store = RaceStore(synthetic_race.root)
    out = race_state(store, Cut(race_id=synthetic_race.race_id, lap=0), weekend_prior_on=False)
    tower = out["timing_tower"]
    assert tower["kind"] == "qualifying_classification"
    assert "qualifying" in tower["label"].lower()
    assert "not the starting grid" in tower["label"].lower()
    assert tower["rows"], "the qualifying classification is shown at cut 0"
    # ranked by best qualifying lap time
    best = [r["best_lap_time"]["figure"]["value"] for r in tower["rows"]]
    assert best == sorted(best)
    assert out["positions"]["cars"] == []
    assert out["positions"]["note"]
    assert out["stints"] == []


def test_weekend_coverage_only_when_the_prior_is_on(synthetic_race):
    store = RaceStore(synthetic_race.root)
    cut = Cut(race_id=synthetic_race.race_id, lap=5)
    off = race_state(store, cut, weekend_prior_on=False)
    on = race_state(store, cut, weekend_prior_on=True)
    assert off.get("weekend_coverage") is None
    cov = on["weekend_coverage"]
    assert cov is not None and cov["sessions"]
    roles = {s["role"] for s in cov["sessions"]}
    assert "practice" in roles


def test_ineligible_races_raise_race_not_eligible(strategy_clean_root):
    for race_id, code in (
        ("2024_wet_fixture", "UNSUPPORTED_RACE_CONDITION"),
        ("2024_thin_fixture", "INSUFFICIENT_DATA"),
    ):
        store = RaceStore(strategy_clean_root / race_id)
        with pytest.raises(RaceNotEligible) as e:
            race_state(store, Cut(race_id=race_id, lap=5), weekend_prior_on=False)
        assert str(e.value.code) == code
        with pytest.raises(RaceNotEligible):
            compare_laps(store, [("AAA", 2), ("BBB", 1)])


def test_every_figure_carries_a_mode_and_its_label_names_it(synthetic_race):
    store = RaceStore(synthetic_race.root)
    race = synthetic_race
    outs = [
        race_state(store, Cut(race_id=race.race_id, lap=lap), weekend_prior_on=True)
        for lap in (0, 8)
    ]
    outs.append(compare_laps(store, _selections_at(race, 8)))
    n = 0
    for out in outs:
        _dump(out)  # JSON-able, no NaN
        for path, fig in _figures(out):
            n += 1
            assert fig["mode"] == "ex_ante", path
            assert fig["evidence"] in {"MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED"}
            if fig["evidence"] != "MEASURED":
                assert fig.get("caveat"), path
        for path, lab in _labelled(out):
            assert "ex_ante" in lab["label"], path
    assert n > 50


# ---- compare_laps -------------------------------------------------------------------------


def test_compare_laps_is_cut_safe(synthetic_race, scrambled9):
    # selections up to lap 8: the cut is lap 9, so everything after the leader's end of lap 9 is
    # scrambled and the output must not change
    sels = _selections_at(synthetic_race, 8)
    a = compare_laps(RaceStore(synthetic_race.root), sels)
    assert a["cut_lap"] == 9
    b = compare_laps(RaceStore(scrambled9), sels)
    assert _dump(a) == _dump(b)


def test_compare_cut_lap_rule():
    assert views.compare_cut_lap([3, 8, 5], 16) == 9
    assert views.compare_cut_lap([16, 2], 16) == 16
    assert views.compare_cut_lap([15, 2], 16) == 16
    assert views.compare_cut_lap([1, 2], 16) == 3


def test_two_non_leaders_on_the_same_lap_can_be_compared(synthetic_race):
    store = RaceStore(synthetic_race.root)
    n = 5
    rows = synthetic_race.laps[synthetic_race.laps.lap == n].sort_values("lap_end_s")
    a, b = str(rows.driver.iloc[1]), str(rows.driver.iloc[2])  # neither led lap n
    out = compare_laps(store, [(a, n), (b, n)])
    assert out["cut_lap"] == n + 1
    assert [(s["driver"], s["lap"]) for s in out["selections"]] == [(a, n), (b, n)]


def test_a_rival_lap_ending_after_the_leaders_next_lap_is_still_refused(synthetic_race, tmp_path):
    import pandas as pd

    rid = synthetic_race.race_id
    root = tmp_path / rid
    shutil.copytree(synthetic_race.root, root)
    laps = pd.read_parquet(root / "laps.parquet")
    n = 5
    slow = str(
        synthetic_race.laps[synthetic_race.laps.lap == n].sort_values("lap_end_s").driver.iloc[3]
    )
    # the car runs two laps behind: its lap n ends after the leader's end of lap n + 1
    late = (laps["driver"] == slow) & (laps["lap"] >= n)
    laps.loc[late, "lap_end_s"] += 400.0
    laps.to_parquet(root / "laps.parquet")
    store = RaceStore(root)
    lead_next = float(laps.loc[laps["lap"] == n + 1, "lap_end_s"].min())
    assert float(laps.loc[(laps.driver == slow) & (laps.lap == n), "lap_end_s"].iloc[0]) > lead_next
    with pytest.raises(LapNotVisible):
        compare_laps(store, [(_leader(synthetic_race, n), n), (slow, n)])


def test_at_the_last_lap_a_non_leaders_last_lap_is_refused(synthetic_race):
    store = RaceStore(synthetic_race.root)
    last = synthetic_race.total_laps
    # the cut is capped at the race length, so only the leader's last lap is visible
    out_cap = views.compare_cut_lap([last], last)
    assert out_cap == last
    lead, second = _leader(synthetic_race, last), _second(synthetic_race, last)
    with pytest.raises(LapNotVisible):
        compare_laps(store, [(lead, last), (second, last)])
    with pytest.raises(LapNotVisible):
        compare_laps(store, [(lead, last - 1), (second, last)])


def test_compare_laps_contents(synthetic_race):
    store = RaceStore(synthetic_race.root)
    sels = _selections_at(synthetic_race, 8)
    out = compare_laps(store, sels)
    assert out["cut_lap"] == 9
    assert [(s["driver"], s["lap"]) for s in out["selections"]] == sels
    for s in out["selections"]:
        assert s["sectors"]["s2"]["figure"]["evidence"] == "MEASURED"
        assert s["speed_traps"]["speed_st"]["figure"]["unit"] == "km/h"
        assert s["trace_usable"] is True and s["fallback_reason"] is None
        tr = s["trace"]
        assert tr["distance_m"]["evidence"] == "INFERRED"
        assert tr["speed_kmh"]["evidence"] == "MEASURED"
        d = tr["distance_m"]["values"]
        assert len(d) == len(tr["speed_kmh"]["values"]) and d == sorted(d)
        zones = [z["zone"] for z in s["zones"]]
        assert zones == ["Z1", "Z2", "Z3"]
        assert s["zones"][0]["time_s"]["figure"]["evidence"] == "INFERRED"
    # coasting % is the shared function on the lap's clean car data
    cut = Cut(race_id=synthetic_race.race_id, lap=9)
    cd = store.table("car_data_clean", cut)
    drv, lap = sels[0]
    one = cd[(cd.driver == drv) & (cd.lap == lap)]
    got = out["selections"][0]["coasting_pct"]["figure"]["value"]
    assert got == pytest.approx(coasting_pct(one))


def test_unusable_trace_falls_back_to_sectors_only(synthetic_race):
    store = RaceStore(synthetic_race.root)
    sels = _selections_at(synthetic_race, 8)
    lc = pd.DataFrame(
        {
            "race_id": synthetic_race.race_id,
            "driver": [d for d, _ in sels],
            "lap": [n for _, n in sels],
            "share": [0.0, 0.5, 0.0],
        }
    )
    q = QualityReport(metrics=pd.DataFrame(), races={}, lap_corruption=lc)
    out = compare_laps(store, sels, quality=q)
    bad = out["selections"][1]
    assert bad["trace_usable"] is False
    assert bad["trace"] is None and bad["zones"] is None and bad["coasting_pct"] is None
    assert "sectors only" in bad["fallback_reason"]
    assert bad["sectors"]["s1"]["figure"]["evidence"] == "MEASURED"
    good = out["selections"][0]
    assert good["trace_usable"] is True and good["trace"] is not None


def test_no_car_data_falls_back_to_sectors(synthetic_race_factory):
    race = synthetic_race_factory(telemetry=False, n_teams=3)
    store = RaceStore(race.root)
    out = compare_laps(store, [(_leader(race, 6), 6), (_second(race, 5), 5)])
    for s in out["selections"]:
        assert s["trace"] is None and s["trace_usable"] is False and s["fallback_reason"]


@pytest.mark.parametrize("n", [0, 1, 5])
def test_selection_count_bounds(synthetic_race, n):
    store = RaceStore(synthetic_race.root)
    sels = [(d, 2) for d in synthetic_race.drivers[:n]]
    with pytest.raises(ValueError, match="2 to 4"):
        compare_laps(store, sels)


def test_four_selections_are_allowed(synthetic_race):
    store = RaceStore(synthetic_race.root)
    lead = _leader(synthetic_race, 3)
    sels = [(lead, 3)] + [(d, 2) for d in synthetic_race.drivers if d != lead][:3]
    out = compare_laps(store, sels)
    assert len(out["selections"]) == 4 and out["cut_lap"] == 4


def test_bad_selections_are_value_errors(synthetic_race):
    store = RaceStore(synthetic_race.root)
    lead = _leader(synthetic_race, 5)
    with pytest.raises(ValueError, match="duplicate"):
        compare_laps(store, [(lead, 5), (lead, 5)])
    with pytest.raises(ValueError, match="not in the race"):
        compare_laps(store, [(lead, 5), ("ZZZ", 4)])
    with pytest.raises(ValueError, match="laps"):
        compare_laps(store, [(lead, 5), (lead, synthetic_race.total_laps + 1)])
    with pytest.raises(ValueError):
        compare_laps(store, [(lead, 5), (lead, 0)])


def test_a_lap_not_visible_at_the_cut_moment_is_refused(synthetic_race):
    store = RaceStore(synthetic_race.root)
    # (the old rule refused this pair; the new rule shows it: see the refusal tests above)
    assert issubclass(LapNotVisible, ValueError)
    out = compare_laps(store, [(_leader(synthetic_race, 8), 8), (_second(synthetic_race, 8), 8)])
    assert out["cut_lap"] == 9


def test_a_retired_cars_lap_after_retirement_is_refused(synthetic_race):
    store = RaceStore(synthetic_race.root)
    retired = [d for d, n in synthetic_race.last_lap.items() if n < synthetic_race.total_laps - 1]
    assert retired
    drv = retired[0]
    last = synthetic_race.last_lap[drv]
    lap = last + 2
    with pytest.raises(ValueError):
        compare_laps(store, [(_leader(synthetic_race, lap), lap), (drv, last + 1)])


def test_ineligible_copy_raises(synthetic_race, tmp_path):
    root = tmp_path / synthetic_race.race_id
    shutil.copytree(synthetic_race.root, root)
    (root / "eligibility.json").write_text(
        json.dumps({"race": "UNSUPPORTED_RACE_CONDITION", "reasons": ["wet"], "sessions": {}}),
        encoding="utf-8",
    )
    store = RaceStore(root)
    with pytest.raises(RaceNotEligible):
        race_state(store, Cut(race_id=synthetic_race.race_id, lap=0), weekend_prior_on=True)


def test_weekend_coverage_uses_the_long_run_thresholds_it_is_given(synthetic_race, monkeypatch):
    store = RaceStore(synthetic_race.root)
    cut = Cut(race_id=synthetic_race.race_id, lap=5)
    seen = []
    real = views.long_runs
    monkeypatch.setattr(
        views, "long_runs", lambda wl, params: seen.append(params) or real(wl, params)
    )
    from parc.strategy.config import load_strategy_config

    given = load_strategy_config().weekend_params.long_runs.model_copy()
    race_state(store, cut, weekend_prior_on=True, long_runs_params=given)
    assert seen and seen[-1] is given
    seen.clear()
    race_state(store, cut, weekend_prior_on=True)  # no parameter: the configured default
    assert seen and seen[-1] == given
