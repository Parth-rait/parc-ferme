"""Track B's own mapping tests for ParcStrategyBackend (no Track A data, no network)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from parc.bridge.parc_backend import CAVEAT, BridgeUnavailable, ParcStrategyBackend, make_backend
from parc.core import RefusalCode
from parc.strategy.protocol import (
    DecisionAuditResult,
    FutureOrPastLap,
    StrategyBackend,
    WhatIfResult,
)

SRC = Path(__file__).resolve().parents[2] / "src" / "parc" / "bridge"


class _NotEligible(RuntimeError):
    def __init__(self, code):
        super().__init__(str(code))
        self.code = code


def test_is_a_strategy_backend_named_for_track_b():
    b = ParcStrategyBackend()
    assert isinstance(b, StrategyBackend)
    assert b.name == "advanced_ecm_v1"


def test_what_if_is_unavailable_with_caveat_and_reason_never_ok():
    r = ParcStrategyBackend().run_what_if("2024_monza", "AAA", 20, 30, "H")
    assert isinstance(r, WhatIfResult)
    assert r.status == "unavailable" and r.refusal is None
    assert r.delta_pts is None and r.alt_exp_pts is None
    assert r.backend_name == "advanced_ecm_v1"
    assert CAVEAT in r.caveats and "no calibrated model" in r.reason


def test_audit_is_unavailable_with_caveat():
    r = ParcStrategyBackend().evaluate_decision("2024_monza", "AAA", 20)
    assert isinstance(r, DecisionAuditResult)
    assert r.status == "unavailable" and r.verdict is None and r.ex_post_regret_pts is None
    assert CAVEAT in r.caveats


def test_refusal_hook_is_returned_as_refusal():
    b = ParcStrategyBackend(refusal_of=lambda rid: RefusalCode.UNSUPPORTED_RACE_CONDITION)
    r = b.run_what_if("2024_wet", "AAA", 20, None, None)
    assert r.status == "unavailable" and r.refusal == RefusalCode.UNSUPPORTED_RACE_CONDITION
    assert r.reason is None


def test_alt_stop_not_after_cut_raises_future_or_past_lap():
    with pytest.raises(FutureOrPastLap):
        ParcStrategyBackend().run_what_if("2024_monza", "AAA", 20, 20, "H")


def test_decision_lap_after_view_lap_raises():
    with pytest.raises(FutureOrPastLap):
        ParcStrategyBackend().evaluate_decision("2024_monza", "AAA", 30, view_lap=20)


def test_fit_at_cut_without_hook_raises_bridge_unavailable():
    with pytest.raises(BridgeUnavailable):
        ParcStrategyBackend().fit_at_cut("2024_monza", 20)


def test_fit_at_cut_raises_injected_not_eligible_on_refusal():
    b = ParcStrategyBackend(
        not_eligible=_NotEligible, refusal_of=lambda rid: RefusalCode.INSUFFICIENT_DATA
    )
    with pytest.raises(_NotEligible) as exc:
        b.fit_at_cut("2024_thin", 5)
    assert exc.value.code == RefusalCode.INSUFFICIENT_DATA


def test_factory_returns_backend_and_ignores_store_and_strategy():
    b = make_backend(store=object(), strategy=object())
    assert isinstance(b, ParcStrategyBackend)


def test_bridge_imports_only_core_and_protocol():
    """CLAUDE.md invariant 9: parc.bridge may import parc.core and the protocol module only."""
    allowed = {"parc.core", "parc.strategy.protocol"}
    for path in SRC.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                if name.split(".")[0] == "world":
                    pytest.fail(f"{path.name} imports world/")
                if name.split(".")[0] == "parc" and not name.startswith("parc.bridge"):
                    assert name in allowed, f"{path.name} imports {name}"
