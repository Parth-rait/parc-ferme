"""The W3 exit-gate plan file and the gate's own checks (planted failures on synthetic exports)."""

from __future__ import annotations

import json
import re
from pathlib import Path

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
    (tmp_path / "intervals.json").write_text(
        json.dumps([{"driver_id": d, "lap_number": laps} for d in drivers])
    )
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
