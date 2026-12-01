"""World-Lab conventions fixture (LLD 15.3, D42), read identically by world/scripts/parc/verify-conventions.ts.

Both sides check the same expected values in contracts/fixtures/conventions_v0_1.json, which were derived outside
either implementation (exact rational arithmetic and hand arithmetic). The two languages are compared through the
fixture, not through each other: if both match it, they agree with each other to the stated tolerances.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest

from parc.lab.ledger import replay_ledger

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "contracts" / "fixtures" / "conventions_v0_1.json").read_text())
LEDGER = FIXTURE["energy_ledger"]
TOL = FIXTURE["tolerances"]


def _replay():
    inp = LEDGER["inputs"]
    return replay_ledger(
        [s["shaft_power_w"] for s in LEDGER["steps"]],
        dt_s=inp["dt_s"],
        store_start_j=inp["store_start_j"],
        store_max_j=inp["store_max_j"],
        deploy_efficiency=inp["deploy_efficiency"],
        harvest_efficiency=inp["harvest_efficiency"],
        deploy_cap_per_lap_j=inp["deploy_cap_per_lap_store_side_j"],
        extra_deploy_j=inp["extra_deploy_j"],
        reset_counters_after=[inp["timing_line_crossed_after_step"]],
    )


def test_fixture_is_labelled_modelled_world():
    assert FIXTURE["provenance"]["label"] == "MODELLED"
    assert FIXTURE["provenance"]["origin"] == "world"
    assert FIXTURE["conventions_version"] == "0.1"
    assert re.fullmatch(r"\d+\.\d+", FIXTURE["conventions_version"])


def test_fixture_states_its_car_profile():
    # the values are for this one profile only; the World side checks it against the config it reads
    assert FIXTURE["car_profile"] == "f12026-car" == FIXTURE["world_reference"]["car_profile"]


def test_ledger_replay_matches_expected_every_step():
    got = _replay()
    exp = LEDGER["expected"]
    assert len(got) == len(exp) == len(LEDGER["steps"])
    for g, e in zip(got, exp, strict=True):
        for key in (
            "applied_shaft_power_w",
            "energy_j",
            "lap_deploy_j",
            "lap_harvest_j",
            "spilled_harvest_j",
        ):
            assert math.isclose(getattr(g, key), e[key], rel_tol=0, abs_tol=TOL["energy_j"]), (
                e["k"],
                key,
            )


def test_counters_reset_at_the_line_but_the_store_does_not():
    got = _replay()
    # step 5 is the last before the line: its record is pre-reset, step 6 starts new counters from zero
    assert got[5].lap_deploy_j == pytest.approx(9_000_000.0, abs=TOL["energy_j"])
    assert got[6].lap_deploy_j == pytest.approx(
        got[5].energy_j - got[6].energy_j, abs=TOL["energy_j"]
    )
    assert got[6].lap_harvest_j == 0.0


def test_energy_conservation_on_the_fixture():
    got = _replay()
    inp = LEDGER["inputs"]
    cut = inp["timing_line_crossed_after_step"]
    # counters are per lap: total each lap's counters at its last step
    deploy = got[cut].lap_deploy_j + got[-1].lap_deploy_j
    harvest = got[cut].lap_harvest_j + got[-1].lap_harvest_j
    spilled = sum(s.spilled_harvest_j for s in got)
    stored = harvest - spilled
    delta = got[-1].energy_j - inp["store_start_j"]
    assert delta == pytest.approx(stored - deploy, abs=TOL["energy_j"])
    exp = LEDGER["expected_conservation"]
    assert delta == pytest.approx(exp["energy_final_minus_initial_j"], abs=TOL["energy_j"])
    assert harvest == pytest.approx(exp["harvest_counters_total_j"], abs=TOL["energy_j"])
    assert spilled == pytest.approx(exp["spilled_total_j"], abs=TOL["energy_j"])
    assert stored == pytest.approx(exp["harvest_stored_total_j"], abs=TOL["energy_j"])
    assert deploy == pytest.approx(exp["deploy_withdrawn_total_j"], abs=TOL["energy_j"])


def test_ledger_has_no_defaults():
    import inspect

    sig = inspect.signature(replay_ledger)
    assert all(p.default is inspect.Parameter.empty for p in sig.parameters.values())


def _lap_clock(length_m, grid_position_m, advance_m, frames):
    """LapClock's rule, written here from the convention text: distance starts at s - L on the grid."""
    dist = grid_position_m - length_m if grid_position_m > length_m / 2 else grid_position_m
    out = []
    laps_done = 0
    for _ in range(frames):
        out.append((dist, laps_done, ((dist % length_m) + length_m) % length_m))
        dist += advance_m
        laps_done = max(laps_done, math.floor(dist / length_m))
    return out


