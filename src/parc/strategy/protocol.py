"""The `StrategyBackend` protocol and its result models (D38, D49). Frozen when task A2 merges.

This module is the one runtime meeting point between the tracks: Track A's baseline backend
(`baseline_v1`) and Track B's backend over the Lab and the World (`advanced_ecm_v1`, W9) both
implement `StrategyBackend` and return the models below. Any change needs both owners (D38). It
imports `parc.core` only, so either backend can depend on it without depending on the other.

Every number is a `Figure` (CLAUDE.md invariant 1) and every figure here carries its `mode`
(`ex_ante` or `ex_post`, D49). In `WhatIfResult` and `DecisionAuditResult` every figure is
`MODELLED`, with a caveat, and its `source` starts with the result's `backend_name`. The figures of
`RaceModelState` keep their true label (`INFERRED` from the fit, `ASSUMED` for a default prior,
`MODELLED` where the backend says so) and also carry a mode.

**Unavailable results are valid results.** `status="unavailable"` means no recommendation: the
verdict, the actions and every figure are `None`, and `refusal` (for an ineligible race) or
`reason` (for a failure, such as an exception or a budget overrun) says why. A failed model never
returns an option because it ranked first (PLAN_TRACK_A.md, Global constraints).

**Laps.** A decision "pit at the end of lap N" is judged at the cut `N - 1`. In `run_what_if`,
`cut_lap` is the last lap the backend may read, and an alternative stop must come after it.

**Exceptions.**

- `fit_at_cut` has no status. It raises `parc.data.models.RaceNotEligible` (with its refusal code)
  for a race that is not eligible; eligibility is catalogue-level, so such a race is refused at
  every cut (D54).
- `run_what_if` and `evaluate_decision` never raise for an ineligible race: they return
  `status="unavailable"` with `refusal` set.
- Both raise `FutureOrPastLap` for an impossible lap: `run_what_if` when `alt_pit_lap <= cut_lap`;
  `evaluate_decision` when `decision_lap > view_lap` (`view_lap` defaults to `decision_lap`). The
  MCP and API layers return it as `INVALID_ARGUMENT` with a hint (D52).

**What-if semantics (D52).**

- `alt_stops` is the number of *further* stops after the cut, not the race total: "one stop in
  all instead of two" for a driver who has already stopped once is `alt_stops=0`.
- `alt_pit_lap` and `alt_compound` give the next stop. With both `None` and `alt_stops` set, the
  backend picks the best stop laps (and compounds) for that count.
- Enumeration is exhaustive over the legal alternatives (no shortlisting by isolated race time).
  Ties break by highest expected points, then fewest further stops, then earliest stop laps,
  then compound names.
- `inventory_unverified` is `True` whenever the alternative or the baseline plan includes at least
  one further stop, and `False` for a plan with none: the tyre-set inventory is not public and
  never checked in version one (D06, D63).

**Decision audit.**

- `decision_lap` is the in-lap judged; the `ex_ante` cut is `decision_lap - 1`.
- `view_lap` is the dashboard scrubber. The hindsight (`ex_post`) half is computed only when
  `view_lap` is the race's last lap.
- `actual_action` is only the stop made at `decision_lap` itself, nothing later: one stop
  (`pit_laps == [decision_lap]`) or none (empty lists, the driver stayed out).
- `recommended_action` is the best legal alternative at the cut, with all its further stops.

**Verdict mapping (D07).** Over parameter draws, a mode is *poor* when P(regret >= threshold) >=
0.8 and *sound* when it is <= 0.2 (the probabilities and the thresholds are in
`config/strategy.yaml`; the default threshold is 1 point, and verdicts are also reported at 0.5
and 2 points in `threshold_verdicts`, keyed "0.5", "1", "2"):

| ex_ante | ex_post | verdict |
|---|---|---|
| sound | sound | `good_call` |
| sound | poor | `unlucky` |
| poor | sound | `lucky` |
| poor | poor | `mistake` |
| anything else, either mode between | | `too_close_to_call` |
| any | not yet (view_lap before the flag) | `pending_hindsight`, ex_post fields `None` |

`classify_verdict` implements this table so every backend maps the same way.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from parc.core import Figure, RefusalCode

Verdict = Literal[
    "good_call", "unlucky", "lucky", "mistake", "too_close_to_call", "pending_hindsight"
]
Scenario = Literal["baseline", "alt"]
Status = Literal["ok", "unavailable"]


class FutureOrPastLap(ValueError):
    """A lap argument that cannot be evaluated: an alternative stop not after the cut, or a
    decision lap after the view lap."""


def classify_verdict(
    p_poor_ex_ante: float, p_poor_ex_post: float | None, poor: float, sound: float
) -> Verdict:
    """The D07 verdict from the two probabilities of a poor decision. `p_poor_ex_post` is None
    before the flag, which gives `pending_hindsight`."""
    if p_poor_ex_post is None:
        return "pending_hindsight"

    def state(p: float) -> str:
        if p >= poor:
            return "poor"
        if p <= sound:
            return "sound"
        return "between"

    table: dict[tuple[str, str], Verdict] = {
        ("sound", "sound"): "good_call",
        ("sound", "poor"): "unlucky",
        ("poor", "sound"): "lucky",
        ("poor", "poor"): "mistake",
    }
    return table.get((state(p_poor_ex_ante), state(p_poor_ex_post)), "too_close_to_call")


# ---- helpers for the validators ---------------------------------------------------------------


def _figures(obj: object) -> Iterator[tuple[str, Figure]]:
    """Every Figure inside a value, with a path for error messages: through models, dicts, lists
    and tuples."""
    if isinstance(obj, Figure):
        yield "", obj
    elif isinstance(obj, BaseModel):
        for name in type(obj).model_fields:
            for path, f in _figures(getattr(obj, name)):
                yield f"{name}{path and '.' + path}", f
    elif isinstance(obj, dict):
        for k, v in obj.items():
            for path, f in _figures(v):
                yield f"[{k}]{path and '.' + path}", f
    elif isinstance(obj, list | tuple):
        for i, v in enumerate(obj):
            for path, f in _figures(v):
                yield f"[{i}]{path and '.' + path}", f


def _require_modes(model: BaseModel) -> None:
    for path, f in _figures(model):
        if f.mode is None:
            raise ValueError(f"strategic figure {path} has no mode (D49)")


def _require_modelled(model: BaseModel, backend_name: str) -> None:
    for path, f in _figures(model):
        if f.evidence != "MODELLED":
            raise ValueError(f"figure {path} is {f.evidence}; simulator output is MODELLED")
        if not f.source.startswith(backend_name):
            raise ValueError(
                f"figure {path} has source {f.source!r}, which does not start with the "
                f"backend name {backend_name!r}"
            )


def _check_status(
    status: Status,
    refusal: RefusalCode | None,
    reason: str | None,
    core: dict[str, object],
) -> None:
    if status == "ok":
        if refusal is not None:
            raise ValueError("an ok result has no refusal")
        missing = [k for k, v in core.items() if v is None]
        if missing:
            raise ValueError(f"an ok result needs {', '.join(missing)}")
    else:
        if refusal is None and not (reason and reason.strip()):
            raise ValueError("an unavailable result needs a refusal or a reason")
        present = [k for k, v in core.items() if v is not None]
        if present:
            raise ValueError(f"an unavailable result has no {', '.join(present)}")


# ---- models ---------------------------------------------------------------------------------


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Action(_Frozen):
    """A sequence of stops. `pit_laps[i]` is the in-lap of stop i and `compounds[i]` the compound
    fitted at it. Empty lists mean no (further) stop."""

    pit_laps: list[int]
    compounds: list[str]

    @model_validator(mode="after")
    def _consistent(self) -> Action:
        if len(self.pit_laps) != len(self.compounds):
            raise ValueError("pit_laps and compounds must have the same length")
        if any(lap < 1 for lap in self.pit_laps):
            raise ValueError("a pit lap is at least 1")
        if any(b <= a for a, b in zip(self.pit_laps, self.pit_laps[1:], strict=False)):
            raise ValueError("pit_laps must be strictly increasing")
        if any(not c.strip() for c in self.compounds):
            raise ValueError("a compound name is not empty")
        return self


class TracePoint(_Frozen):
    """One lap of a projected trace, for one scenario."""

    lap: int
    scenario: Scenario
    gap_to_leader_s: Figure
    position: Figure


class RaceModelState(_Frozen):
    """The fitted race model at a cut.

    - `params`: driver bases, compound offsets as differences against the reference compound,
      wear rates and the fuel effect;
    - `prior_sources`: for each prior, `default`, `circuit_history`, or `weekend` with its
      sessions (A2b), or the race itself where the value came from this race's data;
    - `prior_influence`: the diagonal of H = (X'X + Lambda)^-1 Lambda per coefficient, and
      `priors_dominant` the coefficients where it (or H[k_c, f]) exceeds 0.5 (D01).
    """

    race_id: str
    cut_lap: int
    backend_name: str
    params: dict[str, Figure]
    prior_sources: dict[str, str]
    prior_influence: dict[str, Figure]
    priors_dominant: list[str]
    pit_loss_s: Figure
    sc_hazard: Figure

    @model_validator(mode="after")
    def _labelled(self) -> RaceModelState:
        if self.cut_lap < 0:
            raise ValueError("cut_lap is at least 0")
        _require_modes(self)
        return self


class DecisionAuditResult(_Frozen):
    """The review of the stop decision of `driver` at `decision_lap` (the in-lap judged; the
    `ex_ante` cut is `decision_lap - 1`).

    `ci_90` is the 90% confidence interval of the mean (`ex_ante_regret_pts`), mean +/- z * SE
    with SE = sd(per-run regret) / sqrt(N); `p_poor_*` are per-run fractions. `ex_ante_*` figures
    carry mode `ex_ante`, `ex_post_*` figures `ex_post`. `actual_action` is only the stop made at
    `decision_lap` itself: one stop with `pit_laps == [decision_lap]`, or none (empty lists).
    """

    race_id: str
    driver: str
    decision_lap: int
    verdict: Verdict | None
    threshold_verdicts: dict[str, Verdict] | None
    ex_ante_regret_pts: Figure | None
    ex_post_regret_pts: Figure | None
    p_poor_ex_ante: Figure | None
    p_poor_ex_post: Figure | None
    ci_90: tuple[Figure, Figure] | None
    recommended_action: Action | None
    actual_action: Action | None
    priors_dominant: list[str]
    prior_sources: dict[str, str]
    inventory_unverified: bool
    backend_name: str
    status: Status
    refusal: RefusalCode | None = None
    reason: str | None = None
    caveats: list[str]

    @field_validator("threshold_verdicts")
    @classmethod
    def _threshold_keys(cls, v: dict[str, Verdict] | None) -> dict[str, Verdict] | None:
        for key in v or {}:
            try:
                ok = float(key) > 0
            except ValueError:
                ok = False
            if not ok:
                raise ValueError(f"threshold key {key!r} is not a positive number of points")
        return v

    @model_validator(mode="after")
    def _consistent(self) -> DecisionAuditResult:
        _require_modes(self)
        _require_modelled(self, self.backend_name)
        for name in ("ex_ante_regret_pts", "p_poor_ex_ante"):
            f = getattr(self, name)
            if f is not None and f.mode != "ex_ante":
                raise ValueError(f"{name} carries mode ex_ante")
        for name in ("ex_post_regret_pts", "p_poor_ex_post"):
            f = getattr(self, name)
            if f is not None and f.mode != "ex_post":
                raise ValueError(f"{name} carries mode ex_post")
        if self.decision_lap < 1:
            raise ValueError("decision_lap is at least 1")
        if self.actual_action is not None and (
            len(self.actual_action.pit_laps) > 1
            or any(lap != self.decision_lap for lap in self.actual_action.pit_laps)
        ):
            raise ValueError("actual_action is only the stop at the decision lap")
        _check_status(
            self.status,
            self.refusal,
            self.reason,
            {
                "verdict": self.verdict,
                "threshold_verdicts": self.threshold_verdicts,
                "ex_ante_regret_pts": self.ex_ante_regret_pts,
                "p_poor_ex_ante": self.p_poor_ex_ante,
                "ci_90": self.ci_90,
                "recommended_action": self.recommended_action,
                "actual_action": self.actual_action,
            },
        )
        if self.status == "unavailable":
            if self.ex_post_regret_pts is not None or self.p_poor_ex_post is not None:
                raise ValueError("an unavailable result has no ex_post figures")
            return self
        pending = self.verdict == "pending_hindsight"
        has_post = self.ex_post_regret_pts is not None and self.p_poor_ex_post is not None
        any_post = self.ex_post_regret_pts is not None or self.p_poor_ex_post is not None
        if pending and any_post:
            raise ValueError("a pending_hindsight result has no ex_post figures")
        if not pending and not has_post:
            raise ValueError("a verdict other than pending_hindsight needs both ex_post figures")
        tv = self.threshold_verdicts or {}
        if pending != all(v == "pending_hindsight" for v in tv.values()) or (pending and not tv):
            raise ValueError("threshold_verdicts are pending_hindsight exactly when the verdict is")
        return self


class WhatIfResult(_Frozen):
    """One what-if: the baseline continuation against the alternative, from the cut to the flag.

    `baseline_action` and `alt_action` are the further stops simulated in each scenario (the
    alternative's laps are the backend's pick when `alt_pit_lap` was None). `delta_pts` is alt
    minus baseline expected points; `ci_90` is the 90% confidence interval of that mean,
    `delta_pts` +/- z * `mc_se`; `mc_se` is SD(P_alt - P_base) /
    sqrt(N), `param_se` the part from parameter uncertainty. `distinguishable` is False when the
    interval straddles 0 or lies inside the indistinguishable band of `config/strategy.yaml`.
    `position_dist_*` maps a finishing position to its probability.
    """

    baseline_action: Action | None
    alt_action: Action | None
    baseline_exp_pts: Figure | None
    alt_exp_pts: Figure | None
    delta_pts: Figure | None
    ci_90: tuple[Figure, Figure] | None
    p_alt_better: Figure | None
    distinguishable: bool | None
    position_dist_baseline: dict[int, Figure] | None
    position_dist_alt: dict[int, Figure] | None
    projected_lap_trace: list[TracePoint] | None
    mc_se: Figure | None
    param_se: Figure | None
    priors_dominant: list[str]
    prior_sources: dict[str, str]
    inventory_unverified: bool
    backend_name: str
    status: Status
    refusal: RefusalCode | None = None
    reason: str | None = None
    caveats: list[str]

    @model_validator(mode="after")
    def _consistent(self) -> WhatIfResult:
        _require_modes(self)
        _require_modelled(self, self.backend_name)
        _check_status(
            self.status,
            self.refusal,
            self.reason,
            {
                "baseline_action": self.baseline_action,
                "alt_action": self.alt_action,
                "baseline_exp_pts": self.baseline_exp_pts,
                "alt_exp_pts": self.alt_exp_pts,
                "delta_pts": self.delta_pts,
                "ci_90": self.ci_90,
                "p_alt_better": self.p_alt_better,
                "distinguishable": self.distinguishable,
                "position_dist_baseline": self.position_dist_baseline,
                "position_dist_alt": self.position_dist_alt,
                "projected_lap_trace": self.projected_lap_trace,
                "mc_se": self.mc_se,
                "param_se": self.param_se,
            },
        )
        return self


@runtime_checkable
class StrategyBackend(Protocol):
    """A strategy backend. `name` is `baseline_v1` (Track A) or `advanced_ecm_v1` (Track B).

    The weekend prior (A2b) is a backend setting, not an argument, so this protocol does not
    change when it lands.
    """

    name: str

    def fit_at_cut(self, race_id: str, cut_lap: int) -> RaceModelState:
        """Fit at `cut_lap`. Raises `parc.data.models.RaceNotEligible` for an ineligible race."""
        ...

    def evaluate_decision(
        self, race_id: str, driver: str, decision_lap: int, view_lap: int | None = None
    ) -> DecisionAuditResult:
        """Review the stop decision at `decision_lap` (cut `decision_lap - 1`). Raises
        `FutureOrPastLap` when `decision_lap > view_lap`."""
        ...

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
        """Simulate from `cut_lap` to the flag, baseline against the alternative, with common
        random numbers. Raises `FutureOrPastLap` when `alt_pit_lap <= cut_lap`."""
        ...
