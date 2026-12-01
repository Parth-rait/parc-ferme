"""Tyre-set legality (W3 stream 2): the Python rules, the TypeScript mirror on one fixture, the config and the plan refusals."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from parc.world import pit_config as PC
from parc.world.tyre_legality import TyreRules, check_usage, inventory

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "contracts/fixtures/tyre_legality_cases_v0.json"
YAML = ROOT / "config/world/pit_defaults.yaml"
JSON = ROOT / "config/world/pit_defaults.json"
WORLD = ROOT / "world"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _cases():
    doc = json.loads(CASES.read_text())
    return doc, doc["cases"], doc["cases_small"]


def test_the_inventory_is_2_hard_3_medium_8_soft():
    inv = inventory(TyreRules())
    assert len(inv) == 13 and sorted(set(inv.values())) == ["hard", "medium", "soft"]
    assert [sum(1 for v in inv.values() if v == s) for s in ("hard", "medium", "soft")] == [2, 3, 8]


def test_every_fixture_case_gives_the_expected_findings():
    doc, main, small = _cases()
    for c in main:
        assert [
            list(x) for x in check_usage(TyreRules(**doc["rules"]), c["used"], c["finished"])
        ] == c["expect"], c["name"]
    for c in small:
        assert [
            list(x) for x in check_usage(TyreRules(**doc["rules_small"]), c["used"], c["finished"])
        ] == c["expect"], c["name"]


@needs_node
def test_the_typescript_mirror_gives_the_same_findings_on_the_same_fixture():
    r = subprocess.run(
        [
            "node",
            "--disable-warning=THREE_CJS_DEPRECATED",
            "--import",
            "tsx",
            "scripts/parc/verify-pit.ts",
            "--cases",
            str(CASES),
        ],
        cwd=WORLD,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stderr[-800:]
    got = json.loads(r.stdout.strip().splitlines()[-1])
    _, main, small = _cases()
    assert [x["findings"] for x in got["main"]] == [c["expect"] for c in main]
    assert [x["findings"] for x in got["small"]] == [c["expect"] for c in small]


@needs_node
def test_the_typescript_pit_checks_pass():
    r = subprocess.run(
        [
            "node",
            "--disable-warning=THREE_CJS_DEPRECATED",
            "--import",
            "tsx",
            "scripts/parc/verify-pit.ts",
        ],
        cwd=WORLD,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, (r.stdout + r.stderr)[-2000:]
    assert "FAIL" not in r.stdout


def test_pit_defaults_are_labelled_and_the_json_is_what_the_yaml_gives():
    raw = yaml.safe_load(YAML.read_text())
    for name, e in raw["entries"].items():
        assert e["status"] in {"ASSUMED", "SOURCED_UNVERIFIED"} and len(e["source"]) > 10, name
    assert (
        raw["entries"]["stationary_s"]["status"] == "ASSUMED"
        and raw["entries"]["max_merge_hold_s"]["status"] == "ASSUMED"
    )
    assert JSON.read_bytes() == PC.canonical_json(YAML).encode("utf-8")
    assert (
        json.loads(JSON.read_text())["yaml_sha256"]
        == "sha256:" + hashlib.sha256(YAML.read_bytes()).hexdigest()
    )
    d = PC.load_defaults(YAML)
    assert (d["stationary_s"], d["merge_headway_s"], d["stationary_spread_s"]) == (2.5, 1.0, 0.0)
    assert TyreRules.from_defaults(d) == TyreRules()


@pytest.mark.parametrize(
    "name,value", [("stationary_s", -1.0), ("hard_sets", 1.5), ("merge_headway_s", float("nan"))]
)
def test_a_bad_defaults_file_is_refused(tmp_path, name, value):
    r = yaml.safe_load(YAML.read_text())
    r["entries"][name]["value"] = value
    p = tmp_path / "d.yaml"
    p.write_text(yaml.safe_dump(r))
    with pytest.raises(ValueError):
        PC.load_defaults(p)
