"""`ParcStrategyBackend`: Track A's `StrategyBackend` protocol, answered by Track B.

Status: EXPERIMENTAL and UNAVAILABLE FOR EVERY RACE. The Lab is a reduced toy model on synthetic
30-lap races with ASSUMED coefficients. It returns seconds, not expected points, positions or
calibrated probabilities, and no publication reader (W9) maps a Track A race id to a fitted model.
So this backend answers with `status="unavailable"` and a reason, never with an invented figure
(protocol: "a failed model never returns an option"). The only `ok` path is none. When W9 lands,
the same class gains a real computation without changing its signatures.

Rules followed (protocol module docstring, D28, D38):
- every figure, once one exists, is MODELLED, with source starting with `advanced_ecm_v1`;
- every result, unavailable ones included, carries the Track B caveat in `caveats`;
- `FutureOrPastLap` is raised before any refusal, as the baseline does;
- `RaceNotEligible` is never imported here (it lives in `parc.data`). The registration side passes
  the class as `not_eligible`; without it, `fit_at_cut` raises `BridgeUnavailable`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from parc.core import RefusalCode
from parc.strategy.protocol import (
    DecisionAuditResult,
    FutureOrPastLap,
    RaceModelState,
    WhatIfResult,
)

BACKEND_NAME = "advanced_ecm_v1"
CAVEAT = (
    "Track B experimental: Lab toy model with ASSUMED coefficients until calibrated on real data. "
    "Simulator output, MODELLED; not a real strategy call, and a person makes the call."
)
NO_MODEL_REASON = (
    "Track B has no calibrated model for this race: the Lab is a reduced toy model with ASSUMED "
    "coefficients, and the W9 reader of Track A's publication is not built, so no race id maps "
    "to a fitted model."
)


class BridgeUnavailable(RuntimeError):
    """`fit_at_cut` cannot return a model (the protocol gives it no status)."""


class ParcStrategyBackend:
    name = BACKEND_NAME

    def __init__(
        self,
        *,
        not_eligible: Callable[[RefusalCode], Exception] | None = None,
        refusal_of: Callable[[str], RefusalCode | None] | None = None,
    ) -> None:
        """`not_eligible` builds the registration side's RaceNotEligible from a code.
        `refusal_of(race_id)` returns the refusal of an ineligible race, or None (no hook: none)."""
        self._not_eligible = not_eligible
        self._refusal_of = refusal_of

    # -- helpers

    def _refusal(self, race_id: str) -> RefusalCode | None:
        return self._refusal_of(race_id) if self._refusal_of else None

    def _caveats(self) -> list[str]:
        return [CAVEAT]

    def _unavailable_what_if(self, refusal: RefusalCode | None) -> WhatIfResult:
        return WhatIfResult(
            baseline_action=None, alt_action=None, baseline_exp_pts=None, alt_exp_pts=None,
            delta_pts=None, ci_90=None, p_alt_better=None, distinguishable=None,
            position_dist_baseline=None, position_dist_alt=None, projected_lap_trace=None,
            mc_se=None, param_se=None, priors_dominant=[], prior_sources={},
            inventory_unverified=False, backend_name=BACKEND_NAME, status="unavailable",
            refusal=refusal, reason=None if refusal else NO_MODEL_REASON, caveats=self._caveats(),
        )

    def _unavailable_audit(
        self, race_id: str, driver: str, decision_lap: int, refusal: RefusalCode | None
    ) -> DecisionAuditResult:
        return DecisionAuditResult(
            race_id=race_id, driver=driver, decision_lap=decision_lap, verdict=None,
            threshold_verdicts=None, ex_ante_regret_pts=None, ex_post_regret_pts=None,
            p_poor_ex_ante=None, p_poor_ex_post=None, ci_90=None, recommended_action=None,
            actual_action=None, priors_dominant=[], prior_sources={}, inventory_unverified=False,
            backend_name=BACKEND_NAME, status="unavailable", refusal=refusal,
            reason=None if refusal else NO_MODEL_REASON, caveats=self._caveats(),
        )

    # -- StrategyBackend

    def fit_at_cut(self, race_id: str, cut_lap: int) -> RaceModelState:
        refusal = self._refusal(race_id)
        if refusal is not None and self._not_eligible is not None:
            raise self._not_eligible(refusal)
        raise BridgeUnavailable(f"{race_id} at lap {cut_lap}: {NO_MODEL_REASON}")

    def evaluate_decision(
        self, race_id: str, driver: str, decision_lap: int, view_lap: int | None = None
    ) -> DecisionAuditResult:
        view = decision_lap if view_lap is None else view_lap
        if decision_lap < 1 or decision_lap > view:
            raise FutureOrPastLap(
                f"decision lap {decision_lap} must be at least 1 and at most the view lap {view}"
            )
        return self._unavailable_audit(race_id, driver, decision_lap, self._refusal(race_id))

    def run_what_if(
        self,
        race_id: str,
        driver: str,
        cut_lap: int,
        alt_pit_lap: int | None,
        alt_compound: str | None,
        alt_stops: int | None = None,
        n_runs: int = 500,
        seed: int = 42,
    ) -> WhatIfResult:
        if alt_pit_lap is not None and alt_pit_lap <= cut_lap:
            raise FutureOrPastLap(
                f"the alternative stop (lap {alt_pit_lap}) must come after the cut (lap {cut_lap})"
            )
        return self._unavailable_what_if(self._refusal(race_id))


def make_backend(store: Any, strategy: Any, **kwargs: Any) -> ParcStrategyBackend:
    """Registration factory: `factory(store, strategy)` as Track A's server calls it. `store` and
    `strategy` are not read: nothing here can use Track A's race data yet (see module docstring)."""
    return ParcStrategyBackend(**kwargs)
