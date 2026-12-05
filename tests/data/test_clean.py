"""parc.data.clean: build_clean and clean_car_data.

The synthetic tests compare the output with the clean tables tests/synth.py writes straight from
its own model (a second implementation). The needs_cache tests build Monza and Miami 2024 from the
real FastF1 cache into a temporary folder.
"""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import synth
from parc.core import Cut
from parc.data.clean import (
    Manifest,
    build_clean,
    clean_car_data,
    frozen_mask,
    lap_track_status,
)
from parc.data.models import CircuitLengthMissing, EligibilityParams, RaceNotEligible
from parc.data.store import RaceStore
from parc.features import feature_view, lap_distance, positions_at_cut

REPO = Path(__file__).resolve().parents[2]
CACHE = REPO / "data" / "fastf1_cache"

# one set of options for the raw weekend and the reference tables, so both describe the same race
OPTS = dict(
    retirements={"D20": 9},
    sc_laps=(8, 9),
    vsc_laps=(12,),
    throttle_104=4,
    frozen_samples=5,
    gaps_over_1s=2,
)


def _kind(dtype) -> str:
    if pd.api.types.is_bool_dtype(dtype):
        return "bool"
    if pd.api.types.is_integer_dtype(dtype):
        return "int"
    if pd.api.types.is_float_dtype(dtype):
        return "float"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "datetime"
    return "object"


def _same_kinds(mine: pd.DataFrame, ref: pd.DataFrame, allow_null_object=()) -> None:
    assert list(mine.columns) == list(ref.columns)
    for c in ref.columns:
        a, b = _kind(mine[c].dtype), _kind(ref[c].dtype)
        if a != b and c in allow_null_object:  # an all-empty column: float or object
            assert mine[c].isna().all() or ref[c].isna().all()
            continue
        assert a == b, f"{c}: {mine[c].dtype} vs {ref[c].dtype}"


class Built:
    def __init__(self, tmp_path, build_circuit=None, raw=None, **opts):
        self.opts = {**OPTS, **opts}
        self.ref = synth.synthetic_race(tmp_path / "ref", **self.opts)
        self.raw = raw or synth.synthetic_weekend(**self.opts)
        self.race = self.ref.race
        self.circuit = build_circuit or self.ref.circuit.model_copy(
            update={"sector_bounds_m": None}
        )
        self.out = tmp_path / "clean"
        self.manifest = build_clean(self.raw, self.race, self.circuit, self.out)
        self.root = self.out / self.race.race_id

    def table(self, name):
        return pd.read_parquet(self.root / f"{name}.parquet")

    def ref_table(self, name):
        return pd.read_parquet(self.ref.root / f"{name}.parquet")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return Built(tmp_path_factory.mktemp("built"))


@pytest.fixture(scope="module")
def built_sprint(tmp_path_factory):
    return Built(tmp_path_factory.mktemp("built_sprint"), event_format="sprint_qualifying")


# ---- clean_car_data -----------------------------------------------------------------------


def test_frozen_spans_are_dropped(
    frozen_fixture,
):  # fixture plants a 5-sample frozen run at 250 km/h
    out = clean_car_data(frozen_fixture)
    assert out.frozen.sum() == 0 and len(out) == len(frozen_fixture) - 5
    assert (out.speed_kmh != 250.0).all()


def test_throttle_104_becomes_missing_and_other_values_stay():
    f = synth.frozen_car_data()
    f.loc[3:5, "Throttle"] = 104.0
    out = clean_car_data(f)
    assert out.throttle.isna().sum() == 3
    assert (out.throttle.dropna() <= 100).all() and (out.throttle.dropna() == 80.0).all()


def test_frozen_rule_needs_three_samples_above_80_kmh():
    speed = np.array([200.0, 200.0, 150, 150, 150, 70, 70, 70, 70, 120])
    rpm = np.full(len(speed), 9000.0)
    mask = frozen_mask(speed, rpm)
    assert mask.tolist() == [False, False, True, True, True, False, False, False, False, False]
    rpm[3] = 9100.0  # RPM moves: not frozen
    assert not frozen_mask(speed, rpm).any()


def test_track_status_of_a_lap_with_several_codes():
    assert lap_track_status("1") == "1"
    assert lap_track_status("12") == "2"
    assert lap_track_status("124") == "4"
    assert lap_track_status("41") == "4"
    assert lap_track_status("671") == "6"
    assert lap_track_status("71") == "7"
    assert lap_track_status("1245") == "5"
    assert lap_track_status(None) is None and lap_track_status(float("nan")) is None


# ---- eligibility and refusals -------------------------------------------------------------


@pytest.mark.parametrize(
    "opts", [dict(red_flag=True), dict(wet_race_laps=3), dict(laps_run=10, laps_at_start=16)]
)
def test_ineligible_race_writes_nothing(tmp_path, opts):
    raw = synth.synthetic_weekend(**opts)
    out = tmp_path / "clean"
    circuit = synth.synthetic_race(tmp_path / "ref", **opts).circuit
    with pytest.raises(RaceNotEligible) as exc:
        build_clean(raw, raw.config, circuit, out)
    assert str(exc.value.code) == "UNSUPPORTED_RACE_CONDITION"
    assert not out.exists() or not any(out.rglob("*"))


def test_missing_circuit_length_stops_and_writes_nothing(tmp_path):
    raw = synth.synthetic_weekend()
    ref = synth.synthetic_race(tmp_path / "ref")
    out = tmp_path / "clean"
    with pytest.raises(CircuitLengthMissing):
        build_clean(
            raw, raw.config, ref.circuit.model_copy(update={"official_length_m": None}), out
        )
    assert not out.exists() or not any(out.rglob("*"))


# ---- manifest and files -------------------------------------------------------------------


def test_manifest_hashes_match_the_files(built):
    on_disk = json.loads((built.root / "manifest.json").read_text())
    assert on_disk == built.manifest.model_dump()
    assert isinstance(built.manifest, Manifest)
    assert built.manifest.race_id == built.race.race_id and built.manifest.origin == "fastf1"
    assert built.manifest.total_laps == built.ref.total_laps
    names = {p.name for p in built.root.iterdir()}
    assert set(built.manifest.files) == names - {"manifest.json"}
    for name, digest in built.manifest.files.items():
        assert hashlib.sha256((built.root / name).read_bytes()).hexdigest() == digest
    assert {
        "laps.parquet", "weekend_laps.parquet", "race_control.parquet", "weather.parquet",
        "results.parquet", "zones.parquet", "car_data_clean.parquet", "track_outline.parquet",
        "positions.parquet", "quality_counts.parquet", "eligibility.json", "meta.json",
        "raw_quality.json",
    } <= names  # fmt: skip
    assert not list(built.out.glob("*.partial"))


def test_store_reads_the_built_race(built):
    store = RaceStore(built.root)
    assert store.total_laps == built.ref.total_laps and store.eligibility == "ok"
    laps = store.table("laps", Cut(race_id=built.race.race_id, lap=5))
    assert laps.lap.max() == 5


def test_meta_and_eligibility_json_follow_the_synthetic_schema(built):
    assert json.loads((built.root / "meta.json").read_text()) == json.loads(
        (built.ref.root / "meta.json").read_text()
    )
    mine = json.loads((built.root / "eligibility.json").read_text())
    ref = json.loads((built.ref.root / "eligibility.json").read_text())
    assert mine == ref
    assert list(mine["sessions"]) == built.race.sessions  # schedule order, the race last
    assert list(mine["sessions"])[-1] == "Race" and mine["session_reasons"] == {}


def test_raw_quality_json_lists_every_session(tmp_path):
    raw = synth.synthetic_weekend(**OPTS, misaligned_pct=3)
    raw.sessions["Practice 1"].repaired_stints = {"D03": 2}
    b = Built(tmp_path, raw=raw, misaligned_pct=3)
    q = json.loads((b.root / "raw_quality.json").read_text())
    assert list(q) == b.race.sessions
    assert all(set(v) == {"misaligned", "repaired_stints"} for v in q.values())
    assert q["Practice 1"]["repaired_stints"] == {"D03": 2}
    assert (
        q["Race"]["misaligned"] == raw.race.misaligned and sum(q["Race"]["misaligned"].values()) > 0
    )


def test_wet_practice_is_excluded_from_the_weekend_table(tmp_path):
    b = Built(tmp_path, wet_session="Practice 3")
    e = json.loads((b.root / "eligibility.json").read_text())
    assert e["sessions"]["Practice 3"] == "excluded" and e["session_reasons"]["Practice 3"] == "wet"
    assert e["race"] == "ok" and list(e["sessions"]) == b.race.sessions
    w = b.table("weekend_laps")
    assert "Practice 3" not in set(w.session) and {"Practice 1", "Practice 2"} <= set(w.session)


# ---- laps ---------------------------------------------------------------------------------


def test_laps_match_the_reference_tables(built):
    mine, ref = built.table("laps"), built.ref_table("laps")
    _same_kinds(mine, ref)
    assert len(mine) == len(ref)
    pd.testing.assert_frame_equal(mine, ref, check_dtype=False, atol=2e-3, rtol=0)
    assert list(mine.columns[:22]) == synth.LAP_COLUMNS and mine.columns[22] == "lap_end_s"


