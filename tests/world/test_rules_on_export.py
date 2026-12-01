"""Rules-on World exports (W2 T6): the profile, the declared energy counting point, the DC-bus channels."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from parc.world import energy_reconcile as ER
from parc.world import export_parquet as P
from parc.world import rules_audit as RA
from parc.world.contracts import ResourceChannel

ROOT = Path(__file__).resolve().parents[2]
CHANNEL_SCHEMA = ROOT / "contracts" / "jsonschema" / "v1" / "resource_channel.schema.json"


def _channel(**kw):
    base = {
        "name": "ers_dc_bus_peak_deploy_kw",
        "scope": "vehicle",
        "wheel": None,
        "zone": None,
        "unit": "kW",
        "sign_convention": "not signed",
        "physical_definition": "largest DC-bus deploy power in the sample interval",
        "time_basis": "max_over_sample_interval",
        "sampling": "read and reset every field update; the maximum over the interval",
        "validity": {"min": 0, "max": None, "condition": None},
        "source": "VehiclePhysics.busPeak",
        "availability": {"status": "available", "reason": None},
    }
    return {**base, **kw}


def test_a_maximum_over_the_sample_interval_is_a_declared_time_basis():
    assert ResourceChannel.model_validate(_channel()).time_basis == "max_over_sample_interval"
    schema = json.loads(CHANNEL_SCHEMA.read_text())
    assert "max_over_sample_interval" in schema["properties"]["time_basis"]["enum"]


def test_other_time_bases_are_still_refused():
    with pytest.raises(ValueError):
        ResourceChannel.model_validate(_channel(time_basis="peak"))


# --- a real rules-on export (needs node) ------------------------------------------------------------------


WORLD = ROOT / "world"
VALIDATOR = ROOT / "contracts" / "ts" / "validate.mjs"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@pytest.fixture(scope="module")
def rules_on_export(tmp_path_factory):
    out = tmp_path_factory.mktemp("rules_on") / "run"
    cmd = [
        "node", "--disable-warning=THREE_CJS_DEPRECATED", "--import", "tsx",
        "scripts/parc/race-export.ts", "--track", "rwanda_official_short", "--car", "f12026-car",
        "--laps", "1", "--cars", "2", "--seed", "1", "--damage", "off", "--trace-hz", "120",
        "--rules-profile", "rules_2026_v1", "--out-dir", str(out),
    ]  # fmt: skip
    r = subprocess.run(cmd, cwd=WORLD, capture_output=True, text=True, timeout=600, check=False)
    assert r.returncode == 0, r.stderr
    return out


@pytest.fixture(scope="module")
def converted(rules_on_export, tmp_path_factory):
    dst = tmp_path_factory.mktemp("rules_on_pq") / "pq"
    P.convert_json_export(rules_on_export, dst)
    return P.read_parquet_export(dst)


@needs_node
def test_the_manifest_records_the_profile_and_the_hashes_of_its_sources(rules_on_export):
    m = json.loads((rules_on_export / "manifest.json").read_text())
    wp = m["replay"]["world_parameters"]

    def sha(path):
        return "sha256:" + hashlib.sha256((ROOT / path).read_bytes()).hexdigest()

    assert m["conventions_version"] == "0.2" and wp["energy_counting_point"] == "dc_bus"
    assert m["replay"]["inputs"]["rules_profile"] == "rules_2026_v1"
    assert wp["rules_assumptions_sha256"] == sha("config/rules/2026/assumptions.yaml")
    assert wp["rules_event_sha256"] == sha("config/rules/2026/events/rise_motordrome_short.yaml")
    assert wp["rules_compiled_sha256"] == sha("config/world/rules_compiled.json")
    assert m["config_hashes"]["rules"]["hash"] == wp["rules_compiled_sha256"]
    assert wp["rule_correct"] is False
    assert {"ASSUMED_FUEL_LHV", "ASSUMED_FUEL_ETA_THERMAL"} <= set(
        wp["rules_assumed_rule_ids"].split(",")
    )
    assert "ASSUMED_FUEL_LHV" not in wp["rules_not_used_ids"].split(",")


@needs_node
@pytest.mark.skipif(
    not (ROOT / "contracts/ts/node_modules/ajv").is_dir(),
    reason="contracts/ts/node_modules is missing",
)
def test_the_rules_on_export_passes_the_cross_language_contract(rules_on_export):
    r = subprocess.run(
        ["node", str(VALIDATOR), "replay", str(rules_on_export)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stdout + r.stderr


@needs_node
def test_the_rules_on_export_closes_on_the_declared_counting_point(converted):
    report = ER.reconcile_energy(converted.manifest, converted.tables["traces"], ER.load_settings())
    assert report.counting_point == "dc_bus"
    assert report.findings == [], report.findings


@needs_node
def test_the_audit_runs_on_the_rules_on_export_and_its_caps_are_not_exceeded(converted):
    report = RA.audit_rules(converted.manifest, converted.tables["traces"], RA.load_settings())
    assert not report.not_auditable  # 120 Hz: every check is possible
    assert not [
        f
        for f in report.violations()
        if f.code
        in {"dc_cap_exceeded", "dc_ceiling_exceeded", "recharge_exceeded", "store_swing_exceeded"}
    ]


@needs_node
def test_the_rules_on_run_has_no_rule_violation(converted):
    report = RA.audit_rules(converted.manifest, converted.tables["traces"], RA.load_settings())
    assert report.violations() == []