def test_lap_counting_lights_out_standing_start():
    inp = FIXTURE["lap_clock"]["inputs"]
    exp = FIXTURE["lap_clock"]["expected"]
    length = inp["track_length_m"]
    dt = inp["frame_dt_s"]
    # frame k records the state before advancing, so rebuild with the advance applied at the start of each frame
    dist = exp["start_distance_m"]
    dists, laps, positions, completions = [], [], [], []
    laps_done = 0
    for k in range(inp["frames"]):
        if k > 0:
            dist += inp["advance_per_frame_m"]
            if math.floor(dist / length) > laps_done:
                laps_done = math.floor(dist / length)
                completions.append(k)
        dists.append(dist)
        laps.append(laps_done)
        positions.append(((dist % length) + length) % length)
    assert dists == pytest.approx(exp["distance_m"], abs=TOL["distance_m"])
    assert laps == exp["laps_done"]
    assert positions == pytest.approx(exp["lap_position_m"], abs=TOL["distance_m"])
    assert completions == exp["completion_frames"]
    times = [k * dt for k in completions]
    assert times == pytest.approx(exp["completion_race_time_s"], abs=TOL["time_s"])
    lap_times = [b - a for a, b in zip([0.0, *times[:-1]], times, strict=True)]
    assert lap_times == pytest.approx(exp["lap_time_s"], abs=TOL["time_s"])
    assert sum(lap_times) == pytest.approx(exp["sum_lap_time_s"], abs=TOL["time_s"])
    assert times[-1] == pytest.approx(exp["sum_lap_time_s"], abs=TOL["time_s"])


def test_lap_one_distance_is_length_plus_grid_offset():
    inp = FIXTURE["lap_clock"]["inputs"]
    exp = FIXTURE["lap_clock"]["expected"]
    length = inp["track_length_m"]
    grid_offset = length - inp["grid_lap_position_m"]
    assert grid_offset == exp["grid_offset_m"] == -exp["start_distance_m"]
    assert [length + grid_offset, length] == exp["nominal_lap_distance_m"]
    # the helper above agrees with the fixture's first frame
    assert (
        _lap_clock(length, inp["grid_lap_position_m"], inp["advance_per_frame_m"], 1)[0][0]
        == exp["start_distance_m"]
    )


def test_stop_belongs_to_the_lap_of_pit_entry():
    rule = FIXTURE["stop_rule"]
    inp, exp = rule["inputs"], rule["expected"]
    length = inp["track_length_m"]

    def lap_of(distance):
        return math.floor(distance / length) + 1

    entry = inp["pit_entry_lap_position_m"]
    exit_distance = length + inp["pit_exit_lap_position_m"]
    assert entry == exp["entry_distance_m"] and exit_distance == exp["exit_distance_m"]
    assert lap_of(entry) == exp["pit_entry_lap"] == exp["in_lap"]
    assert lap_of(exit_distance) == exp["pit_exit_lap"] == exp["out_lap"]
    assert exp["out_lap"] == exp["in_lap"] + 1
    assert (entry < length < exit_distance) is exp["line_crossed_in_pit_lane"]
    for v in inp["variants"]:
        # a box position before the entry point in lap position is past the line, so one lap further
        box_distance = (length if v["box_lap_position_m"] < entry else 0.0) + v[
            "box_lap_position_m"
        ]
        e = exp["variants"][v["name"]]
        assert box_distance == e["box_distance_m"]
        assert lap_of(box_distance) == e["stationary_lap"]
        # the stop is still carried by the entry lap, whichever lap holds the stationary time
        assert exp["pit_entry_lap"] == 1


def test_fixture_numbers_are_finite():
    def walk(x):
        if isinstance(x, float):
            assert math.isfinite(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(FIXTURE)