def test_neutralised_laps_carry_the_track_status_code(built):
    laps = built.table("laps")
    status = laps.groupby("lap").track_status.agg(lambda s: set(s))
    assert status[8] == {"4"} and status[9] == {"4"} and status[12] == {"6"} and status[5] == {"1"}


def test_pit_in_is_never_on_a_cars_last_lap(built):
    laps = built.table("laps")
    last = laps.groupby("driver").lap.transform("max")
    assert not laps[laps.pit_in & (laps.lap == last)].shape[0]
    assert built.table("laps").pit_in.sum() == built.ref_table("laps").pit_in.sum()
    pits = laps[laps.pit_in]
    assert pits.pit_lane_s.between(18, 22).all()


def test_gaps_come_from_lap_end_times(built):
    laps = built.table("laps")
    one = laps[laps.lap == 6].sort_values("position")
    assert one.gap_leader_s.iloc[0] == 0 and np.isnan(one.gap_ahead_s.iloc[0])
    assert np.allclose(np.diff(one.lap_end_s), one.gap_ahead_s.iloc[1:], atol=2e-3)
    assert (one.gap_ahead_s.dropna() >= 0).all()


def test_lap_one_time_is_recovered_when_the_feed_has_none(tmp_path):
    raw = synth.synthetic_weekend(**OPTS)
    raw.race.laps.loc[raw.race.laps.LapNumber == 1, "LapTime"] = pd.NaT
    b = Built(tmp_path, raw=raw)
    pd.testing.assert_series_equal(
        b.table("laps").query("lap == 1").lap_time_s.reset_index(drop=True),
        b.ref_table("laps").query("lap == 1").lap_time_s.reset_index(drop=True),
        atol=2e-3, rtol=0,
    )  # fmt: skip


# ---- weekend ------------------------------------------------------------------------------


def test_weekend_laps_have_no_race_rows_and_match_the_reference(built):
    mine, ref = built.table("weekend_laps"), built.ref_table("weekend_laps")
    assert "race" not in set(mine.role) and "Race" not in set(mine.session)
    _same_kinds(mine, ref)  # same columns, track_temp_c last
    assert len(mine) == len(ref)
    # in-laps at the end of a practice run have no later lap, so no pit lane time
    cols = [c for c in ref.columns if c != "pit_lane_s"]
    pd.testing.assert_frame_equal(mine[cols], ref[cols], check_dtype=False, atol=2e-3, rtol=0)


def test_weekend_laps_get_the_track_temperature_of_the_latest_weather_sample(built):
    mine = built.table("weekend_laps")
    expect = 38.0 + 0.003 * (60.0 * np.floor(mine.lap_end_s / 60.0))  # synth: a sample each minute
    assert np.allclose(mine.track_temp_c, expect, atol=1e-6)


def test_sprint_weekend_keeps_the_sprint_as_a_weekend_session(built_sprint):
    mine = built_sprint.table("weekend_laps")
    ref = built_sprint.ref_table("weekend_laps")
    assert {"sprint", "sprint_qualifying"} <= set(mine.role) and "race" not in set(mine.role)
    cols = [c for c in ref.columns if c != "pit_lane_s"]
    pd.testing.assert_frame_equal(mine[cols], ref[cols], check_dtype=False, atol=2e-3, rtol=0)
    assert mine[mine.role == "sprint"].position.notna().all()


# ---- race control, weather, results, zones -------------------------------------------------


def test_race_control_matches_the_reference(built):
    mine, ref = built.table("race_control"), built.ref_table("race_control")
    _same_kinds(mine, ref, allow_null_object=("sector", "racing_number", "flag", "scope"))
    assert len(mine) == len(ref)
    assert np.allclose(mine.time_s, ref.time_s, atol=1e-3)
    assert mine.lap.tolist() == ref.lap.tolist()
    assert mine.message.tolist() == ref.message.tolist()
    assert mine.lap.iloc[0] == 0  # before the start


def test_weather_matches_the_reference(built):
    mine, ref = built.table("weather"), built.ref_table("weather")
    _same_kinds(mine, ref)
    pd.testing.assert_frame_equal(mine, ref, check_dtype=False, atol=1e-6, rtol=0)
    wk = mine[mine.role != "race"]
    assert (wk.lap == 0).all() and (
        mine[(mine.role == "race") & (mine.time_s < 3600)].lap == 0
    ).all()


def test_results_are_derived_from_the_final_lap_times(built):
    mine, ref = built.table("results"), built.ref_table("results")
    _same_kinds(mine, ref)
    pd.testing.assert_frame_equal(mine, ref, check_dtype=False, atol=2e-3, rtol=0)
    assert {"driver", "team"} <= set(mine.columns) and mine.driver.is_unique
    assert mine.set_index("driver").loc["D20", "status"] == "Retired"


def test_zones_come_from_the_entered_config(built):
    mine, ref = built.table("zones"), built.ref_table("zones")
    _same_kinds(mine, ref)
    pd.testing.assert_frame_equal(mine, ref)


def test_zones_fall_back_to_corners_then_to_the_sectors(tmp_path):
    bare = synth.synthetic_race(tmp_path / "a").circuit.model_copy(
        update={"zones": None, "sector_bounds_m": None}
    )
    b = Built(tmp_path / "b", build_circuit=bare)
    z = b.table("zones")
    assert z.source.eq("INFERRED").all() and z.zone.tolist() == ["T1"]
    assert z.start_m.iloc[0] == 0 and z.end_m.iloc[-1] == bare.official_length_m

    raw = synth.synthetic_weekend(**OPTS)
    raw.race.circuit_info = None
    b2 = Built(tmp_path / "c", build_circuit=bare, raw=raw)
    z2 = b2.table("zones")
    assert z2.zone.tolist() == ["S1", "S2", "S3"] and z2.source.eq("sector_share").all()
    assert (
        np.isclose(z2.end_m.iloc[-1], bare.official_length_m) and z2.start_m.is_monotonic_increasing
    )


# ---- telemetry ----------------------------------------------------------------------------


def test_car_data_matches_the_reference(built):
    mine, ref = built.table("car_data_clean"), built.ref_table("car_data_clean")
    _same_kinds(mine, ref)
    assert len(mine) == len(ref)
    key = ["driver", "lap", "t_lap_s"]
    mine = mine.sort_values(key).reset_index(drop=True)
    ref = ref.sort_values(key).reset_index(drop=True)
    pd.testing.assert_frame_equal(mine, ref, check_dtype=False, atol=1e-3, rtol=0)


def test_throttle_104_frozen_spans_and_gaps_are_handled(built):
    cd = built.table("car_data_clean")
    assert (cd.throttle.dropna() <= 100).all() and cd.throttle.isna().sum() == 4 * 20
    assert not cd.frozen.any() and (cd.speed_kmh != 250.0).all()
    one = cd[(cd.driver == "D01") & (cd.lap == 3)]
    # the two planted gaps and the hole the frozen run leaves all stay holes: no sample is invented
    assert (one.t_lap_s.diff().dropna() > 1.0).sum() == 3
    assert one.distance_m.is_monotonic_increasing  # nothing interpolated, nothing folded back


def test_every_complete_lap_lands_on_the_official_length(built):
    cd = built.table("car_data_clean")
    top = cd.groupby(["driver", "lap"]).distance_m.max()
    assert np.allclose(top, built.circuit.official_length_m, atol=5)
    assert np.allclose(top, built.circuit.official_length_m, atol=1e-6)


@pytest.fixture(scope="module")
def built_sectors(tmp_path_factory):
    """The race built with the fixture circuit's sector bounds."""
    tmp = tmp_path_factory.mktemp("built_sectors")
    ref_circuit = synth.synthetic_race(tmp / "r").circuit
    assert ref_circuit.sector_bounds_m
    return Built(tmp / "b", build_circuit=ref_circuit)


def _integrate(t: np.ndarray, v: np.ndarray) -> np.ndarray:
    """An independent restatement of the integration: right rectangles from the lap start."""
    return np.cumsum(v / 3.6 * np.diff(np.concatenate([[0.0], t])))


def test_sectors_are_rescaled_to_the_entered_bounds(built_sectors):
    """Each sector is scaled to land on its bound at the sector-end time: the integrated distance
    at that time (between two samples, on the line joining them) maps exactly onto the bound."""
    b = built_sectors
    b1, b2 = b.circuit.sector_bounds_m
    length = b.circuit.official_length_m
    cd, laps = b.table("car_data_clean"), b.table("laps")
    for lap in (4, 5):
        row = laps[(laps.driver == "D01") & (laps.lap == lap)].iloc[0]
        one = cd[(cd.driver == "D01") & (cd.lap == lap)].sort_values("t_lap_s")
        t, d = one.t_lap_s.to_numpy(), one.distance_m.to_numpy()
        raw = _integrate(t, one.speed_kmh.to_numpy())
        e1, e2 = row.s1_s, row.s1_s + row.s2_s
        k1, k2 = np.interp([e1, e2], np.concatenate([[0.0], t]), np.concatenate([[0.0], raw]))
        s1, s2, s3 = t <= e1, (t > e1) & (t <= e2), t > e2
        np.testing.assert_allclose(d[s1], raw[s1] * b1 / k1, rtol=1e-9)
        np.testing.assert_allclose(d[s2], b1 + (raw[s2] - k1) * (b2 - b1) / (k2 - k1), rtol=1e-9)
        np.testing.assert_allclose(
            d[s3], b2 + (raw[s3] - k2) * (length - b2) / (raw[-1] - k2), rtol=1e-9
        )
        assert d[s1].max() <= b1 < d[s2].min() and d[s2].max() <= b2 < d[s3].min()
        assert d[-1] == pytest.approx(length, abs=1e-6)
    # lap 1 of a race has no sector 1 time: the whole lap is rescaled
    one = cd[(cd.driver == "D01") & (cd.lap == 1)].sort_values("t_lap_s")
    raw = _integrate(one.t_lap_s.to_numpy(), one.speed_kmh.to_numpy())
    np.testing.assert_allclose(one.distance_m, raw * length / raw[-1], rtol=1e-9)


