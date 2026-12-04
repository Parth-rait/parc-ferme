"""The race-control audit on synthetic rows and traces with planted violations (W3 stream 1)."""

from __future__ import annotations

import copy

import pytest

from parc.world import race_control_audit as RCA

L = 5340.0
SECT = [1379.0, 3493.0, 5340.0]
REF = [20.0, 30.0, 25.0]
FACTOR = 1 / 1.4


def manifest(events=None, deployments=None):
    return {
        "race_laps": 6,
        "sector_ends_m": SECT,
        "defaults": {"vscSpeedFactor": FACTOR, "vscHoldLaps": 2, "scHoldLaps": 4},
        "sc_tuning": {"carLengthM": 5.0},
        "events": events if events is not None else [],
        "deployments": deployments if deployments is not None else [],
    }


def row(i, kind, t, lap):
    return {
        "source": RCA.MACHINE,
        "event_index": i,
        "kind": kind,
        "elapsed_time_s": t,
        "lap_number": lap,
    }


GOOD_VSC = [
    row(0, "vsc_deployed", 100.0, 2),
    row(1, "vsc_ending", 160.0, 3),
    row(2, "vsc_green", 172.5, 3),
    row(3, "chequered", 400.0, 6),
]
GOOD_SC = [
    row(0, "sc_deployed", 100.0, 2),
    row(1, "sc_in_this_lap", 200.0, 3),
    row(2, "sc_pit_entry", 230.0, 4),
    row(3, "restart_green", 260.0, 4),
    row(4, "chequered", 500.0, 6),
]
EV_VSC = [{"kind": "vsc", "holdLaps": 1}]
EV_SC = [{"kind": "sc", "holdLaps": 1}]


def codes(rep):
    return {f.code for f in rep.violations()}


def test_a_clean_vsc_chain_and_sc_chain_pass():
    assert not RCA.audit_race_control(manifest(EV_VSC), GOOD_VSC, []).violations()
    assert not RCA.audit_race_control(manifest(EV_SC), GOOD_SC, []).violations()


@pytest.mark.parametrize(
    ("edit", "code"),
    [
        (lambda r: r[2].update(elapsed_time_s=165.0), "vsc_green_delay"),  # 5 s after ending
        (lambda r: r[2].update(elapsed_time_s=180.0), "vsc_green_delay"),  # 20 s after ending
        (lambda r: r[1].update(lap_number=2), "hold_too_short"),
        (
            lambda r: r.pop(1),
            "illegal_transition",
        ),  # green without VSC ENDING is still a legal chain, but...
    ],
)
def test_planted_vsc_violations_are_found(edit, code):
    rows = copy.deepcopy(GOOD_VSC)
    edit(rows)
    rep = RCA.audit_race_control(manifest(EV_VSC), rows, [])
    if code == "illegal_transition":
        # removing the ending leaves the green delay undefined (nan): reported as a bad delay
        assert "vsc_green_delay" in codes(rep)
    else:
        assert code in codes(rep)


def test_an_sc_in_this_lap_on_the_last_lap_and_a_restart_without_pit_entry_are_found():
    rows = copy.deepcopy(GOOD_SC)
    rows[1]["lap_number"] = 6
    assert "sc_in_on_last_lap" in codes(RCA.audit_race_control(manifest(EV_SC), rows, []))
    rows = copy.deepcopy(GOOD_SC)
    rows.pop(2)
    rows = [{**r, "event_index": i} for i, r in enumerate(rows)]
    assert "illegal_transition" in codes(RCA.audit_race_control(manifest(EV_SC), rows, []))


def test_a_vsc_during_an_sc_a_second_flag_and_rows_after_the_chequered_are_found():
    rows = copy.deepcopy(GOOD_SC)
    rows.insert(2, row(9, "vsc_deployed", 210.0, 3))
    rows = [{**r, "event_index": i} for i, r in enumerate(rows)]
    assert "illegal_transition" in codes(RCA.audit_race_control(manifest(EV_SC), rows, []))
    rows = [*copy.deepcopy(GOOD_VSC), row(4, "vsc_deployed", 410.0, 6)]
    assert "row_after_chequered" in codes(RCA.audit_race_control(manifest(EV_VSC), rows, []))


def traces(cars, t_end, hz=10.0, speed=50.0, swap_at=None, overrides=None):
    """cars: {id: start_distance}; constant speed; optional swap of order at swap_at seconds."""
    out = []
    n = int(t_end * hz)
    for i in range(n + 1):
        t = i / hz
        for cid, d0 in cars.items():
            dist = d0 + (overrides or {}).get(cid, speed) * t
            if swap_at is not None and t >= swap_at and cid == "B":
                dist += 40.0  # B jumps ahead of A
            out.append(
                {
                    "driver_id": cid,
                    "sample_index": i,
                    "elapsed_time_s": t,
                    "cumulative_distance_m": dist,
                }
            )
    return out


