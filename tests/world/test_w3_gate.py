"""The W3 exit-gate plan file and the gate's own checks (planted failures on synthetic exports)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from parc.world import w3_gate as G
from parc.world.tyre_legality import TyreRules, check_usage, inventory

ROOT = Path(__file__).resolve().parents[2]
PLAN = json.loads((ROOT / "config/world/w3_gate_pit_plan.json").read_text())


def field_codes(n: int = 12) -> list[str]:
    """The exporter's field: AI_DRIVERS in order, then A06.. up to n (race-export.ts drivers())."""
    src = (ROOT / "world/src/lib/sim/ai-opponents.ts").read_text()
    block = src[src.index("export const AI_DRIVERS") :]
    block = block[: block.index("];")]
    codes = re.findall(r"code: '([A-Z0-9]+)'", block)
    return [*codes, *[f"A{i + 1:02d}" for i in range(len(codes), n)]]


def test_the_gate_plan_is_legal_for_the_twelve_car_field():
    inv = inventory(TyreRules())
    assert PLAN["schema"] == "parc.pit-plan/1"
    assert sorted(PLAN["cars"]) == sorted(field_codes())
    laps = []
    for car, p in PLAN["cars"].items():
        sets = [p["start"], *[s["set"] for s in p["stops"]]]
        assert 1 <= len(p["stops"]) <= 2, car
        assert not [f for f in check_usage(TyreRules(), sets, True) if f[1] == "violation"], car
        assert len({inv[s] for s in sets}) >= 2, car
        stop_laps = [s["lap"] for s in p["stops"]]
        assert stop_laps == sorted(set(stop_laps)) and all(2 <= x <= 57 for x in stop_laps)
        laps += stop_laps
    assert len(laps) == len(set(laps)), "no two stops on the same lap"


def test_the_plan_is_refused_by_the_legality_check_when_a_set_is_reused():
    sets = ["S1", "M1", "S1"]
    assert ("set_reused", "violation") in check_usage(TyreRules(), sets, True)


def manifest(drivers, laps=58):
    return {
        "replay": {
            "drivers": drivers,
            "finished": True,
            "inputs": {"laps": laps, "track_length_m": 5340.0},
        }
    }


def export(tmp_path, drivers, laps=3, drop=None):
    (tmp_path / "grid.json").write_text(
        json.dumps([{"driver_id": d, "grid_position": i + 1} for i, d in enumerate(drivers)])
    )
    rows = [
        {"driver_id": d, "lap_number": n}
        for d in drivers
        for n in range(1, laps + 1)
        if (d, n) != drop
    ]
    (tmp_path / "laps.json").write_text(json.dumps(rows))
    inter = [
        {"driver_id": d, "lap_number": n, "elapsed_time_s": 100.0 * n + i}
        for i, d in enumerate(drivers)
        for n in range(1, laps + 1)
        if (d, n) != drop
    ]
    (tmp_path / "intervals.json").write_text(json.dumps(inter))
    return manifest(drivers, laps)


def test_the_race_distance_is_derived_from_the_floor_and_the_track_length():
    ok, _, d = G.check_distance(manifest([], 58), 305.0)
    assert ok and d["derived"] == 58
    assert not G.check_distance(manifest([], 57), 305.0)[0]


def test_twelve_unique_drivers_from_grid_to_flag_and_planted_failures(tmp_path):
    ids = field_codes()
    m = export(tmp_path, ids)
    assert G.check_drivers(tmp_path, m, 12)[0]
    assert not G.check_drivers(tmp_path, m, 11)[0]  # wrong field size
    m2 = export(tmp_path, ids, drop=(ids[4], 2))  # one missing lap
    ok, detail, _ = G.check_drivers(tmp_path, m2, 12)
    assert not ok and ids[4] in detail
    dup = export(tmp_path, [*ids[:11], ids[0]])
    assert not G.check_drivers(tmp_path, dup, 12)[0]


