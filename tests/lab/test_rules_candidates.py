"""The OPEN-candidates file (W2 T4): FIA text candidates for OPEN rules, for allow-open World runs only."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from parc.lab.rules_compile import compile_open_candidates, render_compiled

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"
OUT = REPO / "config/world/rules_open_candidates.json"
ON = date(2026, 10, 19)


def test_candidates_cover_the_open_rules_the_curves_need():
    doc = compile_open_candidates(BUNDLE, on=ON)
    assert doc["warning"].startswith("NOT RULES")
    # ERSK_CAP_RESTRICTED_SECTORS is the one curve input still OPEN; the DC maximum was promoted (C14)
    assert "ERSK_CAP_RESTRICTED_SECTORS" in doc["candidates"]
    assert doc["candidates"]["ERSK_CAP_RESTRICTED_SECTORS"]["cap_below_310"]["value"] == 250
    for rid in ("ERSK_DC_POWER_MAX", "ES_SOC_SWING", "FUEL_FLOW_PARTIAL_LOAD"):
        assert rid not in doc["candidates"], f"{rid} is sourced now and is not a candidate"


def test_candidates_never_include_a_sourced_rule():
    doc = compile_open_candidates(BUNDLE, on=ON)
    assert "ERSK_CAP_NORMAL" not in doc["candidates"]


def test_committed_candidates_file_is_current_and_deterministic():
    text = render_compiled(compile_open_candidates(BUNDLE, on=ON))
    assert text == render_compiled(compile_open_candidates(BUNDLE, on=ON))
    assert OUT.read_text(encoding="utf-8") == text
    assert json.loads(text)["bundle_sha256"].startswith("sha256:")
