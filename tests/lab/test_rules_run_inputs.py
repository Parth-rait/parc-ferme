"""The run inputs for a rules-on World run (W2 T6): the owner's assumptions and one event, compiled to JSON.

The World never parses YAML. config/world/rules_run_inputs_<event>.json carries the values of
config/rules/2026/assumptions.yaml and the event file, with the sha256 of each YAML source so the World can refuse
a JSON that has gone stale. Same inputs, same bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from parc.lab.rules_compile import compile_run_inputs, render_compiled

REPO = Path(__file__).resolve().parents[2]
RULES = REPO / "config/rules/2026"
BUNDLE = RULES / "fia-2026-rules-bundle.yaml"
ASSUMPTIONS = RULES / "assumptions.yaml"
EVENT = RULES / "events/rise_motordrome_short.yaml"
COMMITTED = REPO / "config/world/rules_run_inputs_rise_motordrome_short.json"
SCRIPT = REPO / "scripts/rules/compile_rules.py"
PROFILE_TS = REPO / "world/scripts/parc/rules-profile.ts"
ON = date(2026, 10, 19)


def _compile():
    return compile_run_inputs(BUNDLE, ASSUMPTIONS, EVENT, on=ON)


def _sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def test_sources_are_hashed_and_values_carried():
    doc = _compile()
    assert doc["schema"] == "parc.rules-run-inputs/1"
    assert doc["event"] == "rise_motordrome_short" and doc["on"] == "2026-10-19"
    assert doc["sources"] == {
        "assumptions_sha256": _sha(ASSUMPTIONS),
        "bundle_sha256": _sha(BUNDLE),
        "event_sha256": _sha(EVENT),
    }
    assert set(doc["assumptions"]) == {
        "ASSUMED_ERS_SPLIT_DEPLOY",
        "ASSUMED_ERS_SPLIT_HARVEST",
        "ASSUMED_COMPOUND_PROFILES",
        "ASSUMED_FUEL_ETA_THERMAL",
        "ASSUMED_RACE_START_FUEL",
        "ASSUMED_FUEL_LHV",
        "ASSUMED_OVERTAKE_EXTRA_IS_RECHARGE",
        "ASSUMED_VEHICLE_MASS",
        "DEPLOY_PER_LAP_CAP",
    }
    split = doc["assumptions"]["ASSUMED_ERS_SPLIT_DEPLOY"]["value"]
    assert split["motor_efficiency"] * split["store_efficiency"] == pytest.approx(0.95, abs=1e-12)
    assert set(doc["event_entries"]) == {
        "EVENT_RESTRICTED_SECTORS",
        "OVERTAKE_DETECTION_GAP",
        "RECHARGE_LAP_LIMIT",
    }
    assert doc["event_entries"]["EVENT_RESTRICTED_SECTORS"]["value"] == {"sectors": []}
    assert (
        doc["event_entries"]["RECHARGE_LAP_LIMIT"]["value"]["recharge_per_lap_max"]["value"] == 8.5
    )
    assert all(e["status"] == "ASSUMED" for e in doc["event_entries"].values())
    assert all(e["status"] == "ASSUMED" for e in doc["assumptions"].values())


def test_every_entry_keeps_who_when_and_why():
    doc = _compile()
    for section in ("assumptions", "event_entries"):
        for rid, e in doc[section].items():
            assert e["decided_by"] == "owner", rid
            assert str(e["decided_on"]) == (
                "2026-12-01"
                if rid
                in (
                    "ASSUMED_FUEL_ETA_THERMAL",
                    "ASSUMED_COMPOUND_PROFILES",
                    "ASSUMED_RACE_START_FUEL",
                )
                else "2026-11-26"
            ), rid
            assert e["reason"].strip(), rid


def test_deterministic_and_canonical():
    a, b = render_compiled(_compile()), render_compiled(_compile())
    assert a == b and a.endswith("\n") and "\n" not in a[:-1]
    assert list(json.loads(a)) == sorted(json.loads(a))


def test_the_committed_file_is_current():
    assert COMMITTED.read_text(encoding="utf-8") == render_compiled(_compile())


def test_the_script_regenerates_identical_bytes(tmp_path):
    out = tmp_path / "inputs.json"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--on",
            "2026-10-19",
            "--event",
            "rise_motordrome_short",
            "--only-run-inputs",
            "--run-inputs-out",
            str(out),
        ],
        check=True,
        cwd=REPO,
    )
    assert out.read_bytes() == COMMITTED.read_bytes()


def test_a_changed_assumption_changes_the_bytes(tmp_path):
    other = tmp_path / "assumptions.yaml"
    other.write_text(ASSUMPTIONS.read_text(encoding="utf-8").replace("39.5", "40.0"))
    changed = compile_run_inputs(BUNDLE, other, EVENT, on=ON)
    assert render_compiled(changed) != render_compiled(_compile())
    assert changed["sources"]["assumptions_sha256"] != _compile()["sources"]["assumptions_sha256"]


def test_an_event_file_with_a_different_id_than_asked_is_refused(tmp_path):
    bad = tmp_path / "e.yaml"
    bad.write_text(EVENT.read_text(encoding="utf-8").replace("rise_motordrome_short", "other"))
    with pytest.raises(ValueError, match="event_id"):
        compile_run_inputs(BUNDLE, ASSUMPTIONS, bad, on=ON, event="rise_motordrome_short")


def _ts_list(name: str) -> list[str]:
    text = PROFILE_TS.read_text(encoding="utf-8")
    m = re.search(rf"export const {name} = \[([^\]]*)\]", text)
    assert m, f"{name} is not declared in rules-profile.ts"
    return re.findall(r"'([A-Za-z0-9_]+)'", m.group(1))


def test_the_ids_the_world_profile_declares_as_used_exist_in_the_sources():
    doc = _compile()
    used_assumptions = _ts_list("USED_ASSUMPTION_IDS")
    used_event = _ts_list("USED_EVENT_RULE_IDS")
    assert used_assumptions and used_event
    assert set(used_assumptions) <= set(doc["assumptions"])
    assert set(used_event) <= set(doc["event_entries"])
    # and a value the profile does not consume is not claimed
    assert "ASSUMED_FUEL_LHV" not in used_assumptions
