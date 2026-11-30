"""Strategy: the frozen `StrategyBackend` protocol and its result models (`protocol`), the strategy
settings (`config`), the points table (`points`), and Track A's baseline backend (A2).

Imports `parc.core`, `parc.data`, `parc.features` and `parc.rules` only (D50). Only
`parc.strategy.expost` may call `actual_strategy` or `actual_sc_windows` (CLAUDE.md invariant 4).
"""

from parc.strategy.protocol import (
    Action,
    DecisionAuditResult,
    FutureOrPastLap,
    RaceModelState,
    StrategyBackend,
    TracePoint,
    Verdict,
    WhatIfResult,
    classify_verdict,
)

__all__ = [
    "Action",
    "DecisionAuditResult",
    "FutureOrPastLap",
    "RaceModelState",
    "StrategyBackend",
    "TracePoint",
    "Verdict",
    "WhatIfResult",
    "classify_verdict",
]
