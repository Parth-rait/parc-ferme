"""The race-control defaults and the TypeScript state machine (W3 stream 1, S1-1 and S1-2).

The World never parses YAML: config/world/race_control_defaults.json is generated from the YAML and pinned here. The state
machine itself is checked by world/scripts/parc/verify-race-control.ts (expected transitions worked out by hand from FIA
B5.12, B5.13, B5.15 and B5.16); this file runs it, and checks the same-seed determinism of the random event stream."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from parc.world import race_control_config as RC

ROOT = Path(__file__).resolve().parents[2]
YAML = ROOT / "config/world/race_control_defaults.yaml"
JSON = ROOT / "config/world/race_control_defaults.json"
WORLD = ROOT / "world"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def raw():
    return yaml.safe_load(YAML.read_text())


def test_every_value_has_a_status_a_source_and_a_reason():
    for name, e in raw()["entries"].items():
        assert e["status"] in {"ASSUMED", "SOURCED_UNVERIFIED"}, name
        assert len(e["source"]) > 15 and len(e["reason"]) > 15 and e["unit"], name
    assert raw()["decided_by"] == "owner" and str(raw()["decided_on"]) == "2026-12-01"


def test_the_fia_gives_no_minimum_time_so_the_speed_factors_are_assumed_priors():
    e = raw()["entries"]
    assert (
        e["vsc_speed_factor"]["status"] == "ASSUMED" and e["sc_speed_factor"]["status"] == "ASSUMED"
    )
    assert e["vsc_speed_factor"]["value"] == pytest.approx(1 / 1.4, abs=1e-15)
    assert e["sc_speed_factor"]["value"] == 1 / 1.6
    assert (
        "B5.12.2b" in e["vsc_speed_factor"]["reason"]
        and "B5.13.2b" in e["sc_speed_factor"]["reason"]
    )


def test_the_fia_numbers_are_the_quoted_ones():
    d = RC.load_defaults(YAML)
    assert d["pit_lane_speed_limit_kph"] == 80 and d["race_distance_floor_km"] == 305
    assert d["sc_max_gap_car_lengths"] == 10 and d["vsc_green_lights_off_s"] == 30.0
    assert 10.0 <= d["vsc_end_delay_s"] <= 15.0  # B5.12.4: green 10 to 15 s after VSC ENDING
    assert (d["vsc_hold_laps"], d["sc_hold_laps"]) == (2, 4)  # D04 defaults


def test_the_race_has_58_laps_on_the_short_layout_derived_from_the_rule():
    assert RC.race_laps(305, 5340.0) == 58  # 57.12 rounds up to 58; 58 x 5.34 = 309.7 km
    assert RC.race_laps(305, 5000.0) == 62
    assert RC.race_laps(260, 3337.0) == 78  # the rule's own Monaco floor, same function
    with pytest.raises(ValueError):
        RC.race_laps(305, 0.0)


def test_exactly_a_multiple_of_the_floor_needs_one_more_lap():
    # "the least number of complete laps which exceed a distance of 305 km": equal does not exceed
    assert RC.race_laps(300, 5000.0) == 61


@pytest.mark.parametrize(
    "edit",
    [
        lambda r: r["entries"].pop("vsc_speed_factor"),
        lambda r: r["entries"].update({"made_up": copy.deepcopy(r["entries"]["vsc_hold_laps"])}),
        lambda r: r["entries"]["vsc_speed_factor"].update(status="SOURCED"),
        lambda r: r["entries"]["vsc_speed_factor"].pop("source"),
        lambda r: r["entries"]["vsc_speed_factor"].update(value=1.2),
        lambda r: r["entries"]["sc_hold_laps"].update(value=0),
        lambda r: r["entries"]["vsc_end_delay_s"].update(value=20.0),
        lambda r: r.update(decided_by="builder"),
    ],
)
def test_a_defaults_file_that_is_incomplete_unlabelled_or_out_of_range_is_refused(tmp_path, edit):
    r = raw()
    edit(r)
    p = tmp_path / "d.yaml"
    p.write_text(yaml.safe_dump(r))
    with pytest.raises(ValueError):
        RC.load_defaults(p)


def test_the_committed_json_is_what_the_yaml_gives_now():
    assert JSON.read_bytes() == RC.canonical_json(YAML).encode("utf-8")
    doc = json.loads(JSON.read_text())
    assert doc["yaml_sha256"] == "sha256:" + hashlib.sha256(YAML.read_bytes()).hexdigest()
    assert list(doc["defaults"]) == sorted(doc["defaults"])
    assert all(
        doc["entries"][k]["status"] in {"ASSUMED", "SOURCED_UNVERIFIED"} for k in doc["entries"]
    )


def test_the_vsc_target_margin_is_a_labelled_positive_assumption():
    e = raw()["entries"]["vsc_target_margin_s"]
    assert e["status"] == "ASSUMED" and 0 < e["value"] <= 1.0


def test_the_speed_factors_are_in_the_open_unit_interval_and_sc_is_slower():
    d = RC.load_defaults(YAML)
    assert 0 < d["sc_speed_factor"] < d["vsc_speed_factor"] < 1
    assert math.isfinite(d["random_sc_start_probability_per_lap"])


# --- the state machine (TypeScript) --------------------------------------------------------------------------------


def run_node(*args):
    return subprocess.run(
        [
            "node",
            "--disable-warning=THREE_CJS_DEPRECATED",
            "--import",
            "tsx",
            "scripts/parc/verify-race-control.ts",
            *args,
        ],
        cwd=WORLD,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


@needs_node
def test_the_state_machine_passes_its_own_verification():
    r = run_node()
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert "FAIL" not in r.stdout
    assert r.stdout.count("ok  ") >= 40


@needs_node
def test_the_same_seed_gives_the_same_event_sequence_and_another_seed_another():
    a, b, c = run_node("--dump", "1"), run_node("--dump", "1"), run_node("--dump", "2")
    assert a.returncode == b.returncode == c.returncode == 0, a.stderr + c.stderr
    assert a.stdout == b.stdout
    assert json.loads(a.stdout)["events"] != json.loads(c.stdout)["events"]
    assert json.loads(a.stdout)["log"], "the dumped run has a transition log"
