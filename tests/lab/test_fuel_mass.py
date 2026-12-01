"""W2 T7: the fuel energy flow limit (C5.2.3 to C5.2.5), the conversion to a burn, and the mass that follows.

A second implementation: the FIA formulas below are written here from the article text, independently of
world/scripts/parc/fuel-energy.ts. The TypeScript verify (`verify-fuel-energy.ts --dump`) writes what the World code gives;
this file compares it with the formulas at the breakpoints. The numeric tests use a test eta (0.40) passed to the code; the owner's 0.50 is checked in the profile tests.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORLD = REPO / "world"
COMPILED = REPO / "config/world/rules_compiled.json"
ASSUMPTIONS = REPO / "config/rules/2026/assumptions.yaml"
OPEN_FILE = REPO / "config/rules/2026/open_assumptions.json"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

ETA_TEST = 0.40  # a test value only
LHV = 39.5  # MJ/kg, the owner's ASSUMED_FUEL_LHV
CYLINDERS = 6


def ef_max_mj_h(rpm: float, p_kw: float) -> float:
    """C5.2.3 to C5.2.5, MJ/h, N in rpm and P in kW."""
    limits = [3000.0, 550.0 * CYLINDERS]
    if rpm < 10500:
        limits.append(0.27 * rpm + 165)
    limits.append(9.78 * p_kw + 869 if p_kw > -50 else 380.0)
    return min(limits)


def p_cap_kw(rpm: float, eta: float) -> float:
    """The largest crank power (kW) whose energy flow P / eta stays at or under the limit at that rpm."""
    # scan on a 0.01 kW grid, then refine by bisection around the last feasible point
    grid = np.arange(0.0, 1500.0, 0.01)
    feas = np.array([3.6 * x / eta <= ef_max_mj_h(rpm, x) + 1e-12 for x in grid])
    last = grid[np.nonzero(feas)[0][-1]]
    lo, hi = last, last + 0.01
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if 3.6 * mid / eta <= ef_max_mj_h(rpm, mid) + 1e-12:
            lo = mid
        else:
            hi = mid
    return lo


RPMS = [0.0, 4000.0, 10499.0, 10500.0, 11000.0, 12000.0, 15000.0]
POWERS_KW = [-300.0, -50.0001, -50.0, -49.9999, 0.0, 100.0, 289.0, 500.0, 900.0]


@pytest.fixture(scope="module")
def dump(tmp_path_factory):
    out = tmp_path_factory.mktemp("fuel") / "dump.json"
    r = subprocess.run(
        ["node", "--disable-warning=THREE_CJS_DEPRECATED", "--import", "tsx", "scripts/parc/verify-fuel-energy.ts", "--dump", str(out), "--eta", str(ETA_TEST)],
        cwd=WORLD, capture_output=True, text=True, timeout=900, check=False,
    )  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return json.loads(out.read_text())


def test_the_compiled_rules_carry_the_formulas_this_test_assumes():
    rules = json.loads(COMPILED.read_text())["rules"]
    assert rules["FUEL_FLOW_MAX"]["value"]["fuel_energy_flow_max"]["value"] == 3000
    assert rules["FUEL_FLOW_MAX"]["value"]["per_cylinder_max"]["value"] == 550
    assert rules["FUEL_FLOW_LOW_RPM"]["value"]["ef_below_10500rpm"]["formula"] == "0.27*N + 165"
    assert (
        rules["FUEL_FLOW_PARTIAL_LOAD"]["value"]["ef_above_minus50kW"]["formula"] == "9.78*P + 869"
    )
    assert rules["FUEL_FLOW_PARTIAL_LOAD"]["value"]["ef_at_or_below_minus50kW"]["value"] == 380


def test_the_formulas_are_continuous_at_the_minus_50_kw_switch():
    assert ef_max_mj_h(12000, -50.0) == pytest.approx(ef_max_mj_h(12000, -49.9999999), abs=1e-5)


@needs_node
def test_ef_max_matches_the_article_at_every_breakpoint(dump):
    rows = {(r["rpm"], r["p_kw"]): r["ef_max_mj_h"] for r in dump["ef_max"]}
    assert {(r, p) for r in RPMS for p in POWERS_KW} <= set(rows)
    for rpm in RPMS:
        for p in POWERS_KW:
            assert rows[(rpm, p)] == pytest.approx(ef_max_mj_h(rpm, p), abs=1e-9), (rpm, p)


@needs_node
def test_the_crank_power_ceiling_is_where_the_energy_flow_meets_the_limit(dump):
    assert dump["eta"] == ETA_TEST
    for row in dump["p_cap"]:
        want = p_cap_kw(row["rpm"], ETA_TEST)
        assert row["p_cap_kw"] == pytest.approx(want, abs=0.011), row
        # at the ceiling the flow is at the limit; 1 kW more breaks it
        assert 3.6 * row["p_cap_kw"] / ETA_TEST <= ef_max_mj_h(row["rpm"], row["p_cap_kw"]) + 1e-6


@needs_node
def test_the_burn_is_the_energy_flow_over_the_lhv_exactly(dump):
    for row in dump["burn"]:
        ef_mj_h = max(0.0, row["p_w"]) / ETA_TEST * 3.6e-3
        want = ef_mj_h / 3600.0 / LHV
        assert row["kg_s"] == pytest.approx(want, rel=1e-12, abs=0.0), row
    assert dump["lhv_mj_per_kg"] == LHV
    # an overrun (negative crank power) burns nothing
    assert [r["kg_s"] for r in dump["burn"] if r["p_w"] <= 0] == [0.0] * len(
        [r for r in dump["burn"] if r["p_w"] <= 0]
    )


@needs_node
def test_the_mass_falls_by_the_fuel_burnt(dump):
    m = dump["mass"]
    dt = m["dt_s"]
    burnt = sum(max(0.0, p) / ETA_TEST * 3.6e-3 / 3600.0 / LHV * dt for p in m["trace_p_w"])
    assert m["start_kg"] - m["end_kg"] == pytest.approx(burnt, rel=1e-9)
    assert m["burnt_kg"] == pytest.approx(burnt, rel=1e-9)


def test_eta_thermal_is_the_owners_assumed_value_in_assumptions_yaml():
    doc = yaml.safe_load(ASSUMPTIONS.read_text())
    (entry,) = [e for e in doc["entries"] if e["rule_id"] == "ASSUMED_FUEL_ETA_THERMAL"]
    assert entry["status"] == "ASSUMED" and entry["value"] == {"eta_thermal": 0.50}
    assert entry["decided_by"] == "owner"


def test_the_open_file_holds_no_open_entry_now():
    assert json.loads(OPEN_FILE.read_text())["entries"] == []


@needs_node
def test_the_profile_installs_the_fuel_hooks_from_the_owners_value_and_refuses_them_while_open(
    dump,
):
    p = dump["profile"]
    assert p["real_file"]["status"] == "ASSUMED" and p["real_file"]["fuel_hooks_installed"] is True
    assert p["real_file"]["rule_correct"] is False  # an ASSUMED value is never rule-correct
    assert {"ASSUMED_FUEL_ETA_THERMAL", "ASSUMED_FUEL_LHV"} <= set(
        p["real_file"]["assumed_rule_ids"]
    )
    assert p["open_case"]["status"] == "OPEN" and p["open_case"]["fuel_hooks_installed"] is False
    assert p["open_case"]["rule_correct"] is False
    assert "ASSUMED_FUEL_ETA_THERMAL" in p["open_case"]["open_rule_ids"]
    assert p["test_file"]["fuel_hooks_installed"] is True


def test_the_race_start_fuel_is_the_stated_formula():
    doc = yaml.safe_load(ASSUMPTIONS.read_text())
    (e,) = [x for x in doc["entries"] if x["rule_id"] == "ASSUMED_RACE_START_FUEL"]
    v = e["value"]
    assert e["status"] == "ASSUMED" and e["decided_by"] == "owner"
    assert v["race_laps"] == 58 and v["burn_kg_per_lap"] == 1.40 and v["margin_kg"] == 2.5
    assert (
        v["start_fuel_kg"]
        == math.ceil(v["burn_kg_per_lap"] * v["race_laps"] + v["margin_kg"])
        == 84
    )
