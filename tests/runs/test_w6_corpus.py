"""W6 corpus planner: spec agreement, deterministic run ids, control files, crash flags, never-overwrite. Tests first."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from parc.runs.w6_corpus import (
    COMPOUNDS,
    build_race_args,
    cell_pit_plan,
    crash_summary,
    events_doc,
    field_doc_with_error,
    full_cells,
    laps_for,
    make_run_plan,
    prepare_run_dir,
    run_id,
    stop_lap,
)

REPO = Path(__file__).resolve().parents[2]
SPEC = json.loads((REPO / "config" / "lab" / "w6_corpus_spec.json").read_text())
SPLIT = json.loads((REPO / "config" / "lab" / "w6_split_PROPOSED.json").read_text())
FIELD = json.loads((REPO / "config" / "world" / "field_2026.json").read_text())
CODES = [d["code"] for d in FIELD["drivers"]]


def test_laps_rule_matches_the_spec_rule():
    assert laps_for(5340, 300000) == 56  # RISE short
    assert laps_for(4318, 300000) == 69  # Red Bull Ring (TUMFTM)
    assert laps_for(7004, 300000) == 43  # Spa


def test_stop_lap_is_always_a_legal_plan_lap():
    for laps in (5, 43, 56, 69):
        for timing in (0.3, 0.5, 0.7):
            lap = stop_lap(timing, laps)
            assert 2 <= lap <= laps - 1


def test_compound_codes_name_real_set_ids():
    assert COMPOUNDS == {"SH": ("S1", "H1"), "MH": ("M1", "H1"), "HM": ("H1", "M1")}


def test_pit_plan_has_an_explicit_entry_for_every_car():
    plan = cell_pit_plan("MH", 3, CODES)
    assert plan["schema"] == "parc.pit-plan/1"
    assert "default" not in plan
    assert set(plan["cars"]) == set(CODES)
    for code in CODES:
        car = plan["cars"][code]
        assert car["start"] == "M1" and car["stops"] == [{"lap": 3, "set": "H1"}]


def test_events_docs_use_the_exporter_schema():
    assert events_doc("none", 5)["events"] == []
    sc = events_doc("sc_0.3_h3", 5)["events"]
    assert sc == [{"kind": "sc", "atLap": 2, "atLapFraction": 0.3, "holdLaps": 3, "note": "W6"}]
    vsc = events_doc("vsc_0.5_h2", 56)["events"]
    assert vsc[0]["kind"] == "vsc" and vsc[0]["holdLaps"] == 2


def test_events_stay_inside_the_race():
    for laps in (5, 43, 56, 69):
        for key in ("sc_0.3_h3", "vsc_0.5_h2"):
            for ev in events_doc(key, laps)["events"]:
                assert ev["atLap"] >= 2
                assert ev["atLap"] + ev["holdLaps"] - 1 <= laps - 1


def test_driver_error_shift_is_clamped_to_the_exporter_range():
    up = field_doc_with_error(FIELD, +0.05)
    down = field_doc_with_error(FIELD, -0.05)
    for doc in (up, down):
        for d in doc["drivers"]:
            assert -0.1 <= d["consistencyBias"] <= 0.1
    lcl_up = next(d for d in up["drivers"] if d["code"] == "LCL")["consistencyBias"]
    assert lcl_up == pytest.approx(0.0)
    assert [d["pace"] for d in up["drivers"]] == [d["pace"] for d in FIELD["drivers"]]


def test_full_cells_are_the_21_per_circuit_seed_of_the_spec():
    cells = full_cells()
    assert len(cells) == SPEC["sweeps"]["runs_per_circuit_seed_total"] == 21
    assert len({json.dumps(c, sort_keys=True) for c in cells}) == 21


def test_pilot_cell_is_one_of_the_full_cells():
    cell = {"compound": "MH", "timing": 0.5, "events": "sc_0.3_h3", "cars": 12, "driver_error": "base"}
    assert cell in full_cells()
    assert SPEC["pilot"]["cell"] == {"compound": "MH", "timing": 0.5, "events": "sc_0.3_h3", "cars": 12, "driver_error": "base"}


def test_run_id_is_deterministic_and_cell_sensitive():
    cell = {"compound": "MH", "timing": 0.5, "events": "none", "cars": 12, "driver_error": "base"}
    a = run_id("c1", "full", "monza", 52, 12, 101, cell)
    assert a == run_id("c1", "full", "monza", 52, 12, 101, dict(cell))
    assert a.startswith("w6-") and len(a) == len("w6-") + 16
    assert a != run_id("c1", "full", "monza", 52, 12, 102, cell)
    assert a != run_id("c2", "full", "monza", 52, 12, 101, cell)


def test_pilot_plan_is_six_short_races_one_per_circuit():
    plan = make_run_plan(SPEC, "pilot")
    circuits = sorted(r["circuit"] for r in plan)
    assert circuits == sorted(c["id"] for c in SPEC["circuits"])
    assert len(plan) == 6
    for r in plan:
        assert r["laps"] == 5 and r["seed"] == 9001 and r["cars"] == 12
        assert r["role"] == "pilot"


def test_full_plan_seeds_and_roles_agree_with_the_split():
    plan = make_run_plan(SPEC, "full")
    for r in plan:
        if r["role"] in SPLIT["roles"]:
            assert r["circuit"] in SPLIT["roles"][r["role"]]["circuits"]
            assert r["seed"] in SPLIT["roles"][r["role"]]["seeds"]
    assert len(plan) == 21 * sum(len(v["circuits"]) * len(v["seeds"]) for v in SPLIT["roles"].values())


def test_race_args_carry_the_fixed_controls_from_the_spec():
    run = make_run_plan(SPEC, "pilot")[0]
    args = build_race_args(run, {"plan": "/x/plan.json", "events": "/x/ev.json", "field": "/x/f.json", "out": "/x/out"})
    pairs = dict(zip(args[::2], args[1::2]))
    assert pairs["--car"] == SPEC["race_engine"]["car"]
    assert pairs["--rules-profile"] == SPEC["race_engine"]["rules_profile"]
    assert pairs["--damage"] == ("off" if run["cars"] == 12 else SPEC["race_engine"]["damage"])  # owner option A, 2026-12-04
    assert pairs["--trace-hz"] == str(SPEC["race_engine"]["trace_hz"])
    assert pairs["--progress-laps"] == str(SPEC["race_engine"]["progress_laps"])
    for flag, value in SPEC["race_engine"]["fixed_controls"].items():
        assert pairs[f"--{flag.replace('_', '-')}"] == value
    assert pairs["--pit-plan"] == "/x/plan.json"
    assert pairs["--field"] == "/x/f.json"
    assert pairs["--out-dir"] == "/x/out"


def test_random_race_control_passes_no_events_file():
    cell = {"compound": "MH", "timing": 0.5, "events": "random", "cars": 12, "driver_error": "base"}
    run = {"circuit": "monza", "laps": 52, "cars": 12, "seed": 101, "cell": cell, "role": "train"}
    args = build_race_args(run, {"plan": "/x/p.json", "events": None, "field": "/x/f.json", "out": "/x/o"})
    pairs = dict(zip(args[::2], args[1::2]))
    assert pairs["--race-events"] == "random"
    assert "--race-events-file" not in pairs


def test_crash_summary_flags_and_keeps_retired_cars():
    race = {
        "cars": [
            {"code": "AAA", "retired": False, "lap_times_ms": [1, 2, 3], "incidents": {"contacts": 1, "spins": 0, "barrier_hits": 0}},
            {"code": "BBB", "retired": True, "lap_times_ms": [1, 2], "incidents": {"contacts": 2, "spins": 1, "barrier_hits": 0}},
            {"code": "CCC", "retired": True, "lap_times_ms": [], "incidents": {"contacts": 0, "spins": 0, "barrier_hits": 1}},
        ]
    }
    s = crash_summary(race, unstable_if_retired_over=2)
    assert s["n_retired"] == 2
    assert [r["code"] for r in s["retired"]] == ["BBB", "CCC"]
    assert s["retired"][0]["status"] == "DNF" and s["retired"][0]["retired_after_laps"] == 2
    assert s["retired"][1]["status"] == "DNS"
    assert s["unstable"] is False


def test_crash_summary_marks_unstable_above_the_threshold_but_keeps_everyone():
    cars = [{"code": f"X{i}", "retired": True, "lap_times_ms": [1], "incidents": {}} for i in range(3)]
    s = crash_summary({"cars": cars}, unstable_if_retired_over=2)
    assert s["unstable"] is True
    assert len(s["retired"]) == 3


def test_prepare_run_dir_skips_a_complete_run_and_never_deletes(tmp_path):
    done = tmp_path / "w6-done"
    done.mkdir()
    (done / "w6_run.json").write_text("{}")
    assert prepare_run_dir(done) == "complete"
    assert (done / "w6_run.json").read_text() == "{}"


def test_prepare_run_dir_moves_a_partial_run_aside(tmp_path):
    part = tmp_path / "w6-part"
    part.mkdir()
    (part / "traces").mkdir()
    assert prepare_run_dir(part) == "fresh"
    assert not part.exists()
    asides = [p for p in tmp_path.iterdir() if p.name.startswith("w6-part.partial")]
    assert len(asides) == 1 and (asides[0] / "traces").is_dir()


def test_spec_factor_table_is_labelled_and_consistent():
    for f in SPEC["factors"]:
        assert f["status"] in ("supported", "unsupported"), f["id"]
        assert f["evidence"], f["id"]
        if f["status"] == "unsupported":
            assert f["in_corpus"] is False, f["id"]
            assert f["unsupported_reason"], f["id"]
        if f.get("in_corpus"):
            assert f["control"], f["id"]
            assert f["label"], f["id"]


def test_spec_circuits_exist_in_the_world_track_index():
    index = json.loads((REPO / "world" / "public" / "tracks" / "index.json").read_text())
    ids = {t["id"] for t in index}
    for c in SPEC["circuits"]:
        assert c["id"] in ids, c["id"]


def test_spec_roles_match_the_split_file():
    for c in SPEC["circuits"]:
        assert c["id"] in SPLIT["roles"][c["role"]]["circuits"]
    for role, body in SPLIT["roles"].items():
        assert SPEC["seeds"][role] == body["seeds"]