def test_clean_distance_is_exactly_the_features_lap_distance(built_sectors):
    """H1: one definition of lap distance. car_data_clean.distance_m and
    parc.features.lap_distance (with the sector bounds and the laps table's sector times) agree
    bit for bit on every driver lap, lap 1 and the lap with planted gaps and frozen runs too."""
    b = built_sectors
    cd, laps = b.table("car_data_clean"), b.table("laps")
    sectors = laps[["driver", "lap", "s1_s", "s2_s"]]
    worst = 0.0
    for (_, _), one in cd.groupby(["driver", "lap"], sort=False):
        trace = one.merge(sectors, on=["driver", "lap"], how="left")
        got = lap_distance(trace, b.circuit.official_length_m, b.circuit.sector_bounds_m)
        worst = max(worst, float(np.max(np.abs(got - one.distance_m.to_numpy()))))
    assert worst == 0.0


def test_a_nan_speed_sample_is_dropped_from_the_integration_not_the_lap():
    t = np.arange(1, 61) * 1.0
    trace = pd.DataFrame(
        {"t_lap_s": t, "speed_kmh": np.full(60, 180.0), "s1_s": 20.0, "s2_s": 20.0}
    )
    holed = trace.copy()
    holed.loc[30, "speed_kmh"] = np.nan
    for bounds in (None, [900.0, 2100.0]):
        full = lap_distance(trace.drop(index=30), 3000.0, bounds)
        got = lap_distance(holed, 3000.0, bounds)
        np.testing.assert_array_equal(np.delete(got, 30), full)
        assert got[30] == got[29]  # the dropped sample keeps the last valid distance
    # a sector time missing (lap 1) or out of order falls back to the whole-lap rescale
    whole = lap_distance(trace, 3000.0)
    np.testing.assert_array_equal(
        lap_distance(trace.assign(s1_s=np.nan), 3000.0, [900.0, 2100.0]), whole
    )
    np.testing.assert_array_equal(
        lap_distance(trace.assign(s1_s=70.0), 3000.0, [900.0, 2100.0]), whole
    )


def test_outline_is_the_leaders_own_lap_one_or_empty(tmp_path):
    """Never another car's lap 1, which ends after the cut-1 moment."""
    raw = synth.synthetic_weekend(**OPTS)
    laps = raw.race.laps
    one = laps[laps.LapNumber == 1].sort_values("Time")
    leader = one.Driver.iloc[0]
    del raw.race.position_data[leader]
    b = Built(tmp_path, raw=raw)
    o = b.table("track_outline")
    assert o.empty and list(o.columns) == ["x_m", "y_m", "z_m"]
    assert o.dtypes.map(lambda d: d.kind).eq("f").all()
    store = RaceStore(b.root)
    assert store.table("track_outline", Cut(race_id=b.race.race_id, lap=1)).empty


def test_outline_carries_the_leaders_lap_one_height(built):
    o, pos = built.table("track_outline"), built.table("positions")
    laps = built.table("laps")
    first = laps[laps["lap"] == 1].dropna(subset=["lap_end_s"]).sort_values("lap_end_s")
    one = pos[(pos["driver"] == first["driver"].iloc[0]) & (pos["lap"] == 1)]
    assert list(o.columns) == ["x_m", "y_m", "z_m"] and len(o) == len(one) > 0
    np.testing.assert_allclose(o["z_m"].to_numpy(), one["z_m"].to_numpy())


def test_positions_and_outline_match_the_reference(built):
    mine, ref = built.table("positions"), built.ref_table("positions")
    _same_kinds(mine, ref)
    key = ["driver", "session_time_s"]
    pd.testing.assert_frame_equal(
        mine.sort_values(key).reset_index(drop=True),
        ref.sort_values(key).reset_index(drop=True),
        check_dtype=False, atol=1e-3, rtol=0,
    )  # fmt: skip
    o, oref = built.table("track_outline"), built.ref_table("track_outline")
    _same_kinds(o, oref)
    assert len(o) == len(oref) and np.allclose(o.to_numpy(), oref.to_numpy(), atol=1e-3)


def test_positions_are_decimetres_in_metres_and_rotated_by_the_circuit_rotation(tmp_path):
    raw = synth.synthetic_weekend(**OPTS)
    raw.race.circuit_info = {**raw.race.circuit_info, "rotation": 90.0}
    b = Built(tmp_path, raw=raw)
    mine = b.table("positions").sort_values(["driver", "session_time_s"]).reset_index(drop=True)
    ref = b.ref_table("positions").sort_values(["driver", "session_time_s"]).reset_index(drop=True)
    assert np.allclose(mine.x_m, -ref.y_m, atol=1e-3) and np.allclose(mine.y_m, ref.x_m, atol=1e-3)
    assert np.allclose(mine.z_m, ref.z_m, atol=1e-3)


def test_positions_drop_samples_with_no_fix_and_never_interpolate(tmp_path):
    raw = synth.synthetic_weekend(**OPTS)
    pos = raw.race.position_data["D01"]
    pos.loc[5:9, ["X", "Y", "Z"]] = 0.0
    b = Built(tmp_path, raw=raw)
    p = b.table("positions")
    one = p[p.driver == "D01"]
    assert len(one) == len(b.ref_table("positions").query("driver == 'D01'")) - 5
    assert not ((one.x_m == 0) & (one.y_m == 0) & (one.z_m == 0)).any()


def test_quality_counts_are_taken_from_the_raw_stream(built):
    q = built.table("quality_counts")
    assert list(q.columns) == [
        "driver", "lap", "n_samples_raw", "n_throttle_104", "n_frozen", "n_gap", "closure_error_pct",
    ]  # fmt: skip
    assert all(_kind(q[c].dtype) == "int" for c in q.columns[1:6] if c != "driver")
    laps = built.table("laps")
    assert len(q) == len(laps) and set(zip(q.driver, q.lap, strict=True)) == set(
        zip(laps.driver, laps.lap, strict=True)
    )
    on3 = q[q.lap == 3]
    assert (on3.n_throttle_104 == 4).all() and (on3.n_frozen == 5).all() and (on3.n_gap == 6).all()
    rest = q[q.lap != 3]
    assert (rest[["n_throttle_104", "n_frozen", "n_gap"]] == 0).all().all()
    assert (q.n_samples_raw > 100).all()
    # the raw count includes the planted samples; the clean table has lost the frozen run and the gaps
    cd = built.table("car_data_clean")
    clean_n = cd.groupby(["driver", "lap"]).size()
    got = q.set_index(["driver", "lap"]).n_samples_raw
    assert (got - clean_n).loc[("D01", 3)] == 5 and (got - clean_n).loc[("D01", 4)] == 0


def test_closure_error_is_the_raw_integrated_length_against_the_official_one(built):
    q = built.table("quality_counts").set_index(["driver", "lap"])
    car = built.raw.race.car_data["D01"]
    laps = built.raw.race.laps
    row = laps[(laps.Driver == "D01") & (laps.LapNumber == 5)].iloc[0]
    end = row.Time.total_seconds()
    start = row.LapStartTime.total_seconds()
    t = car.SessionTime.dt.total_seconds().to_numpy()
    sel = (t > start) & (t <= end)
    steps = np.diff(np.concatenate([[start], t[sel]]))
    length = float((car.Speed.to_numpy()[sel] / 3.6 * steps).sum())
    official = built.circuit.official_length_m
    assert q.loc[("D01", 5), "closure_error_pct"] == pytest.approx(
        abs(length - official) / official * 100, abs=1e-6
    )
    assert q.closure_error_pct.notna().all() and (q.closure_error_pct < 5).all()


def test_rebuilding_replaces_the_race_and_is_reproducible(tmp_path):
    b = Built(tmp_path)
    first = dict(b.manifest.files)
    again = build_clean(b.raw, b.race, b.circuit, b.out)
    assert again.files == first and not list(b.out.glob("*.partial"))


def test_no_car_data_means_no_telemetry_tables(tmp_path):
    ref = synth.synthetic_race(tmp_path / "ref", telemetry=False)
    raw = synth.synthetic_weekend(telemetry=False)
    out = tmp_path / "clean"
    m = build_clean(raw, raw.config, ref.circuit, out)
    names = set(m.files)
    assert "laps.parquet" in names and "car_data_clean.parquet" not in names
    assert "positions.parquet" not in names and "quality_counts.parquet" not in names