def test_tyre_legality_over_the_pits_document_and_its_planted_violations():
    ids = field_codes()
    used = {
        c: [PLAN["cars"][c]["start"], *[s["set"] for s in PLAN["cars"][c]["stops"]]] for c in ids
    }
    assert G.check_legality({"tyre_sets_used": used}, ids)[0]
    used[ids[0]] = ["S1", "S1"]
    ok, detail, _ = G.check_legality({"tyre_sets_used": used}, ids)
    assert not ok and "set_reused" in detail
    del used[ids[1]]
    assert "no tyre history" in G.check_legality({"tyre_sets_used": used}, ids)[1]


def test_a_non_finisher_is_exempt_from_the_two_spec_rule_and_the_exemption_is_labelled_assumed():
    ids = field_codes()
    used = {
        c: [PLAN["cars"][c]["start"], *[s["set"] for s in PLAN["cars"][c]["stops"]]] for c in ids
    }
    retired = ids[2]
    used[retired] = [PLAN["cars"][retired]["start"]]  # out on lap 10, before its planned stop
    ok, detail, _ = G.check_legality({"tyre_sets_used": used}, ids)
    assert not ok and f"{retired}: one_spec_only" in detail
    ok, detail, data = G.check_legality({"tyre_sets_used": used}, ids, non_finishers={retired})
    assert ok and "(ASSUMED)" in detail and retired in detail
    assert data["exempt_dnf_one_spec"] == [retired] and data["exemption_basis"] == "ASSUMED"
    # the exemption is only the one-spec rule: a reused set in a non-finisher is still a violation
    used[retired] = ["S1", "S1"]
    ok, detail, _ = G.check_legality({"tyre_sets_used": used}, ids, non_finishers={retired})
    assert not ok and "set_reused" in detail


def test_retirement_times_come_from_the_world_log_and_stuck_cars_the_earlier_wins(tmp_path):
    assert G.retirement_times(tmp_path) == {}
    (tmp_path / "race.json").write_text(
        json.dumps(
            {
                "race_control": [
                    {"kind": "retired", "text": "MUS is out of the race", "at_s": 3474.02},
                    {"kind": "retired", "text": "KIG is out of the race", "at_s": 3474.02},
                    {"kind": "flag", "text": "NYA yellow", "at_s": 1.0},
                ]
            }
        )
    )
    (tmp_path / "stuck_cars.json").write_text(
        json.dumps(
            {"findings": [{"driver_id": "MUS", "t_s": 3400.0}, {"driver_id": "ABC", "t_s": 9.0}]}
        )
    )
    assert G.retirement_times(tmp_path) == {"MUS": 3400.0, "KIG": 3474.02, "ABC": 9.0}


def test_a_missing_pits_document_is_not_run_and_fails_the_gate(tmp_path):
    (tmp_path / "other.json").write_text("{}")

    def run():
        G.find_pits_document(tmp_path)
        return True, "", {}

    assert G._check("pit_audit", run)["status"] == "not_run"


EVENTS = json.loads((ROOT / "config/world/w3_gate_events.json").read_text())


def test_the_gate_events_put_planned_stops_under_the_vsc_and_the_sc():
    vsc, sc = EVENTS["events"]
    assert (vsc["kind"], sc["kind"]) == ("vsc", "sc") and EVENTS["schema"] == "parc.race-events/1"
    stops = sorted(s["lap"] for p in PLAN["cars"].values() for s in p["stops"])
    # an entry at the end of lap n is inside a neutralisation from lap `at` until the end of the lap its hold ends
    vsc_laps = range(vsc["atLap"], vsc["atLap"] + vsc["holdLaps"])
    sc_laps = range(sc["atLap"], sc["atLap"] + sc["holdLaps"])
    assert sum(x in vsc_laps for x in stops) >= 2 and sum(x in sc_laps for x in stops) >= 2


def rows_for(window):
    return [
        {"source": "race_control_machine", "event_index": i, "kind": k, "elapsed_time_s": t}
        for i, (k, t) in enumerate(window)
    ]


def stop(t, loss):
    return {"t_entry_s": t, "loss": {"total_s": loss}}


