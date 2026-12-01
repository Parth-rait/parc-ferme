"""The race-events hook against a fake field (S1-4 catch-up, S1-5) and a short scripted World race (slow, opt in)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from parc.world import export_parquet as P
from parc.world import race_control_audit as RCA
from parc.world import rules_audit as RA

ROOT = Path(__file__).resolve().parents[2]
WORLD = ROOT / "world"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
NODE = ["node", "--disable-warning=THREE_CJS_DEPRECATED", "--import", "tsx"]


@needs_node
def test_the_hook_passes_the_fake_field_checks_catch_up_gaps_order_and_no_deadlock():
    r = subprocess.run(
        [*NODE, "scripts/parc/verify-race-events-hook.ts"],
        cwd=WORLD, capture_output=True, text=True, timeout=300, check=False,
    )  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert "FAIL" not in r.stdout and r.stdout.count("ok  ") >= 15


@needs_node
@pytest.mark.skipif(
    os.environ.get("PARC_RUN_SLOW_WORLD") != "1", reason="slow World run (about 4 min)"
)
def test_a_scripted_vsc_and_sc_race_passes_both_audits(tmp_path):
    out = tmp_path / "run"
    cmd = [
        *NODE, "scripts/parc/race-export.ts", "--track", "rwanda_official_short", "--car", "f12026-car",
        "--laps", "6", "--cars", "4", "--seed", "1", "--trace-hz", "10",
        "--rules-profile", "rules_2026_v1", "--race-events", "scripted", "--out-dir", str(out),
    ]  # fmt: skip
    r = subprocess.run(cmd, cwd=WORLD, capture_output=True, text=True, timeout=900, check=False)
    assert r.returncode == 0, r.stderr[-2000:]
    dst = tmp_path / "pq"
    P.convert_json_export(out, dst)
    c = P.read_parquet_export(dst)
    rows = json.loads((out / "race_control.json").read_text())
    params = json.loads((out / "race_control_params.json").read_text())
    kinds = [x["kind"] for x in rows if x["source"] == "race_control_machine"]
    for k in (
        "vsc_deployed",
        "vsc_green",
        "sc_deployed",
        "sc_pit_entry",
        "restart_green",
        "chequered",
    ):
        assert k in kinds
    rep = RCA.audit_race_control(params, rows, c.tables["traces"])
    assert not rep.violations(), rep.violations()[:5]
    assert not RA.audit_rules(c.manifest, c.tables["traces"], RA.load_settings()).violations()