def test_build_clean_uses_the_eligibility_params_it_is_given(tmp_path):
    """H2: build_clean re-checks eligibility with the thresholds it is passed, not the defaults."""
    raw = synth.synthetic_weekend(missing_laps_pct=20)  # lap coverage 80 percent
    ref = synth.synthetic_race(tmp_path / "ref")
    with pytest.raises(RaceNotEligible):
        build_clean(raw, raw.config, ref.circuit, tmp_path / "a")  # default: 90 percent needed
    loose = EligibilityParams(min_lap_coverage=0.75)
    m = build_clean(raw, raw.config, ref.circuit, tmp_path / "b", params=loose)
    assert m.race_id == raw.config.race_id and (tmp_path / "b" / m.race_id).is_dir()


# ---- the knowledge cut is a time cut: two weekends that differ only after it ----------------

LEAK_N = 10  # the cut lap
STALLED = "D09"  # stops on the track after lap STALL_LAP; resumes after the cut in version B only
STALL_LAP = 6
LEAK_OPTS = dict(
    n_teams=5,
    retirements={"D10": 12, STALLED: STALL_LAP},
    sc_laps=(13, 14),
    vsc_laps=(),
    stops={"D01": [6], "D02": [7], "D03": [LEAK_N - 1], "D04": [11], "D05": [4, 12]},
    gaps_over_1s=2,  # two 2 s holes in every car's lap 3: lost samples are counted in a visible lap
)
RETIREE = "D03"  # pits at the end of lap N-1 (before the cut), retires on its out-lap after it
STORE_TABLES = (
    "laps", "race_control", "weather", "car_data_clean", "quality_counts", "positions",
    "track_outline", "results", "zones", "features",
)  # fmt: skip


def _td(seconds: float) -> pd.Timedelta:
    return pd.Timedelta(seconds=seconds)


def _plant_cut_traps(raw, n: int) -> None:
    """Plant, in `raw` (so in both versions), what a rule that reads across the cut would trip on.

    Both are on the leader's lap n, the only rival-free lap visible at cut n, and sit at its end:
    - its Stint is missing, so a stint number filled backwards would take the next lap's (which
      `_diverge_after` changes in version B only);
    - four car-data samples with identical speed and RPM straddle the lap end, two before and two
      after: a frozen run looked for across laps would drop the two inside lap n in version A,
      where the two after exist and equal them, and not in version B, where they are gone."""
    rs = raw.race
    own = ~rs.laps["FastF1Generated"].astype(bool)
    L = rs.laps[own]
    t_cut = L.loc[L.LapNumber == n, "Time"].min()
    leader = L.loc[(L.LapNumber == n) & (L.Time == t_cut), "Driver"].iloc[0]
    rs.laps.loc[(rs.laps.Driver == leader) & (rs.laps.LapNumber == n), "Stint"] = np.nan
    car = rs.car_data[leader]
    t = car.SessionTime.dt.total_seconds().to_numpy()
    k = int(np.flatnonzero(t <= t_cut.total_seconds())[-1])
    run = [k - 1, k, k + 1, k + 2]
    car.loc[run, "Speed"] = 210.0
    car.loc[run, "RPM"] = 10500.0
    race_wide = frozen_mask(car.Speed.to_numpy(float), car.RPM.to_numpy(float))
    assert race_wide[run].all() and race_wide.sum() == 4, "the planted run is one run of four"


def _denser_after(car: pd.DataFrame, cut_s: float, hole: int, factor: int = 4) -> pd.DataFrame:
    """`car` with its first `hole` samples after the cut removed (a gap that starts at the last
    sample before the cut) and `factor` times as many samples after it (the car's usual sample
    interval after the cut is `factor` times shorter). The new samples are interpolated, so no
    two neighbours share a speed and RPM."""
    t = car.SessionTime.dt.total_seconds().to_numpy()
    late = np.flatnonzero(t > cut_s)
    car = car.drop(index=car.index[late[:hole]]).reset_index(drop=True)
    late = car.SessionTime.dt.total_seconds().to_numpy() > cut_s
    pairs = np.flatnonzero(late[:-1] & late[1:])
    parts = [car]
    for j in range(1, factor):
        cur, nxt = (
            car.iloc[pairs].reset_index(drop=True),
            car.iloc[pairs + 1].reset_index(drop=True),
        )
        new = cur.copy()
        for col in ("SessionTime", "Time", "Date"):
            new[col] = cur[col] + (nxt[col] - cur[col]) * (j / factor)
        for col in ("Speed", "RPM"):
            new[col] = cur[col] + (nxt[col] - cur[col]) * (j / factor)
        parts.append(new)
    return pd.concat(parts, ignore_index=True).sort_values("SessionTime").reset_index(drop=True)


def _diverge_after(raw, n: int) -> tuple[object, dict]:
    """A copy of `raw` identical up to the cut moment of lap n (the leader's lap-n end) and
    different in every kind of raw event after it. Returns (raw_b, what was changed).

    `raw` carries the row FastF1 invents for the car STALLED, which stopped on the track and never
    resumed (version A). In the copy that car resumes after the cut, so FastF1 invents no row: a
    real lap 7 ends 20 s after the cut moment. `raw` also carries `_plant_cut_traps`. After the
    cut, in the copy: the leader's stint number changes (its stint number at the cut was missing),
    every car's car data is four times denser (so a race-wide sample interval differs) and the
    leader's samples right after the cut are missing (a gap that starts before the cut and ends
    after it, so what it lost is an event of the lap that has not ended)."""
    b = copy.deepcopy(raw)
    rs = b.race
    own = ~rs.laps["FastF1Generated"].astype(bool)
    assert not own.all(), "raw must carry the generated row of the stalled car"
    L = rs.laps[own].sort_values(["Driver", "LapNumber"]).copy()
    t_cut = L.loc[L.LapNumber == n, "Time"].min()
    future = L["Time"] > t_cut
    leader = L.loc[(L.LapNumber == n) & (L.Time == t_cut), "Driver"].iloc[0]

    # every lap that ends after the cut is 0.37 s slower, so every later end moves
    k = future.groupby(L["Driver"]).cumsum()
    end_shift = pd.to_timedelta(0.37 * k, unit="s")
    start_shift = pd.to_timedelta(0.37 * (k - 1).clip(lower=0), unit="s")
    for col in ("Time", "Sector3SessionTime"):
        L.loc[future, col] = L.loc[future, col] + end_shift[future]
    for col in ("LapStartTime", "Sector1SessionTime", "Sector2SessionTime"):
        L.loc[future, col] = L.loc[future, col] + start_shift[future]
    L.loc[future, "LapStartDate"] = L.loc[future, "LapStartDate"] + start_shift[future]
    for col in ("LapTime", "Sector3Time"):
        L.loc[future, col] = L.loc[future, col] + _td(0.37)
    L.loc[future, "SpeedFL"] += 3.0
    L.loc[future, "TrackStatus"] = "4"
    L.loc[future, "IsAccurate"] = False

    # a rival pits at the end of its lap n, after the cut, and runs a new compound to the end
    cands = L[
        (L.LapNumber == n)
        & (L.Time > t_cut + _td(3.0))
        & L.PitInTime.isna()
        & ~L.Driver.isin([leader, RETIREE])
    ]
    pitter = cands.Driver.iloc[0]
    mine = L.Driver == pitter
    in_lap = mine & (L.LapNumber == n)
    L.loc[in_lap, "PitInTime"] = L.loc[in_lap, "Time"] - _td(1.0)
    out_lap = mine & (L.LapNumber == n + 1)
    L.loc[out_lap, "PitOutTime"] = L.loc[in_lap, "PitInTime"].iloc[0] + _td(21.0)
    later = mine & (L.LapNumber > n)
    L.loc[later, "Stint"] += 1
    L.loc[(L.Driver == leader) & (L.LapNumber > n), "Stint"] += 1
    L.loc[later, "Compound"] = L.loc[later, "Compound"].map(
        lambda c: "HARD" if c != "HARD" else "MEDIUM"
    )
    L.loc[later, "TyreLife"] = L.loc[later, "LapNumber"] - n
    L.loc[later, "FreshTyre"] = True

    # the retiree left the pits before the cut and stops on its out-lap after it: that lap never
    # ends, and nothing of it after the cut is recorded
    gone = L.Driver == RETIREE
    first_future = L[gone & future].LapNumber.min()
    assert L.loc[gone & (L.LapNumber == n - 1), "PitInTime"].notna().all()
    assert L.loc[gone & (L.LapNumber == first_future), "PitOutTime"].le(t_cut).all()
    unfinished = gone & (L.LapNumber == first_future)
    for col in ("Time", "LapTime", "Sector3Time", "Sector3SessionTime", "SpeedFL"):
        L.loc[unfinished, col] = None
    for col in ("Sector1SessionTime", "Sector2SessionTime"):
        late = unfinished & (L[col] > t_cut)
        L.loc[late, col] = None
        L.loc[late, col.replace("SessionTime", "Time")] = None
    L = L[~(gone & (L.LapNumber > first_future))]
    rs.laps = L.sort_index()
    ta = rs.timing_app.loc[rs.laps.index].copy()
    ta["Time"], ta["LapTime"] = rs.laps["Time"], rs.laps["LapTime"]
    rs.timing_app = ta

    # the stalled car resumes after the cut: a real, timed lap that ends 20 s after it
    mine = rs.laps[rs.laps.Driver == STALLED].sort_values("LapNumber")
    last = mine.iloc[-1]
    assert int(last.LapNumber) == STALL_LAP and last.Time < t_cut - _td(30.0)
    begin = last.Time
    rs.laps = synth._appended(
        rs.laps,
        {
            **last.to_dict(),
            "LapNumber": last.LapNumber + 1.0,
            "LapStartTime": begin,
            "LapStartDate": synth.T0 + begin.to_pytimedelta(),
            "Time": t_cut + _td(20.0),
            "LapTime": t_cut + _td(20.0) - begin,
            "TyreLife": last.TyreLife + 1.0,
            "TrackStatus": "4",
            "IsAccurate": False,
        },
    ).sort_index()

    # car data and positions after the cut
    cut_s = t_cut.total_seconds()
    for code, car in rs.car_data.items():
        late = car.SessionTime.dt.total_seconds() > cut_s
        if code == RETIREE:
            rs.car_data[code] = car[~late].reset_index(drop=True)
            continue
        car.loc[late, "Speed"] *= 1.01
        car.loc[late, "RPM"] += 25.0
        car.loc[late, "Throttle"] = (car.loc[late, "Throttle"] - 1.0).clip(lower=0.0)
        rs.car_data[code] = _denser_after(car, cut_s, hole=3 if code == leader else 0)
    for code, pos in rs.position_data.items():
        late = pos.SessionTime.dt.total_seconds() > cut_s
        if code == RETIREE:  # parked where it was at the cut
            last = pos.loc[~late, ["X", "Y", "Z"]].iloc[-1]
            for col in ("X", "Y", "Z"):
                pos.loc[late, col] = last[col]
        else:
            pos.loc[late, "X"] += 300.0

    # race control and track status: a safety car just after the cut, a track clear later, and
    # every later message reworded
    wall = synth.T0 + timedelta(seconds=cut_s)
    rc = rs.race_control.copy()
    rc.loc[pd.to_datetime(rc.Time) > wall, "Message"] += " (B)"
    extra = pd.DataFrame(
        {
            "Time": [wall + timedelta(seconds=3.0), wall + timedelta(seconds=150.0)],
            "Category": ["SafetyCar", "Flag"],
            "Message": ["SAFETY CAR DEPLOYED", "TRACK CLEAR"],
            "Status": [None, None],
            "Flag": [None, "CLEAR"],
            "Scope": ["Track", "Track"],
            "Sector": [None, None],
            "RacingNumber": [None, None],
            "Lap": [n + 1, n + 2],
        }
    )
    rs.race_control = pd.concat([rc, extra], ignore_index=True).sort_values("Time", kind="stable")
    ts = rs.track_status.copy()
    ts = pd.concat(
        [
            ts,
            pd.DataFrame(
                {
                    "Time": [t_cut + _td(3.0), t_cut + _td(150.0)],
                    "Status": ["4", "1"],
                    "Message": ["SCDeployed", "AllClear"],
                }
            ),
        ],
        ignore_index=True,
    ).sort_values("Time", kind="stable")
    rs.track_status = ts.reset_index(drop=True)

    # weather after the cut: warmer, and raining (still on slicks)
    w = rs.weather.copy()
    late = w.Time > t_cut
    w.loc[late, "TrackTemp"] += 2.0
    w.loc[late, "AirTemp"] += 1.0
    w.loc[late, "Rainfall"] = True
    rs.weather = w
    return b, {"t_cut": cut_s, "pitter": pitter, "leader": leader}


