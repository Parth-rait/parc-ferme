"""The World's rules curves (world/scripts/parc/rules-curves.ts) and the Lab's (parc.lab.rules) on one speed grid.

The honest simple option: the TypeScript verify writes tests/world/fixtures/rules_caps_grid.json; this test
compares the Lab's caps to it on every speed. A drift on either side, or a recompiled rules file that the
fixture does not follow, fails here. A slow test regenerates the fixture with node and checks it is current.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from parc.lab.rules import RuleSet, ers_k_cap_kw

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests/world/fixtures/rules_caps_grid.json"
BUNDLE = REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"
HASH = REPO / "config/world/rules_compiled.sha256"


def grid() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def lab_rules() -> RuleSet:
    return RuleSet.from_bundle(BUNDLE, on=date(2026, 10, 19), allow_open=True)


def test_fixture_follows_the_current_compiled_rules():
    assert grid()["compiled_sha256"] == HASH.read_text(encoding="utf-8").split()[0]


@pytest.mark.parametrize(
    ("key", "overtake", "restricted"),
    [
        ("normal_kw", False, False),
        ("overtake_kw", True, False),
        ("restricted_normal_kw", False, True),
        ("restricted_overtake_kw", True, True),
    ],
)
def test_lab_caps_equal_the_world_caps_on_the_shared_grid(key, overtake, restricted):
    g, rules = grid(), lab_rules()
    assert len(g["speeds_kph"]) > 800
    worst = 0.0
    for v, ts in zip(g["speeds_kph"], g[key], strict=True):
        py = ers_k_cap_kw(v, overtake=overtake, restricted_race_sector=restricted, rules=rules)
        worst = max(worst, abs(py - ts))
    assert worst * 1000.0 < 1e-9, f"{key}: largest difference {worst * 1000.0} W"


PLAN_KNEES_KPH = (289.9, 290.0, 310.0, 337.5, 339.9, 340.0, 344.9, 345.0, 354.9, 355.0)


def test_the_grid_holds_every_breakpoint_of_the_plan_exactly():
    """W2 plan section 5: the exact boundary speeds are grid points, so the sweep cannot step over a knee."""
    assert set(PLAN_KNEES_KPH) <= set(grid()["speeds_kph"])


def test_the_grid_states_its_rule_correctness():
    g = grid()
    assert g["rule_correct"] is (g["open_rule_ids_used"] == [])
    assert lab_rules().rule_correct is (g["rule_correct"])


@pytest.mark.skipif(
    os.environ.get("PARC_RUN_SLOW_WORLD") != "1", reason="slow: set PARC_RUN_SLOW_WORLD=1"
)
def test_the_fixture_is_what_the_world_code_writes_now(tmp_path):
    node = shutil.which("node")
    assert node and (REPO / "world/node_modules").exists()
    out = tmp_path / "grid.json"
    subprocess.run(
        [
            node,
            "--disable-warning=THREE_CJS_DEPRECATED",
            "--import",
            "tsx",
            "scripts/parc/verify-rules-adapter.ts",
            "--write-grid",
            str(out),
        ],
        cwd=REPO / "world",
        check=True,
        timeout=600,
        env={**os.environ, "NEXT_PUBLIC_HOSTED_CONTENT": "0"},
    )
    assert out.read_text(encoding="utf-8") == FIXTURE.read_text(encoding="utf-8")