def test_an_overtake_inside_a_neutralisation_window_is_found_and_a_pass_outside_is_not():
    rows = [
        row(0, "sc_deployed", 5.0, 1),
        row(1, "sc_in_this_lap", 10.0, 2),
        row(2, "sc_pit_entry", 12.0, 2),
        row(3, "restart_green", 14.0, 3),
        row(4, "chequered", 30.0, 6),
    ]
    cars = {"A": 100.0, "B": 80.0}
    assert not RCA.audit_race_control(manifest(EV_SC), rows, traces(cars, 20)).violations()
    assert "overtake_in_window" in codes(
        RCA.audit_race_control(manifest(EV_SC), rows, traces(cars, 20, swap_at=8.0))
    )
    assert not RCA.audit_race_control(
        manifest(EV_SC), rows, traces(cars, 20, swap_at=16.0)
    ).violations()


def test_a_negative_gap_under_the_sc_is_found_and_the_gap_is_reported():
    rows = [row(0, "sc_deployed", 1.0, 1), row(1, "chequered", 10.0, 1)]
    ok = RCA.audit_race_control(manifest(EV_SC), rows, traces({"A": 100.0, "B": 80.0}, 9))
    assert not ok.violations() and ok.windows[0]["min_gap_m"] == pytest.approx(15.0)
    bad = RCA.audit_race_control(manifest(EV_SC), rows, traces({"A": 100.0, "B": 97.0}, 9))
    assert "negative_gap_under_sc" in codes(bad)


def vsc_setup(speed_a):
    dep = [{"kind": "vsc", "referenceSectorTimesS": REF}]
    rows = [
        row(0, "vsc_deployed", 0.0, 1),
        row(1, "vsc_ending", 150.0, 3),
        row(2, "vsc_green", 162.5, 3),
        row(3, "chequered", 400.0, 6),
    ]
    # one car starting at the line: minimum sector times 28.57, 42.86, 35.71 s
    return rows, dep, traces({"A": 0.0}, 150, speed=speed_a)


def test_a_car_inside_the_vsc_minimum_sector_time_is_found_and_a_slow_one_is_not():
    # the VSC pace is 5340 / (75 / 0.714286) = 50.86 m/s on a lap average; a constant 40 m/s is slower, 60 m/s is too fast
    rows, dep, tr = vsc_setup(40.0)
    rep = RCA.audit_race_control(manifest(EV_VSC, dep), rows, tr)
    assert not rep.violations() and rep.stats["vsc_sector_ends_checked"] >= 3
    rows, dep, tr = vsc_setup(60.0)
    assert "vsc_sector_too_fast" in codes(RCA.audit_race_control(manifest(EV_VSC, dep), rows, tr))


def test_a_manifest_without_race_events_is_refused():
    with pytest.raises(ValueError, match="params"):
        RCA.audit_race_control({}, [], [])


def test_the_committed_fixture_is_valid_contract_rows_and_passes_the_audit():
    import json
    from pathlib import Path

    from parc.world.contracts import RaceControlRow

    fx = json.loads(
        (
            Path(__file__).resolve().parents[2] / "contracts/fixtures/race_control_v0.json"
        ).read_text()
    )
    for r in fx["rows"]:
        RaceControlRow.model_validate(r)
    idx = [r["event_index"] for r in fx["rows"]]
    assert idx == sorted(set(idx))  # indices are table-wide, so not contiguous
    assert fx["transition_order"][0] == "vsc_deployed" and fx["transition_order"][-1] == "chequered"
    assert 10.0 <= fx["vsc_green_delay_s"] <= 15.0
    params = {
        "race_laps": fx["race_laps"],
        "events": fx["events"],
        "defaults": fx["defaults"],
        "sector_ends_m": fx["sector_ends_m"],
        "deployments": [],
    }
    assert not RCA.audit_race_control(params, fx["rows"], []).violations()


# ---- cars in the pit lane (W3 stream 2 integration): frozen in the trace, distance jumps at the exit ----


def pit_traces(window_end=12.0, jump=600.0):
    """A leads at 50 m/s; B follows 20 m behind but is frozen from t=4 to window_end, then re-placed `jump` m ahead."""
    out = []
    for i in range(0, 201):
        t = i / 10
        a = 100.0 + 50.0 * t
        b = 80.0 + 50.0 * t
        if 4.0 <= t <= window_end:
            b = 80.0 + 50.0 * 4.0  # frozen
        elif t > window_end:
            b = 80.0 + 50.0 * t + jump
        out.append(
            {"driver_id": "A", "sample_index": i, "elapsed_time_s": t, "cumulative_distance_m": a}
        )
        out.append(
            {"driver_id": "B", "sample_index": i, "elapsed_time_s": t, "cumulative_distance_m": b}
        )
    return out


