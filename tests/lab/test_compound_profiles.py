"""W2 T8: the owner's per-compound tyre profiles (ASSUMED_COMPOUND_PROFILES in assumptions.yaml).

A second implementation of the invariants, read from the YAML (the World reads the compiled JSON): every wear curve starts at
0 km and 100 %, km rises, grip never rises; the durability order soft < medium < hard; the heating multipliers rise with the
compound. All values are ASSUMED and never calibrated to real data.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
ASSUMPTIONS = REPO / "config/rules/2026/assumptions.yaml"
RUN_INPUTS = REPO / "config/world/rules_run_inputs_rise_motordrome_short.json"
SLOTS = ("soft", "medium", "hard")


def profiles() -> dict:
    doc = yaml.safe_load(ASSUMPTIONS.read_text(encoding="utf-8"))
    (e,) = [x for x in doc["entries"] if x["rule_id"] == "ASSUMED_COMPOUND_PROFILES"]
    return e


def km_at(curve: list[list[float]], pct: float) -> float:
    for (k0, g0), (k1, g1) in zip(curve, curve[1:], strict=False):
        if g1 <= pct:
            return k0 + (g0 - pct) * (k1 - k0) / (g0 - g1)
    return float("inf")


def test_the_entry_is_assumed_owner_decided_and_says_so():
    e = profiles()
    assert e["status"] == "ASSUMED" and e["decided_by"] == "owner"
    assert set(e["value"]) == set(SLOTS)


@pytest.mark.parametrize("slot", SLOTS)
def test_each_wear_curve_is_monotone_and_starts_new(slot):
    c = profiles()["value"][slot]["wear_curve_km_to_grip_pct"]
    assert c[0] == [0, 100]
    assert all(b[0] > a[0] and b[1] <= a[1] for a, b in zip(c, c[1:], strict=False))
    assert c[-1][1] > 0


def test_a_harder_compound_lasts_longer():
    c = {s: profiles()["value"][s]["wear_curve_km_to_grip_pct"] for s in SLOTS}
    for pct in (99.0, 97.0, 96.0, 90.0, 80.0):
        a, b, h = (km_at(c[s], pct) for s in SLOTS)
        assert a < b < h, pct
    assert c["soft"][-1][0] < c["medium"][-1][0] < c["hard"][-1][0]


def test_the_core_heating_multipliers_rise_with_the_compound_and_soft_is_the_reference():
    v = profiles()["value"]
    m = [v[s]["core_heating_multiplier"] for s in SLOTS]
    assert m[0] == 1.0 and m[0] < m[1] < m[2]


def test_the_run_inputs_carry_the_same_values():
    run = json.loads(RUN_INPUTS.read_text())["assumptions"]["ASSUMED_COMPOUND_PROFILES"]
    assert run["status"] == "ASSUMED" and run["value"] == profiles()["value"]