def test_stops_under_a_neutralisation_must_lose_less_than_green_stops():
    rows = rows_for([("vsc_deployed", 100.0), ("vsc_green", 200.0)])
    doc = {"stops": [stop(150.0, 12.0), stop(160.0, 14.0), stop(300.0, 22.0), stop(400.0, 23.0)]}
    ok, _, d = G.check_stops_under_neutralisation(doc, rows)
    assert ok and d["neutralised_stops"] == 2 and d["green_stops"] == 2
    bad = {"stops": [stop(150.0, 30.0), stop(300.0, 22.0)]}
    assert not G.check_stops_under_neutralisation(bad, rows)[0]
    none = {"stops": [stop(300.0, 22.0)]}
    assert not G.check_stops_under_neutralisation(none, rows)[0]  # no stop under a neutralisation


def test_a_failing_check_lists_its_violations_in_the_verdict():
    from parc.world import race_control_audit as RCA

    f = RCA.RcFinding("vsc_sector_too_fast", "violation", "NYA early", 228.4)
    listed = G._listed([f] * 30)
    assert len(listed) == G.MAX_LISTED
    assert listed[0]["code"] == "vsc_sector_too_fast" and listed[0]["at_s"] == 228.4


def test_a_dnf_and_a_dns_are_classified_and_do_not_fail_the_gate(tmp_path):
    ids = field_codes()
    m = export(tmp_path, ids, laps=3, drop=None)
    laps = json.loads((tmp_path / "laps.json").read_text())
    # dns never started (not in race.json); lap1 started and retired on lap 1 with no lap completed: a DNF, not a DNS
    dnf, lap1, dns, stuck = ids[3], ids[7], ids[11], ids[9]
    lapped = ids[
        5
    ]  # takes the flag two laps down: its last crossing (lap 1) is after the leader's lap-3 crossing
    laps = [
        r
        for r in laps
        if not (r["driver_id"] == lapped and r["lap_number"] > 1)
        and not (r["driver_id"] == dnf and r["lap_number"] > 1)
        and r["driver_id"] not in (dns, lap1)
        and not (r["driver_id"] == stuck and r["lap_number"] > 2)
    ]
    (tmp_path / "laps.json").write_text(json.dumps(laps))
    inter = [
        r
        for r in json.loads((tmp_path / "intervals.json").read_text())
        if r["driver_id"] not in (dnf, dns, lap1, stuck, lapped)
    ] + [{"driver_id": lapped, "lap_number": 1, "elapsed_time_s": 350.0}]
    (tmp_path / "intervals.json").write_text(json.dumps(inter))
    (tmp_path / "race.json").write_text(
        json.dumps(
            {
                "cars": [{"code": c, "retired": c in (dnf, lap1)} for c in ids if c != dns],
                "race_control": [
                    {"kind": "retirement", "text": f"{dnf} retired", "at_s": 40.0},
                    {"kind": "retirement", "text": f"{lap1} retired on lap 1", "at_s": 12.0},
                ],
            }
        )
    )
    (tmp_path / "stuck_cars.json").write_text(
        json.dumps({"findings": [{"driver_id": stuck, "t_s": 99.0}]})
    )
    ok, detail, data = G.check_drivers(tmp_path, m, 12)
    by = {c["driver_id"]: c for c in data["classification"]}
    assert ok, detail
    assert (
        by[dnf]["status"] == "DNF"
        and by[dnf]["reason"] == "damage"
        and by[dnf]["retire_time_s"] == 40.0
    )
    # a car that started and retired on lap 1 is a lap-1 DNF (not a DNS): laps_completed 0, its retirement time kept
    assert (
        by[lap1]["status"] == "DNF"
        and by[lap1]["laps_completed"] == 0
        and by[lap1]["reason"] == "damage"
        and by[lap1]["retire_time_s"] == 12.0
    )
    assert by[dns]["status"] == "DNS" and by[dns]["laps_completed"] == 0
    assert (
        by[stuck]["status"] == "DNF"
        and by[stuck]["reason"] == "stuck_car"
        and by[stuck]["retire_time_s"] == 99.0
    )
    assert by[lapped]["status"] == "finished" and by[lapped]["laps_down"] == 2
    assert data["summary"] == "8 finished, 3 DNF, 1 DNS"
    # a car that is neither retired nor on the full distance is not classified: the gate fails
    laps2 = [r for r in laps if not (r["driver_id"] == ids[0] and r["lap_number"] == 3)]
    (tmp_path / "laps.json").write_text(json.dumps(laps2))
    inter2 = [r for r in inter if not (r["driver_id"] == ids[0] and r["lap_number"] == 3)]
    (tmp_path / "intervals.json").write_text(json.dumps(inter2))
    ok2, detail2, _ = G.check_drivers(tmp_path, m, 12)
    assert not ok2 and ids[0] in detail2