def _build_with_features(raw, race, circuit, out: Path) -> RaceStore:
    from parc.data.clean import rehash_manifest

    m = build_clean(raw, race, circuit, out)
    store = RaceStore(out / m.race_id)
    view = feature_view(store, Cut(race_id=m.race_id, lap=store.total_laps))
    view.to_parquet(store.root / "features.parquet", index=False)
    rehash_manifest(store.root)
    return RaceStore(store.root)


@pytest.fixture(scope="module")
def diverged(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("diverged")
    ref = synth.synthetic_race(tmp / "ref", **LEAK_OPTS)
    circuit = ref.circuit  # with the sector bounds
    raw_a = synth.synthetic_weekend(**LEAK_OPTS)
    # the stalled car never resumes in A, so FastF1 adds its "retired on track" lap
    raw_a.race.laps = synth.with_generated_retired_lap(raw_a.race.laps, STALLED)
    _plant_cut_traps(raw_a, LEAK_N)
    raw_b, info = _diverge_after(raw_a, LEAK_N)
    a = _build_with_features(raw_a, ref.race, circuit, tmp / "a")
    b = _build_with_features(raw_b, ref.race, circuit, tmp / "b")
    return a, b, info


def test_every_read_at_the_cut_is_identical_when_only_the_future_differs(diverged):
    """The reviewer's time-based leak test: two weekends built from raw data that agree up to the
    cut moment of lap N and differ in every raw event after it (lap times, a rival's pit-in at the
    end of its lap N, a retirement, track status, a safety car and a track clear, weather and rain,
    car data, positions). Every store read and feature_view at cuts up to N are identical."""
    a, b, _ = diverged
    rid = a.race_id
    for lap in range(LEAK_N + 1):
        cut = Cut(race_id=rid, lap=lap)
        assert a.cut_moment_s(cut) == b.cut_moment_s(cut)
        for name in STORE_TABLES:
            pd.testing.assert_frame_equal(a.table(name, cut), b.table(name, cut), obj=name)
        pd.testing.assert_frame_equal(feature_view(a, cut), feature_view(b, cut))
        pa = positions_at_cut(a.table("positions", cut), a.table("laps", cut), cut)
        pb = positions_at_cut(b.table("positions", cut), b.table("laps", cut), cut)
        pd.testing.assert_frame_equal(pa, pb)
        assert pa.attrs == pb.attrs
        if lap >= STALL_LAP + 2:  # stopped for over 30 s and not moving: retired, in both
            assert pa.attrs["retired"].get(STALLED) == STALL_LAP
        pd.testing.assert_frame_equal(
            a.weekend_table("weekend_laps", cut), b.weekend_table("weekend_laps", cut)
        )


def test_the_two_weekends_really_differ_after_the_cut(diverged):
    a, b, info = diverged
    rid = a.race_id
    cut = Cut(race_id=rid, lap=LEAK_N)
    end = Cut(race_id=rid, lap=a.total_laps)
    assert not a.table("laps", end).equals(b.table("laps", end))
    assert not a.table("positions", end).equals(b.table("positions", end))
    rc_b = b.table("race_control", end)
    assert "SAFETY CAR DEPLOYED" in set(rc_b[rc_b.time_s > info["t_cut"]].message)
    # the rival's lap-N row ends after the leader's: hidden at cut N, a stop in B only
    p = info["pitter"]
    assert not ((a.table("laps", cut).driver == p) & (a.table("laps", cut).lap == LEAK_N)).any()
    lb = b.table("laps", end)
    la = a.table("laps", end)
    assert lb[(lb.driver == p) & (lb.lap == LEAK_N)].pit_in.all()
    assert not la[(la.driver == p) & (la.lap == LEAK_N)].pit_in.any()
    # the retiree's stop before the cut is a stop in both, whatever happened after it
    for s in (a, b):
        r = s.table("laps", cut)
        row = r[(r.driver == RETIREE) & (r.lap == LEAK_N - 1)]
        assert row.pit_in.all() and row.pit_lane_s.isna().all()  # its pit exit is in the out-lap
    assert RETIREE in set(
        positions_at_cut(b.table("positions", cut), b.table("laps", cut), cut).driver
    )
    full_a, full_b = (pd.read_parquet(s.root / "laps.parquet") for s in (a, b))
    assert full_b[full_b.driver == RETIREE].dropna(subset=["lap_end_s"]).lap.max() == LEAK_N - 1
    assert full_a[full_a.driver == RETIREE].lap.max() == a.total_laps
    # FastF1's invented lap is not in the tables (D60): A's stalled car ends at its last real lap
    assert full_a[full_a.driver == STALLED].lap.max() == STALL_LAP
    assert full_b[full_b.driver == STALLED].lap.max() == STALL_LAP + 1  # B's is a real, later lap
    assert full_b[full_b.driver == STALLED].lap_end_s.max() > info["t_cut"]


def _same_reads(a: RaceStore, b: RaceStore) -> None:
    """Every store read and feature_view of two builds is equal at every cut."""
    assert a.total_laps == b.total_laps
    for lap in range(a.total_laps + 1):
        cut = Cut(race_id=a.race_id, lap=lap)
        for name in STORE_TABLES:
            pd.testing.assert_frame_equal(a.table(name, cut), b.table(name, cut), obj=name)
        pd.testing.assert_frame_equal(feature_view(a, cut), feature_view(b, cut))
        pa = positions_at_cut(a.table("positions", cut), a.table("laps", cut), cut)
        pb = positions_at_cut(b.table("positions", cut), b.table("laps", cut), cut)
        pd.testing.assert_frame_equal(pa, pb)
        assert pa.attrs == pb.attrs
        pd.testing.assert_frame_equal(
            a.weekend_table("weekend_laps", cut), b.weekend_table("weekend_laps", cut)
        )


def test_a_car_with_no_timing_laps_gets_no_row_from_fastf1_inventing_its_lap_1(tmp_path):
    """FastF1 gives a car with no timing laps a lap 1 at the earliest time of the timing data. That
    row is not a lap: dropping it leaves the car with no rows, as if FastF1 had added nothing."""
    opts = dict(n_teams=6, retirements={"D10": 12}, stops={"D01": [6], "D02": [7]})
    ref = synth.synthetic_race(tmp_path / "ref", **opts)
    plain = synth.synthetic_weekend(**opts)
    crashed = "D07"
    keep = plain.race.laps.Driver != crashed
    plain.race.laps = plain.race.laps[keep]
    plain.race.timing_app = plain.race.timing_app[keep]
    with_row = copy.deepcopy(plain)
    drv = with_row.race.driver_info.set_index("Abbreviation").loc[crashed]
    with_row.race.laps = synth.with_generated_first_lap(
        with_row.race.laps, crashed, drv.DriverNumber, drv.TeamName, at_s=synth.RACE_START_S - 60.0
    )
    assert with_row.race.laps.FastF1Generated.sum() == 1
    circuit = ref.circuit
    a = _build_with_features(plain, ref.race, circuit, tmp_path / "a")
    b = _build_with_features(with_row, ref.race, circuit, tmp_path / "b")
    for s in (a, b):
        assert crashed not in set(pd.read_parquet(s.root / "laps.parquet").driver)
    _same_reads(a, b)


def test_generated_laps_of_a_sprint_are_not_in_the_weekend_tables(tmp_path):
    """A sprint is race-like, so FastF1 invents laps there too; they are not in `weekend_laps`."""
    opts = dict(event_format="sprint", n_teams=5, retirements={"D10": 12}, sprint_laps=6)
    ref = synth.synthetic_race(tmp_path / "ref", **opts)
    plain = synth.synthetic_weekend(**{**opts, "retirements": {"D10": 4}})
    sprint = plain.sessions["Sprint"]
    with_row = copy.deepcopy(plain)
    with_row.sessions["Sprint"].laps = synth.with_generated_retired_lap(sprint.laps, "D10")
    assert with_row.sessions["Sprint"].laps.FastF1Generated.sum() == 1
    a = build_clean(plain, ref.race, ref.circuit, tmp_path / "a")
    b = build_clean(with_row, ref.race, ref.circuit, tmp_path / "b")
    wa = pd.read_parquet(tmp_path / "a" / a.race_id / "weekend_laps.parquet")
    wb = pd.read_parquet(tmp_path / "b" / b.race_id / "weekend_laps.parquet")
    assert (wa.role == "sprint").any()
    pd.testing.assert_frame_equal(wa, wb)


# ---- a car that never completes a lap (B1) ---------------------------------------------------

CRASHER = "D08"
LAP1_OPTS = dict(
    n_teams=6,
    retirements={"D12": 12},
    sc_laps=(),
    vsc_laps=(),
    stops={"D01": [6], "D02": [7], "D03": [11]},
)


def _lap_one_stop_raws():
    """(raw_a, raw_b, t_cut1): B is a plain race. In A the car CRASHER stops one second after the
    leader completes lap 1 and never completes a lap: FastF1 gives it no timing laps, only the lap 1
    it invents; its position feed goes on from the parked spot and its car data stops."""
    raw_b = synth.synthetic_weekend(**LAP1_OPTS)
    raw_a = copy.deepcopy(raw_b)
    rs = raw_a.race
    t1 = rs.laps.loc[rs.laps.LapNumber == 1, "Time"].min().total_seconds()
    keep = rs.laps.Driver != CRASHER
    rs.laps, rs.timing_app = rs.laps[keep], rs.timing_app[keep]
    drv = rs.driver_info.set_index("Abbreviation").loc[CRASHER]
    rs.laps = synth.with_generated_first_lap(
        rs.laps, CRASHER, drv.DriverNumber, drv.TeamName, at_s=synth.RACE_START_S - 60.0
    )
    stop = t1 + 1.0
    car = rs.car_data[CRASHER]
    rs.car_data[CRASHER] = car[car.SessionTime.dt.total_seconds() <= stop].reset_index(drop=True)
    pos = rs.position_data[CRASHER]
    late = pos.SessionTime.dt.total_seconds() > stop
    parked = pos.loc[~late, ["X", "Y", "Z"]].iloc[-1]
    for col in ("X", "Y", "Z"):
        pos.loc[late, col] = parked[col]
    return raw_a, raw_b, t1


@pytest.fixture(scope="module")
def lap_one_stop(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("lap_one_stop")
    ref = synth.synthetic_race(tmp / "ref", **LAP1_OPTS)
    raw_a, raw_b, t1 = _lap_one_stop_raws()
    a = _build_with_features(raw_a, ref.race, ref.circuit, tmp / "a")
    b = _build_with_features(raw_b, ref.race, ref.circuit, tmp / "b")
    return a, b, t1


def test_a_car_that_stops_after_the_first_cut_and_never_completes_a_lap_is_the_same_at_cut_1(
    lap_one_stop,
):
    """Reviewer's B1. The car has no complete lap in the whole race, so it has no lap bounds; its
    position samples must still be written, from the race start, or the table at cut 1 shows 84
    fewer rows than when the car carries on (and the car is neither running nor retired)."""
    a, b, t1 = lap_one_stop
    rid = a.race_id
    assert CRASHER not in set(pd.read_parquet(a.root / "laps.parquet").driver)
    for lap in (0, 1):
        cut = Cut(race_id=rid, lap=lap)
        for name in STORE_TABLES:
            pd.testing.assert_frame_equal(a.table(name, cut), b.table(name, cut), obj=name)
        pd.testing.assert_frame_equal(feature_view(a, cut), feature_view(b, cut))
        pa = positions_at_cut(a.table("positions", cut), a.table("laps", cut), cut)
        pb = positions_at_cut(b.table("positions", cut), b.table("laps", cut), cut)
        pd.testing.assert_frame_equal(pa, pb)
        assert pa.attrs == pb.attrs
    cut1 = Cut(race_id=rid, lap=1)
    mine = a.table("positions", cut1).query("driver == @CRASHER")
    assert len(mine) > 40 and mine.lap.eq(1).all()  # samples from the start, labelled lap 1
    assert mine.session_time_s.max() <= a.cut_moment_s(cut1)
    pa = positions_at_cut(a.table("positions", cut1), a.table("laps", cut1), cut1)
    assert CRASHER in set(pa.driver) and CRASHER not in pa.attrs["retired"]  # still moving


def test_a_car_that_stopped_on_lap_one_is_retired_with_last_lap_zero(lap_one_stop):
    """Once the 30 s and 10 m rule applies, a car that never completed a lap is retired with last
    lap 0; the same car in a race where it carries on is running."""
    a, b, _ = lap_one_stop
    cut = Cut(race_id=a.race_id, lap=3)  # about 160 s after it stopped
    pa = positions_at_cut(a.table("positions", cut), a.table("laps", cut), cut)
    assert pa.attrs["retired"] == {CRASHER: 0} and CRASHER not in set(pa.driver)
    pb = positions_at_cut(b.table("positions", cut), b.table("laps", cut), cut)
    assert pb.attrs["retired"] == {} and CRASHER in set(pb.driver)


LATE_START_S = 4.0


def _same_at_cuts(a: RaceStore, b: RaceStore, laps=(0, 1)) -> None:
    for lap in laps:
        cut = Cut(race_id=a.race_id, lap=lap)
        for name in STORE_TABLES:
            pd.testing.assert_frame_equal(a.table(name, cut), b.table(name, cut), obj=name)
        pd.testing.assert_frame_equal(feature_view(a, cut), feature_view(b, cut))
        pa = positions_at_cut(a.table("positions", cut), a.table("laps", cut), cut)
        pb = positions_at_cut(b.table("positions", cut), b.table("laps", cut), cut)
        pd.testing.assert_frame_equal(pa, pb)
        assert pa.attrs == pb.attrs


def test_a_cars_position_rows_start_at_the_race_start_not_at_its_own_lap_one_start(tmp_path):
    """Version A: the car's lap 1 starts LATE_START_S after lights out and it completes the lap (the
    row is hidden at cut 1: it ends after the leader's). Version B: the same car stops just after
    cut 1 and has no timed lap, so there is no start of its own. Its rows at cuts 0 and 1 must be
    the same: they begin at the race start in both, never at a start only a completed lap has."""
    ref = synth.synthetic_race(tmp_path / "ref", **LAP1_OPTS)
    raw_a, raw_stop, t1 = _lap_one_stop_raws()  # raw_a: the car stops; raw_stop: it carries on
    late = copy.deepcopy(raw_stop)  # lap 1 starts late and is completed
    rs = late.race
    mine = (rs.laps.Driver == CRASHER) & (rs.laps.LapNumber == 1)
    assert mine.sum() == 1 and rs.laps.loc[mine, "Time"].iloc[0].total_seconds() > t1
    rs.laps.loc[mine, "LapStartTime"] += pd.Timedelta(seconds=LATE_START_S)
    rs.laps.loc[mine, "LapStartDate"] += pd.Timedelta(seconds=LATE_START_S)
    pos = rs.position_data[CRASHER].SessionTime.dt.total_seconds()
    in_gap = (pos > synth.RACE_START_S) & (pos <= synth.RACE_START_S + LATE_START_S)
    assert in_gap.sum() >= 2  # the samples a late begin would lose
    a = _build_with_features(late, ref.race, ref.circuit, tmp_path / "a")
    b = _build_with_features(raw_a, ref.race, ref.circuit, tmp_path / "b")
    assert CRASHER in set(pd.read_parquet(a.root / "laps.parquet").driver)
    assert CRASHER not in set(pd.read_parquet(b.root / "laps.parquet").driver)
    _same_at_cuts(a, b)
    first = a.table("positions", Cut(race_id=a.race_id, lap=1)).query("driver == @CRASHER")
    assert first.session_time_s.min() < synth.RACE_START_S + LATE_START_S


def test_samples_before_the_race_start_are_never_positions_or_outline(tmp_path):
    """Grid and formation-lap samples (here from 300 s before lights out, including pit-lane
    coordinates far from the track) are not in `positions`, not in the track outline, and change no
    read at any cut: position rows begin after the race start."""
    ref = synth.synthetic_race(tmp_path / "ref", **LAP1_OPTS)
    plain = synth.synthetic_weekend(**LAP1_OPTS)
    extra = copy.deepcopy(plain)
    for code, pos in extra.race.position_data.items():
        # the last one is stamped at lights out exactly: the instant itself is not a race sample
        tp = np.append(
            np.arange(synth.RACE_START_S - 300.0, synth.RACE_START_S, 1.7), synth.RACE_START_S
        )
        rows = pd.DataFrame(
            {
                "Date": [synth.T0 + timedelta(seconds=float(x)) for x in tp],
                "Status": "OnTrack",
                "X": 90000.0 + np.arange(len(tp)),  # nowhere near the 700 m ellipse
                "Y": -80000.0,
                "Z": 5.0,
                "Source": "pos",
                "Time": pd.to_timedelta(tp - tp[0], unit="s"),
                "SessionTime": pd.to_timedelta(tp, unit="s"),
            }
        )
        extra.race.position_data[code] = pd.concat([rows, pos], ignore_index=True)
    assert ((tp > synth.RACE_START_S - 60.0) & (tp < synth.RACE_START_S)).sum() > 20
    assert (tp == synth.RACE_START_S).sum() == 1
    a = _build_with_features(plain, ref.race, ref.circuit, tmp_path / "a")
    b = _build_with_features(extra, ref.race, ref.circuit, tmp_path / "b")
    for s in (a, b):
        pos = pd.read_parquet(s.root / "positions.parquet")
        assert pos.session_time_s.min() > synth.RACE_START_S
        assert pos.x_m.abs().max() < 1000.0 and pos.y_m.abs().max() < 1000.0
        out = pd.read_parquet(s.root / "track_outline.parquet")
        assert len(out) and out.x_m.abs().max() < 1000.0 and out.y_m.abs().max() < 1000.0
    pd.testing.assert_frame_equal(
        pd.read_parquet(a.root / "track_outline.parquet"),
        pd.read_parquet(b.root / "track_outline.parquet"),
    )
    _same_reads(a, b)


# ---- classification: FIA 90 percent of the winner's laps, rounded down (B2) -----------------


def _finishing_laps(leader_laps: int, others: dict[str, tuple[int, bool]]) -> pd.DataFrame:
    """Final-lap rows: W wins on `leader_laps`; each other car has (laps, running at the flag).
    A car running at the flag crosses the line after the winner on its last lap."""
    win_end = 100.0 * leader_laps
    rows = [{"driver": "W", "lap": leader_laps, "lap_end_s": win_end}]
    for i, (code, (n, running)) in enumerate(others.items()):
        end = win_end + 20.0 + i if running else 100.0 * n + 3.0 + i
        rows.append({"driver": code, "lap": n, "lap_end_s": end})
    return pd.DataFrame(rows)


@pytest.mark.parametrize(
    "leader, floor", [(71, 63), (53, 47), (52, 46), (51, 45)]
)  # the four real races whose last classified retirement sat on the rule
def test_a_retired_car_with_the_floor_of_90_percent_of_the_winners_laps_is_classified(
    leader, floor
):
    from parc.data.clean import _results_table

    laps = _finishing_laps(leader, {"AT": (floor, False), "BELOW": (floor - 1, False)})
    r = _results_table(laps, {}).set_index("driver")
    assert r.loc["AT", "status"] == "Retired" and bool(r.loc["AT", "classified"])
    assert not bool(r.loc["BELOW", "classified"])
    assert bool(r.loc["W", "classified"])


def test_a_lapped_car_still_running_is_classified_only_with_the_floor_of_90_percent():
    from parc.data.clean import _results_table

    laps = _finishing_laps(
        71,
        {"LAP1": (70, True), "AT": (63, True), "BELOW": (62, True), "FAR": (40, True)},
    )
    r = _results_table(laps, {}).set_index("driver")
    assert r.loc["LAP1", "status"] == "+1 Lap" and bool(r.loc["LAP1", "classified"])
    assert r.loc["AT", "status"] == "+8 Laps" and bool(r.loc["AT", "classified"])
    assert r.loc["BELOW", "status"] == "+9 Laps" and not bool(r.loc["BELOW", "classified"])
    assert not bool(r.loc["FAR", "classified"])


def test_the_classification_floor_is_exact_for_every_race_length():
    """Integer arithmetic on the rule: no float product such as 0.9 * 110 may tip a car over."""
    from parc.data.clean import _results_table

    for leader in range(10, 121):
        floor = (9 * leader) // 10
        laps = _finishing_laps(leader, {"AT": (floor, False), "BELOW": (floor - 1, False)})
        r = _results_table(laps, {}).set_index("driver")
        assert bool(r.loc["AT", "classified"]) and not bool(r.loc["BELOW", "classified"]), leader


# ---- survivors of the review's mutation run -----------------------------------------------------


def test_the_sector_share_zones_come_from_the_weekend_sessions_never_the_race(tmp_path):
    """Zones are visible at every cut. With no entered zones, corners or sector bounds they are cut
    at the share of the weekend sessions' median sector times; two races whose weekends agree and
    whose race laps do not must give the same zones."""
    bare = synth.synthetic_race(tmp_path / "ref").circuit.model_copy(
        update={"zones": None, "sector_bounds_m": None}
    )
    zones = []
    for i, share in enumerate((None, 0.6)):
        raw = synth.synthetic_weekend(**OPTS)
        raw.race.circuit_info = None
        if share is not None:  # the race's sector 1 is 60 percent of its laps
            laps = raw.race.laps
            laps["Sector1Time"] = laps["LapTime"] * share
            laps["Sector2Time"] = laps["LapTime"] * 0.1
            laps["Sector3Time"] = laps["LapTime"] * (0.9 - share)
        zones.append(Built(tmp_path / f"b{i}", build_circuit=bare, raw=raw).table("zones"))
    pd.testing.assert_frame_equal(zones[0], zones[1])
    length = bare.official_length_m
    assert zones[0].source.eq("sector_share").all()
    assert np.allclose(zones[0].end_m.iloc[:2] / length, [0.30, 0.68], atol=0.01)  # synth weekend


def test_a_pit_entry_on_a_lap_that_ends_after_the_leader_finished_is_not_a_stop(tmp_path):
    """The in-lap after the flag (the leader's own last lap, a rival's last lap) is the car driving
    to the pits, not a stop; a pit entry on a lap ended before the flag is, even on a car's last
    lap."""
    opts = dict(n_teams=6, retirements={"D12": 12}, sc_laps=(), vsc_laps=())
    ref = synth.synthetic_race(tmp_path / "ref", **opts)
    raw = synth.synthetic_weekend(**opts)
    L = raw.race.laps
    last = int(L.LapNumber.max())
    finish = L.loc[L.LapNumber == last, "Time"].min()
    leader = L.loc[(L.LapNumber == last) & (L.Time == finish), "Driver"].iloc[0]
    rival = L.loc[(L.LapNumber == last) & (L.Time > finish), "Driver"].iloc[0]
    raw.race.laps = L = L.copy()
    for code, lap in ((leader, last), (rival, last)):
        row = (L.Driver == code) & (L.LapNumber == lap)
        assert L.loc[row, "PitInTime"].isna().all()
        L.loc[row, "PitInTime"] = L.loc[row, "Time"] - pd.Timedelta(seconds=1.0)
    retiree = "D12"  # enters the pits on its last lap, long before the flag: a stop
    row = (L.Driver == retiree) & (L.LapNumber == 12)
    L.loc[row, "PitInTime"] = L.loc[row, "Time"] - pd.Timedelta(seconds=1.0)
    laps = Built(tmp_path / "b", raw=raw, build_circuit=ref.circuit).table("laps")
    flag = laps[laps.pit_in & (laps.lap == last) & laps.driver.isin([leader, rival])]
    assert flag.empty, flag[["driver", "lap"]]
    assert laps[(laps.driver == retiree) & (laps.lap == 12)].pit_in.all()


def test_a_missing_stint_number_is_carried_forward_never_back(tmp_path):
    """The first lap of a new stint with no Stint value keeps the previous stint's number: filling
    it backwards would use the next lap, which is a later row (the cut-time test plants the same
    thing at the leader's lap N)."""
    raw = synth.synthetic_weekend(**OPTS)
    L = raw.race.laps
    mine = L[L.Driver == "D01"].sort_values("LapNumber")
    first_of_stint_two = int(mine.loc[mine.Stint == 2, "LapNumber"].min())
    assert (mine.loc[mine.LapNumber == first_of_stint_two + 1, "Stint"] == 2).all()
    L.loc[(L.Driver == "D01") & (L.LapNumber == first_of_stint_two), "Stint"] = np.nan
    laps = Built(tmp_path, raw=raw).table("laps").query("driver == 'D01'").set_index("lap")
    assert laps.loc[first_of_stint_two - 1, "stint"] == 1
    assert laps.loc[first_of_stint_two, "stint"] == 1  # carried forward
    assert laps.loc[first_of_stint_two + 1, "stint"] == 2


# ---- a lap number with no timed lap (c) ---------------------------------------------------------


def test_a_missing_lap_number_does_not_shift_the_lap_labels_or_the_cut(tmp_path):
    """No car has a timed lap 7 (a hole in the numbering). A lap label is the lap after the last
    lap number whose leader end is known, so the labels are those of the full race, except that
    between the ends of laps 6 and 8 the lap in progress is 7 (the end of lap 7 is not known); a
    label counted by position in the list of ends would be one too low from there on. The cut
    moment of every lap that exists is unchanged; the cut at lap 7 names it."""
    gap = 7
    full = Built(tmp_path / "full")
    raw = synth.synthetic_weekend(**OPTS)
    keep = raw.race.laps.LapNumber != gap
    raw.race.laps, raw.race.timing_app = raw.race.laps[keep], raw.race.timing_app[keep]
    holed = Built(tmp_path / "holed", raw=raw)
    for name in ("race_control", "weather"):
        want = full.table(name).lap.where(lambda lap: lap != gap + 1, gap).tolist()
        assert holed.table(name).lap.tolist() == want, name
    assert (full.table("weather").lap == gap + 1).any()
    assert (holed.table("weather").lap == gap).any() and not (
        holed.table("weather").lap == gap + 1
    ).any()
    assert (holed.table("race_control").lap > gap + 1).any()
    store, store_full = RaceStore(holed.root), RaceStore(full.root)
    rid = holed.race.race_id
    for lap in range(holed.manifest.total_laps + 1):
        cut = Cut(race_id=rid, lap=lap)
        if lap == gap:
            with pytest.raises(ValueError, match=rf"lap {gap}\b"):
                store.cut_moment_s(cut)
        else:
            assert store.cut_moment_s(cut) == store_full.cut_moment_s(cut)


def test_the_cut_moment_of_a_lap_the_leader_did_not_time_is_the_earliest_time_of_the_rest(tmp_path):
    b = Built(tmp_path)
    laps = pd.read_parquet(b.root / "laps.parquet")
    n = 5
    rows = laps[laps.lap == n].sort_values("lap_end_s")
    laps.loc[rows.index[0], "lap_end_s"] = np.nan
    laps.to_parquet(b.root / "laps.parquet", index=False)
    cut = Cut(race_id=b.race.race_id, lap=n)
    assert RaceStore(b.root).cut_moment_s(cut) == float(rows.lap_end_s.iloc[1])


# ---- no weekend row is from after the race starts --------------------------------------------


def test_a_practice_session_after_the_race_start_is_refused_by_name(tmp_path):
    """The weekend tables are visible at every cut, so a weekend session whose laps end after the
    race's first lap starts (a mislabelled or mis-timed session) is an error naming it."""
    raw = synth.synthetic_weekend()
    ref = synth.synthetic_race(tmp_path / "ref")
    late = raw.sessions["Practice 3"]
    shift = pd.Timedelta(seconds=synth.RACE_START_S)  # ends after the race has started
    for col in (
        "Time",
        "LapStartTime",
        "Sector1SessionTime",
        "Sector2SessionTime",
        "Sector3SessionTime",
        "PitInTime",
        "PitOutTime",
    ):
        late.laps[col] = late.laps[col] + shift
    late.laps["LapStartDate"] = late.laps["LapStartDate"] + shift
    with pytest.raises(ValueError, match="Practice 3"):
        build_clean(raw, ref.race, ref.circuit, tmp_path / "out")
    assert not (tmp_path / "out" / ref.race.race_id).exists()
    assert not (tmp_path / "out" / f"{ref.race.race_id}.partial").exists()


def test_a_weekend_that_ends_before_the_race_starts_is_built(tmp_path):
    raw = synth.synthetic_weekend()
    ref = synth.synthetic_race(tmp_path / "ref")
    assert build_clean(raw, ref.race, ref.circuit, tmp_path / "out").race_id == ref.race.race_id


# ---- the real cache (needs data/fastf1_cache) -----------------------------------------------


def _build_real(tmp_path_factory, race_id):
    from parc.data.ingest import load_weekend
    from parc.data.sessions import circuit_for, load_circuits

    race = synth.race_cfg(race_id)
    circuit = circuit_for(race, load_circuits(REPO / "config" / "circuits.yaml"))
    raw = load_weekend(CACHE, race)
    out = tmp_path_factory.mktemp("real_" + race_id)
    build_clean(raw, race, circuit, out)
    return out / race_id, circuit


@pytest.fixture(scope="module")
def monza(tmp_path_factory):
    return _build_real(tmp_path_factory, "2024_monza")


@pytest.fixture(scope="module")
def miami(tmp_path_factory):
    return _build_real(tmp_path_factory, "2024_miami")


@pytest.mark.needs_cache
def test_monza_2024_top_five_from_clean_tables(monza):
    root, _ = monza
    r = RaceStore(root).table("results", Cut(race_id="2024_monza", lap=53))
    top = r.sort_values("position").head(5)
    assert top.driver.tolist() == ["LEC", "PIA", "NOR", "SAI", "HAM"]
    assert top.gap_s.round(3).tolist() == [0.0, 2.664, 6.153, 15.621, 22.820]


@pytest.mark.needs_cache
def test_monza_2024_pit_in_laps(monza):
    root, _ = monza
    laps = RaceStore(root).table("laps", Cut(race_id="2024_monza", lap=53))
    pits = laps[laps.pit_in].groupby("driver").lap.apply(sorted).to_dict()
    assert pits["LEC"] == [15] and pits["PIA"] == [16, 38] and pits["NOR"] == [14, 32]
    assert pits["SAI"] == [19] and pits["HAM"] == [15, 37]


@pytest.mark.needs_cache
def test_monza_throttle_104_is_missing(monza):
    root, _ = monza
    cd = RaceStore(root).table("car_data_clean", Cut(race_id="2024_monza", lap=53))
    assert (cd.throttle.dropna() <= 100).all() and cd.throttle.isna().any()
    q = pd.read_parquet(root / "quality_counts.parquet")
    assert q.n_throttle_104.sum() > 0


@pytest.mark.needs_cache
def test_monza_lap_distance_lands_on_the_official_length(monza):
    root, circuit = monza
    # the time cut: LEC was not leading lap 20, so its lap 20 is visible from cut 21, not 20
    hidden = RaceStore(root).table("car_data_clean", Cut(race_id="2024_monza", lap=20))
    assert hidden[(hidden.driver == "LEC") & (hidden.lap == 20)].empty
    cd = RaceStore(root).table("car_data_clean", Cut(race_id="2024_monza", lap=21))
    lap = cd[(cd.driver == "LEC") & (cd.lap == 20)]
    assert len(lap) > 100
    assert lap.distance_m.max() == pytest.approx(circuit.official_length_m, abs=5)


@pytest.mark.needs_cache
def test_monza_tables_are_complete_and_cut_safe(monza):
    root, _ = monza
    store = RaceStore(root)
    laps = store.table("laps", Cut(race_id="2024_monza", lap=53))
    assert laps.lap.max() == 53 and laps.lap_time_s.notna().mean() > 0.99  # lap 1 recovered
    assert store.table("results", Cut(race_id="2024_monza", lap=52)).empty
    assert store.table("track_outline", Cut(race_id="2024_monza", lap=0)).empty
    assert len(store.table("track_outline", Cut(race_id="2024_monza", lap=1))) > 100
    w = store.weekend_table("weekend_laps", Cut(race_id="2024_monza", lap=0))
    assert "race" not in set(w.role) and w.track_temp_c.notna().any()
    rc = store.table("race_control", Cut(race_id="2024_monza", lap=0))
    assert (rc.lap == 0).all()
    assert (laps.track_status == "1").all()  # a dry, green Monza 2024 race
    pos = store.table("positions", Cut(race_id="2024_monza", lap=53))
    assert pos.driver.nunique() == 20 and pos[["x_m", "y_m"]].abs().max().max() < 2000


@pytest.mark.needs_cache
def test_miami_2024_vsc_laps_are_marked_neutralised(miami):
    root, _ = miami
    laps = pd.read_parquet(root / "laps.parquet")
    by_lap = laps.groupby("lap").track_status.agg(lambda s: set(s))
    neutral = [lap for lap, codes in by_lap.items() if codes & {"4", "5", "6", "7"}]
    print("Miami 2024 neutralised laps:", neutral, {k: by_lap[k] for k in neutral})
    assert {22, 23} <= set(neutral)
