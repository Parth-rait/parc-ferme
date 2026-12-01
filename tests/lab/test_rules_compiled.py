"""The compiled rules for the World (W2 T3): canonical JSON, deterministic, hashed."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from parc.lab.rules_compile import compile_rules, compiled_sha256, render_compiled

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"
COMPILED = REPO / "config/world/rules_compiled.json"
HASH_FILE = REPO / "config/world/rules_compiled.sha256"
SCRIPT = REPO / "scripts/rules/compile_rules.py"
ON = date(2026, 10, 19)


def test_compile_is_deterministic_and_canonical():
    a = render_compiled(compile_rules(BUNDLE, on=ON))
    b = render_compiled(compile_rules(BUNDLE, on=ON))
    assert a == b
    assert a.endswith("\n") and "\n" not in a[:-1]
    parsed = json.loads(a)
    assert list(parsed) == sorted(parsed)  # keys sorted
    assert json.dumps(parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n" == a


def test_compiled_content_states_open_rules_and_is_not_rule_correct():
    doc = compile_rules(BUNDLE, on=ON)
    assert doc["rule_correct"] is False
    assert "ERSK_CAP_RESTRICTED_SECTORS" in doc["open_rule_ids"]
    assert (
        doc["rules"]["ERSK_CAP_RESTRICTED_SECTORS"]["value"] is None
    )  # OPEN values are never filled in
    # promoted by the T12 corrections (C14, C15, C16, C17): sourced, carried with their values, not open
    for rid in (
        "ERSK_DC_POWER_MAX",
        "ES_SOC_SWING",
        "FUEL_FLOW_PARTIAL_LOAD",
        "TYRE_TWO_SPECIFICATIONS_RULE",
    ):
        assert rid not in doc["open_rule_ids"], rid
        assert doc["rules"][rid]["status"] == "SOURCED_UNVERIFIED", rid
        assert doc["rules"][rid]["value"] is not None, rid
    assert doc["rules"]["ERSK_DC_POWER_MAX"]["value"]["ers_k_dc_power_max"]["value"] == 350
    assert doc["rules"]["ERSK_CAP_NORMAL"]["status"] == "SOURCED_UNVERIFIED"
    assert doc["on"] == "2026-10-19" and doc["event"] is None
    assert doc["bundle_sha256"].startswith("sha256:")


def test_compiled_hash_matches_the_bytes():
    text = render_compiled(compile_rules(BUNDLE, on=ON))
    assert compiled_sha256(text) == "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_committed_file_and_hash_are_current():
    text = render_compiled(compile_rules(BUNDLE, on=ON))
    assert COMPILED.read_text(encoding="utf-8") == text
    assert (
        HASH_FILE.read_text(encoding="utf-8").strip()
        == f"{compiled_sha256(text)}  rules_compiled.json"
    )


def test_the_script_regenerates_identical_bytes(tmp_path):
    out = tmp_path / "rules_compiled.json"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--on",
            "2026-10-19",
            "--out",
            str(out),
            "--hash-out",
            str(tmp_path / "h.sha256"),
        ],
        check=True,
        cwd=REPO,
    )
    assert out.read_bytes() == COMPILED.read_bytes()


def test_a_changed_bundle_changes_the_hash(tmp_path):
    other = tmp_path / "b.yaml"
    other.write_text(
        BUNDLE.read_text(encoding="utf-8").replace("effective_to: null", "effective_to: null", 1)
        + "\n# x\n"
    )
    a = compiled_sha256(render_compiled(compile_rules(BUNDLE, on=ON)))
    b = compiled_sha256(render_compiled(compile_rules(other, on=ON)))
    assert a != b