def stable_export(tmp_path, ids, laps=8, retire=(), drift=None):
    """A 12-car export with flat 100 s green laps; `retire` cars stop after lap 2; `drift` maps car -> factor on laps 5+."""
    m = export(tmp_path, ids, laps=laps)
    drift = drift or {}
    rows = []
    for d in ids:
        for n in range(1, laps + 1):
            if d in retire and n > 2:
                continue
            t = 100.0 * (drift.get(d, 1.0) if n >= 5 else 1.0)
            rows.append(
                {
                    "driver_id": d,
                    "lap_number": n,
                    "lap_time_s": t,
                    "track_state": "green",
                    "pit_in": False,
                    "pit_out": False,
                    "lap_end_elapsed_s": 100.0 * n,
                }
            )
    (tmp_path / "laps.json").write_text(json.dumps(rows))
    inter = [
        r
        for r in json.loads((tmp_path / "intervals.json").read_text())
        if not (r["driver_id"] in retire and r["lap_number"] > 2)
    ]
    (tmp_path / "intervals.json").write_text(json.dumps(inter))
    pens = [
        {"kind": "penalty", "detail": "Causing a collision with X", "at_s": 5.0},
        {"kind": "penalty", "detail": "Track limits", "at_s": 6.0},
    ]
    (tmp_path / "race.json").write_text(
        json.dumps(
            {
                "cars": [{"code": c, "retired": c in retire} for c in ids],
                "race_control": pens,
            }
        )
    )
    return m


def test_race_stability_passes_a_steady_race_and_reports_contacts(tmp_path):
    ids = field_codes()
    m = stable_export(tmp_path, ids, retire=ids[:2])
    ok, detail, data = G.check_race_stability(tmp_path, m)
    assert ok, detail
    assert data["collision_penalties"] == 1 and len(data["retired"]) == 2


def test_race_stability_fails_too_many_retirements(tmp_path):
    ids = field_codes()
    m = stable_export(tmp_path, ids, retire=ids[:3])
    ok, detail, _ = G.check_race_stability(tmp_path, m)
    assert not ok and "3 of 12 retired (max 2)" in detail


def test_race_stability_fails_pace_drift_and_names_the_car(tmp_path):
    ids = field_codes()
    m = stable_export(tmp_path, ids, drift={ids[4]: 1.24})
    ok, detail, data = G.check_race_stability(tmp_path, m)
    assert not ok and f"{ids[4]} +24%" in detail
    assert list(data["pace_drift_pct"]) and data["retired"] == []


def test_race_stability_ignores_pit_and_non_green_laps(tmp_path):
    ids = field_codes()
    m = stable_export(tmp_path, ids)
    rows = json.loads((tmp_path / "laps.json").read_text())
    for r in rows:
        if r["driver_id"] == ids[0] and r["lap_number"] in (6, 7):
            r["lap_time_s"] = 160.0
            r["pit_in" if r["lap_number"] == 6 else "track_state"] = (
                True if r["lap_number"] == 6 else "sc"
            )
    (tmp_path / "laps.json").write_text(json.dumps(rows))
    assert G.check_race_stability(tmp_path, m)[0]


def test_the_real_w3gate_field_run_fails_race_stability():
    src = ROOT / "outputs/w3gate_field_local_s1"
    if not src.is_dir():
        pytest.skip("outputs/ is not committed")
    ok, detail, _ = G.check_race_stability(src, json.loads((src / "manifest.json").read_text()))
    assert not ok and "retired (max 2)" in detail
