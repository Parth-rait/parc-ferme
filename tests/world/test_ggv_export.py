"""The g-g-v capability exporter (world/scripts/parc/ggv-export.ts).

Fast tests read a small committed export (tests/world/fixtures/ggv, a real run of the exporter on the pinned World).
The slow test re-runs the exporter twice and needs PARC_RUN_SLOW_WORLD=1, node and world/node_modules.
"""

from __future__ import annotations

import filecmp
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from parc.world.contracts import WORLD_CAVEAT, parse_ggv
from parc.world.export_checks import check_capability_export

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures" / "ggv"
CONFIG = ROOT / "config" / "world" / "ggv_protocol.yaml"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


def test_committed_export_passes_the_contract_and_the_checks():
    doc = load("ggv_capability.json")
    parse_ggv(doc)
    assert check_capability_export(doc) == []


def test_export_is_honest_about_dimensionality():
    env = load("ggv_capability.json")["envelope"]
    assert env["dimensionality"] == "per_speed_pure"
    # no 2-D table is claimed; drive and brake are per speed at zero lateral demand only
    assert env["lateral_fraction"] is None
    assert env["drive_ax_mps2"] is None and env["brake_ax_mps2"] is None
    assert env["components"]["drive_ax_mps2"]["status"] != "available"
    assert env["components"]["straight_drive_ax_mps2"]["status"] == "available"
    n = len(env["speed_mps"])
    assert len(env["lateral_max_mps2"]) == len(env["straight_drive_ax_mps2"]) == n
    assert len(env["straight_brake_ax_mps2"]) == n
    assert all(v > 0 for v in env["lateral_max_mps2"] if v is not None)
    assert all(v > 0 for v in env["straight_brake_ax_mps2"])


def test_the_combined_demand_is_a_declared_assumption_with_the_configured_exponent():
    env = load("ggv_capability.json")["envelope"]
    cfg = yaml.safe_load(CONFIG.read_text())
    demand = env["combined_demand"]
    assert demand["kind"] == "friction_ellipse" and demand["status"] == "ASSUMED"
    assert demand["exponent"] == cfg["ellipse"]["exponent"]


def test_the_dropped_knot_is_null_with_its_reason_and_straight_values_survive():
    env = load("ggv_capability.json")["envelope"]
    dropped = [p for p in env["points"] if p["status"] == "dropped"]
    assert [(p["component"], p["speed_mps"]) for p in dropped] == [("lateral_max_mps2", 85)]
    assert dropped[0]["reason"] and dropped[0]["achieved_mean_speed_mps"] is None
    i = env["speed_mps"].index(85)
    assert env["lateral_max_mps2"][i] is None
    assert env["straight_drive_ax_mps2"][i] is not None and env["straight_brake_ax_mps2"][i] > 0


def test_every_value_has_its_achieved_mean_speed():
    env = load("ggv_capability.json")["envelope"]
    measured = {
        (p["component"], p["speed_mps"]): p for p in env["points"] if p["status"] == "measured"
    }
    for name in ("lateral_max_mps2", "straight_drive_ax_mps2", "straight_brake_ax_mps2"):
        for speed, value in zip(env["speed_mps"], env[name], strict=True):
            if value is not None:
                assert measured[(name, speed)]["achieved_mean_speed_mps"] > 0


def test_context_is_pinned_and_dry_with_no_clock_in_the_export():
    doc = load("ggv_capability.json")
    assert all(v is not None for v in doc["context"].values())
    assert doc["context"]["dry"] is True and doc["context"]["aero_mode"] == "Z_MODE"
    assert doc["context"]["straight_mode"] == "unavailable"
    assert doc["context"]["tyre_initial_surface_temperature_c"] is not None
    assert doc["conservative_context_free"] is False
    assert doc["manifest"]["provenance"]["caveat"] == WORLD_CAVEAT
    assert doc["manifest"]["seed"] is None
    assert "generated_at" not in json.dumps(doc)


def test_context_hash_covers_the_whole_context():
    # check_capability_export recomputes it; here a changed key must be seen by that check
    doc = load("ggv_capability.json")
    doc["context"]["fuel_mass_kg"] = doc["context"]["fuel_mass_kg"] + 1
    assert {f.code for f in check_capability_export(doc)} == {"ggv_context_hash_mismatch"}


def test_sidecar_holds_raw_diagnostics_only_and_ties_to_the_context_hash():
    doc, side = load("ggv_capability.json"), load("ggv_sidecar.json")
    assert side["context_hash"] == doc["context_hash"]
    assert set(side) == {
        "kind",
        "note",
        "context_hash",
        "speed_mps",
        "straight_line_pre_roll_status",
        "lateral",
        "combined",
        "ellipse_check",
    }
    assert side["speed_mps"] == doc["envelope"]["speed_mps"]
    assert len(side["lateral"]) == len(side["speed_mps"])


def test_export_is_measured_not_the_builtin_row():
    doc, cmp = load("ggv_capability.json"), load("ggv_vs_builtin.json")
    measured = [v for v in doc["envelope"]["lateral_max_mps2"] if v is not None]
    builtin = [
        k["lateral"]["builtin_mps2"]
        for k in cmp["knots"]
        if k["lateral"]["measured_mps2"] is not None
    ]
    assert measured != builtin
    got = [
        k["lateral"]["measured_mps2"]
        for k in cmp["knots"]
        if k["lateral"]["measured_mps2"] is not None
    ]
    assert got == measured


def test_the_stale_row_comparison_stays_a_separate_report_and_is_not_in_the_document():
    doc, cmp = load("ggv_capability.json"), load("ggv_vs_builtin.json")
    assert cmp["kind"] == "ggv_vs_builtin" and cmp["context_hash"] == doc["context_hash"]
    assert "builtin" not in json.dumps(doc).lower()


def test_protocol_config_has_a_status_line_per_section_and_matches_the_caveat():
    cfg = yaml.safe_load(CONFIG.read_text())
    for name, section in cfg.items():
        assert isinstance(section.get("status"), str) and section["status"], name
    assert cfg["provenance"]["caveat"] == WORLD_CAVEAT
    knots = load("ggv_capability.json")["envelope"]["speed_mps"]
    assert set(knots) <= set(cfg["speeds"]["knots_mps"])


@pytest.mark.skipif(
    os.environ.get("PARC_RUN_SLOW_WORLD") != "1", reason="slow: set PARC_RUN_SLOW_WORLD=1"
)
def test_exporter_is_byte_identical_across_runs(tmp_path):
    node = shutil.which("node")
    assert node and (ROOT / "world" / "node_modules").exists()
    outs = []
    for i in (1, 2):
        out = tmp_path / f"run{i}"
        subprocess.run(
            [
                node,
                "--disable-warning=THREE_CJS_DEPRECATED",
                "--import",
                "tsx",
                "scripts/parc/ggv-export.ts",
                "--out-dir",
                str(out),
                "--speeds",
                "25,45",
            ],
            cwd=ROOT / "world",
            check=True,
            timeout=600,
            env={**os.environ, "NEXT_PUBLIC_HOSTED_CONTENT": "0"},
        )
        outs.append(out)
    for name in ("ggv_capability.json", "ggv_sidecar.json", "ggv_vs_builtin.json"):
        assert filecmp.cmp(outs[0] / name, outs[1] / name, shallow=False), name
    assert check_capability_export(json.loads((outs[0] / "ggv_capability.json").read_text())) == []