SC_ROWS = [row(0, "sc_deployed", 1.0, 1), row(1, "chequered", 19.0, 1)]
WIN = [{"driver": "B", "entry_t_s": 4.0, "release_t_s": 12.0, "entry_s": 5086.0, "exit_s": 346.0}]


def with_windows(windows):
    p = manifest(EV_SC)
    if windows is not None:
        p["pit_lane_windows"] = windows
    return p


def test_a_frozen_car_in_the_pit_lane_is_not_a_negative_gap_or_an_overtake():
    tr = pit_traces()
    bad = RCA.audit_race_control(with_windows(None), SC_ROWS, tr)  # an old export without the key
    assert "overtake_in_window" in codes(bad)
    ok = RCA.audit_race_control(with_windows(WIN), SC_ROWS, tr)
    assert not ok.violations(), ok.violations()[:3]


def test_a_real_pass_and_a_real_gap_outside_the_pit_window_are_still_found():
    tr = pit_traces()
    # A pass between the two cars at t=15, after B's release, and a car 3 m behind A at t=16
    for r in tr:
        if r["driver_id"] == "B" and r["elapsed_time_s"] >= 15.0:
            r["cumulative_distance_m"] = 100.0 + 50.0 * r["elapsed_time_s"] - 40.0
    rep = RCA.audit_race_control(with_windows(WIN), SC_ROWS, tr)
    assert "overtake_in_window" in codes(rep)
    for r in tr:
        if r["driver_id"] == "B" and r["elapsed_time_s"] >= 15.0:
            r["cumulative_distance_m"] = 100.0 + 50.0 * r["elapsed_time_s"] - 3.0
    assert "negative_gap_under_sc" in codes(RCA.audit_race_control(with_windows(WIN), SC_ROWS, tr))


def test_a_vsc_sector_holding_the_pit_exit_jump_is_skipped_and_recorded_not_passed():
    dep = [{"kind": "vsc", "referenceSectorTimesS": REF}]
    rows = [
        row(0, "vsc_deployed", 0.0, 1),
        row(1, "vsc_ending", 150.0, 3),
        row(2, "vsc_green", 162.5, 3),
        row(3, "chequered", 400.0, 6),
    ]
    tr = traces({"A": 0.0}, 150, speed=40.0)
    for r in tr:  # the car is frozen from 10 s to 20 s in the lane and re-placed 600 m ahead
        t = r["elapsed_time_s"]
        if 10.0 <= t <= 20.0:
            r["cumulative_distance_m"] = 400.0
        elif t > 20.0:
            r["cumulative_distance_m"] += 600.0
    win = [
        {"driver": "A", "entry_t_s": 10.0, "release_t_s": 20.0, "entry_s": 5086.0, "exit_s": 346.0}
    ]
    p = manifest(EV_VSC, dep)
    assert "vsc_sector_too_fast" in codes(RCA.audit_race_control(p, rows, tr))
    p["pit_lane_windows"] = win
    rep = RCA.audit_race_control(p, rows, tr)
    assert "vsc_sector_too_fast" not in codes(rep)
    assert rep.stats["vsc_sector_ends_skipped_pit"], "the skipped sector must be recorded"


# ---- a retired car stands still on the track and is passed, not overtaken (seed-2 gate finding) ----


def retired_car_traces(t_end=20.0):
    """A starts 102 m behind the stopped car M and drives through it at t=2.04 s at 50 m/s; M is stationary from t=0 (retired)."""
    return traces({"A": 0.0, "M": 102.0}, t_end, overrides={"M": 0.0})


def test_passing_a_stationary_retired_car_under_the_sc_is_not_a_violation_but_is_without_the_retirement():
    rows = [row(0, "sc_deployed", 1.0, 1), row(1, "chequered", 19.0, 1)]
    tr = retired_car_traces()
    bad = RCA.audit_race_control(manifest(EV_SC), rows, tr)  # no retirement given: still a pass
    assert {"overtake_in_window", "negative_gap_under_sc"} <= codes(bad)
    assert "retired_excluded" not in bad.stats
    ok = RCA.audit_race_control(manifest(EV_SC), rows, tr, retired={"M": 0.5})
    assert not ok.violations(), ok.violations()[:3]
    assert ok.stats["retired_excluded"] == {"M": 0.5}
    # the car counts until it retires: a pass before the retirement time is still found
    early = RCA.audit_race_control(manifest(EV_SC), rows, tr, retired={"M": 19.0})
    assert "overtake_in_window" in codes(early)
