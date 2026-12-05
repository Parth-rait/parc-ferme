"""The baseline strategy backend, `baseline_v1` (PLAN_TRACK_A.md Task A2; D01 to D07, D49, D52).

`BaselineBackend` implements `parc.strategy.protocol.StrategyBackend` over the clean tables of one
data folder: the primary race is `store`, and any other race is read as `store.root.parent /
race_id`. It owns the enumeration, the scoring on common random numbers and the verdict; the fit
and the simulator input are `parc.strategy.fitting`, the physics is `parc.strategy.sim`, the legal
alternatives are `parc.strategy.alternatives`, the points table is `parc.strategy.points`, and the
real race after the cut is read only through `parc.strategy.expost`.

**Knowledge.** Every `ex_ante` number at a cut is a function of the rows visible at that cut
(`RaceStore.table(..., Cut(race_id, cut))`), so it is identical whatever happens after it
(invariant 3). An audit before the flag also reads `expost.actual_action_at` at the view cut, and
nothing else of hindsight; at the flag it reads the real race through `expost.ex_post_inputs`, its
single hindsight entry point (invariant 4).

**What-if.** From the cut to the flag, N runs on one `sim.draw_common(seed, N, spec)`:

- rivals on their best isolated strategy at the cut (`fitting.isolated_best_strategy`, `ex_ante`);
- every legal alternative of the target is scored (the target is never shortlisted);
- the *alternative* is the stop given (`alt_pit_lap` / `alt_compound`; one further stop when
  `alt_stops` is None), or, with both None, the best legal alternative with exactly `alt_stops`
  further stops. With all three None it is the best legal alternative of any stop count;
- the *baseline* is the model's best legal plan whose number of further stops differs from the
  alternative's (the driver's real plan after the cut is not knowable ex ante); if no legal plan
  has a different count, the best legal plan other than the alternative; if the alternative is
  the only legal plan, the alternative itself (delta 0, not distinguishable, with a caveat). It is
  not the driver's actual plan, and the caveats of `baseline_exp_pts` and `delta_pts` say so;
- `delta` per run is points(alt) - points(baseline); `mc_se` = sd(delta) / sqrt(N); `ci_90` is the
  90% confidence interval of the *mean* delta, `delta +/- z * mc_se` with z the normal quantile of
  `cfg.what_if.ci_level` (1.6449 at 0.9; D62), as the plan's SE-based interval says. It is not a
  spread of per-run deltas: `p_alt_better` and `p_poor_*` are the per-run fractions. `param_se` is
  sd / sqrt(N) of the delta replayed on each run's own parameter and pit-loss draw with no lap
  noise and a green race (the part of the spread the parameters explain). `distinguishable` is
  False when the interval straddles 0 or lies within +/- `indistinguishable_band_pts`.

**Audit.** At the cut `decision_lap - 1` every legal alternative (`enumerate_alternatives`: stop
laps from `decision_lap`, zero to `max_further_stops` stops, every dry compound) is scored on the
same draws, with `cfg.what_if.n_runs` runs and `cfg.what_if.seed`. The recommended action is the
best (D52, below). The actual decision (the stop made at `decision_lap`, or none) is scored as its
best legal continuation: the best alternative whose first stop is that stop, or, for a driver who
stayed out, the best alternative with no stop at `decision_lap`. Regret per run is points(best) -
points(actual); a mode is poor when P(regret >= threshold) >= 0.8 and sound when <= 0.2
(`classify_verdict`); the audit's `ci_90` is the 90% confidence interval of the mean ex_ante
regret (D62). At the flag the hindsight half refits at the last lap, puts rivals on their
real stops after the cut (an unseen compound becomes the reference compound, `ASSUMED`) and
imposes the realised safety-car and VSC laps, then scores the same alternatives on the same seed.

**Tie-break (D52, as clarified in D61).** Highest expected points; alternatives within
`TIE_EPSILON_PTS` of the best are tied and the first in the enumeration order wins: fewest further
stops, then stop laps lexicographically (earliest first), then compound names.

**Failures.** An ineligible race is `unavailable` with its refusal; an unknown race is
`OUT_OF_SCOPE_V1`; any other exception, a hidden tyre at the cut, a driver not running, no legal
alternative or a run over `cfg.enumeration.budget_s` is `unavailable` with the reason and no
figure. A failed model never returns the option that happened to rank first.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from parc.core import Cut, Figure, RefusalCode
from parc.data.models import RaceNotEligible
from parc.data.store import RaceStore
from parc.strategy import expost, fitting, points, sim
from parc.strategy.alternatives import Alternatives, DriverState, enumerate_alternatives
from parc.strategy.config import RuleConfig, StrategyConfig, default_rule_config
from parc.strategy.protocol import (
    Action,
    DecisionAuditResult,
    FutureOrPastLap,
    RaceModelState,
    TracePoint,
    Verdict,
    WhatIfResult,
    classify_verdict,
)

NAME = "baseline_v1"
TIE_EPSILON_PTS = 1e-9
"""Expected points within this of the best are a tie: identical samples agree to about 1e-13,
and one run changing by one point moves a mean by 1 / n_runs."""
SCORE_BLOCK = 256
"""Alternatives sent to the kernel per call; the budget is checked between blocks. The kernel's
rows do not depend on the block."""

_STATE = {"SC": 2, "VSC": 1}  # sim.py's neutralisation states for expost's window kinds


class NoMatchingAlternative(ValueError):
    """No legal plan matches a what-if's request (stop lap, compound, further stops). The message
    is plain words for the user; its only laps are the request's and bounds from the race length
    and the rule config, never a lap after the cut."""


def _last_visible_row(store: RaceStore, driver: str, cut_lap: int) -> tuple[int, bool] | None:
    """The last lap of `driver` visible at the cut (`store.table("laps", Cut(race, cut_lap))`)
    and whether it is an in-lap, or None with none visible."""
    laps = store.table("laps", Cut(race_id=store.race_id, lap=cut_lap))
    mine = laps[laps["driver"] == driver]
    if not len(mine):
        return None
    last = mine.loc[mine["lap"].astype(int).idxmax()]
    pit_in = last.get("pit_in")
    return int(last["lap"]), bool(not pd.isna(pit_in) and pit_in)


def _last_visible_lap(store: RaceStore, driver: str, cut_lap: int) -> int | None:
    row = _last_visible_row(store, driver, cut_lap)
    return None if row is None else row[0]


def _last_stop_lap(total_laps: int, rules: RuleConfig) -> int:
    """The last lap a stop may be made on: before the last lap, and leaving the rule file's
    shortest final stint (as `enumerate_alternatives` bounds it). From the race length and the
    rule config only, both known before the race."""
    cap = total_laps - 1
    if rules.min_stint_laps is not None:
        cap = min(cap, total_laps - rules.min_stint_laps)
    return cap


def _no_match_reason(
    total_laps: int,
    rules: RuleConfig,
    cut_lap: int,
    alt_pit_lap: int | None,
    alt_compound: str | None,
    stops: int | None,
) -> str:
    """Why no legal plan matches a what-if's request, in plain words."""
    last = _last_stop_lap(total_laps, rules)
    if alt_pit_lap is not None and alt_pit_lap > last:
        if last <= cut_lap:
            return f"A stop on lap {alt_pit_lap} is not a legal plan from here: no stop is left"
        return (
            f"A stop on lap {alt_pit_lap} is not a legal plan from here: the last lap you can "
            f"stop on is lap {last}"
        )
    parts = []
    if alt_pit_lap is not None:
        parts.append(f"a stop on lap {alt_pit_lap}")
    if alt_compound is not None:
        parts.append(f"a change to {alt_compound.lower()}s")
    if stops is not None:
        parts.append(f"{stops} further stop{'' if stops == 1 else 's'}")
    asked = " with ".join(parts) if parts else "this plan"
    return f"No legal plan from here has {asked} under the race's rules"


def _in_pits(store: RaceStore, driver: str, cut_lap: int) -> int | None:
    """The in-lap of a car whose last lap visible at the cut is an in-lap two or more laps before
    it, with no out-lap visible (so it is not running: typically retired in the pits), else None.
    Reads only the laps visible at the cut."""
    if cut_lap < 1:
        return None
    row = _last_visible_row(store, driver, cut_lap)
    if row is None or not row[1] or cut_lap - row[0] < 2:
        return None
    return row[0]


NOT_VISIBLE_YET = (
    "the actual action is not visible yet at this view; scrub to at least decision lap + 2"
)

ACTUAL_SCORING_CAVEAT = (
    "the driver's later stops are not known at the cut, so the actual decision is scored with its "
    "best legal continuation"
)

KERNEL_CAVEAT = (
    "Simulator simplifications: rivals keep fixed strategies and do not react; every car runs the "
    "same number of laps from the cut (no lapped cars); a safety car or VSC already running at the "
    "cut is not carried on; the time over the bypassed stretch (t_seg) is 0, so a stop under a "
    "neutralisation gets no discount."
)
FIT_CAVEAT = (
    "The lap-time fit is a ridge regression with iid Gaussian residuals, not the AR(1) "
    "Student-t expectation-maximisation fit of the full design, in version one."
)


class _OverBudget(RuntimeError):
    pass


class _UnknownRace(LookupError):
    pass


@dataclass(frozen=True)
class LegalAlternative:
    """One legal alternative from `legal_alternatives`: its further stops, their number and the
    longest stint from the cut on under it (completed earlier stints excluded)."""

    action: Action
    stops: int
    max_stint_laps: int


@dataclass(frozen=True, eq=False)
class _Context:
    """Everything ex_ante at one cut for one target."""

    store: RaceStore
    season: int
    cut_lap: int
    rules: RuleConfig
    fit: fitting.FitResult
    state: DriverState
    rivals: tuple[str, ...]
    assumed_tyre: tuple[str, ...]
    spec: sim.SimSpec
    alts: Alternatives


def _mean_interval(mean: float, se: float, level: float) -> tuple[float, float]:
    """The `level` confidence interval of a mean: mean +/- z * se, z the standard normal quantile
    (1.6449 at 0.9). Standard library only."""
    z = NormalDist().inv_cdf(0.5 + level / 2.0)
    return mean - z * se, mean + z * se


def _season(race_id: str) -> int:
    return int(race_id.split("_", 1)[0])


def _rows(actions: list[Action], names: tuple[str, ...]) -> tuple[np.ndarray, np.ndarray]:
    """Padded (pit laps, compound indices) arrays of actions, as the kernel takes them."""
    width = max([len(a.pit_laps) for a in actions] + [1])
    laps = np.full((len(actions), width), sim.NO_STOP, dtype=np.int64)
    comps = np.zeros((len(actions), width), dtype=np.int64)
    for i, a in enumerate(actions):
        laps[i, : len(a.pit_laps)] = a.pit_laps
        comps[i, : len(a.compounds)] = [names.index(c) for c in a.compounds]
    return laps, comps


def _best(expected: np.ndarray, candidates: np.ndarray) -> int:
    """The D52 pick among `candidates` (indices in enumeration order): the first one within
    `TIE_EPSILON_PTS` of the highest expected points."""
    ep = expected[candidates]
    return int(candidates[int(np.flatnonzero(ep >= ep.max() - TIE_EPSILON_PTS)[0])])


def _forced_states(windows: list[tuple[int, int, str]], cut_lap: int, total: int) -> np.ndarray:
    """Per simulated lap (cut + 1 .. total) the realised neutralisation state; an SC wins a lap
    shared with a VSC."""
    state = np.zeros(total - cut_lap, dtype=np.int64)
    for first, last, kind in windows:
        for lap in range(max(first, cut_lap + 1), min(last, total) + 1):
            state[lap - cut_lap - 1] = max(state[lap - cut_lap - 1], _STATE[kind])
    return state


class BaselineBackend:
    """Track A's self-contained backend (see the module docstring)."""

    name = NAME

    def __init__(
        self, store: RaceStore, cfg: StrategyConfig, rule_config: RuleConfig | None = None
    ) -> None:
        self.store = store
        self.cfg = cfg
        self.rule_config = rule_config
        self._stores: dict[str, RaceStore] = {store.race_id: store}
        self._fits: dict[tuple[str, int], fitting.FitResult] = {}

    # ---- plumbing ------------------------------------------------------------------------------

    def _store_for(self, race_id: str) -> RaceStore:
        if race_id not in self._stores:
            root = Path(self.store.root).parent / race_id
            if not (root / "manifest.json").is_file() or not (root / "eligibility.json").is_file():
                raise _UnknownRace(f"race {race_id!r} is not in the data folder {root.parent}")
            self._stores[race_id] = RaceStore(root)
        return self._stores[race_id]

    def _rules(self, season: int) -> RuleConfig:
        return (
            self.rule_config
            if self.rule_config is not None
            else default_rule_config(season, self.cfg)
        )

    def _fit(self, store: RaceStore, cut_lap: int) -> fitting.FitResult:
        key = (store.race_id, cut_lap)
        if key not in self._fits:
            self._fits[key] = fitting.fit_at_cut(
                store, self.cfg, cut_lap, history_root=Path(store.root).parent
            )
        return self._fits[key]

    def _context(self, store: RaceStore, driver: str, cut_lap: int) -> _Context:
        cfg = self.cfg
        season = _season(store.race_id)
        rules = self._rules(season)
        fit = self._fit(store, cut_lap)
        state = fitting.driver_state(store, cfg, driver, cut_lap)
        rivals = fitting.rival_drivers(store, cfg, fit, driver, cut_lap)
        assumed = fitting.rivals_with_assumed_tyre(store, cfg, fit, driver, cut_lap)
        strategies = {
            r: fitting.isolated_best_strategy(store, cfg, fit, r, cut_lap, rules) for r in rivals
        }
        spec = fitting.build_sim_spec(store, cfg, fit, driver, cut_lap, strategies)
        alts = enumerate_alternatives(
            state,
            cut_lap,
            store.total_laps,
            fit.compounds,
            rules,
            cfg.enumeration.max_further_stops,
        )
        return _Context(store, season, cut_lap, rules, fit, state, rivals, assumed, spec, alts)

    @staticmethod
    def _positions(
        common: sim.CommonDraws,
        spec: sim.SimSpec,
        pit_laps: np.ndarray,
        compounds: np.ndarray,
        deadline: float,
    ) -> np.ndarray:
        """Finishing positions (A, runs), scored in blocks, checking the budget between them."""
        out = np.empty((pit_laps.shape[0], common.n_runs), dtype=np.int64)
        prepared = sim.prepare_rivals(common, spec) if pit_laps.shape[0] else None
        for s in range(0, pit_laps.shape[0], SCORE_BLOCK):
            if time.perf_counter() > deadline:
                raise _OverBudget("the run went over its time budget")
            e = s + SCORE_BLOCK
            out[s:e] = sim.simulate_alternatives(
                common, spec, pit_laps[s:e], compounds[s:e], prepared=prepared
            )[1]
        if time.perf_counter() > deadline:
            raise _OverBudget("the run went over its time budget")
        return out

    def _fig(self, value: float, unit: str, what: str, mode: str, caveat: str) -> Figure:
        return Figure(
            value=value,
            unit=unit,
            evidence="MODELLED",
            source=f"{NAME}:{what}",
            caveat=f"{caveat} {self.cfg.caveats.simulator}",
            mode=mode,  # type: ignore[arg-type]
        )

    def _base_caveats(self, fit: fitting.FitResult | None) -> list[str]:
        c = self.cfg.caveats
        out = [c.simulator, c.sc_per_lap, c.inventory, KERNEL_CAVEAT, FIT_CAVEAT]
        weekend = sorted(
            n for n, src in (fit.prior_sources if fit else {}).items() if src.startswith("weekend")
        )
        if fit is not None and fit.priors_dominant:
            what = (
                "ASSUMED defaults, or the weekend prior where one is used"
                if weekend
                else "ASSUMED defaults"
            )
            out.append(
                f"Mostly set by their priors ({what}), not by this race's laps: "
                + ", ".join(fit.priors_dominant)
                + "."
            )
        if weekend:
            out.append(
                "Weekend prior on (INFERRED from this weekend's practice and sprint long runs; "
                "the practice fuel load and engine mode are unknown): " + ", ".join(weekend) + "."
            )
        return out

    @staticmethod
    def _assumed_tyre_note(ctx: _Context) -> list[str]:
        """The ex_ante counterpart of the hindsight note: rivals whose tyre is hidden at the cut
        are given the reference compound, ASSUMED (empty when none is)."""
        if not ctx.assumed_tyre:
            return []
        return [
            "Rivals whose fitted tyre is hidden at the cut (their last visible lap is an in-lap) "
            f"are given the reference compound {ctx.fit.reference}, ASSUMED: "
            + ", ".join(ctx.assumed_tyre)
            + "."
        ]

    @staticmethod
    def _inventory_unverified(action: Action) -> bool:
        """D06, owner ruling in D63: the version-one baseline never checks the tyre-set inventory
        (it is not public), so every plan with at least one further stop is unverified and a plan
        with no further stop is not."""
        return len(action.pit_laps) >= 1

    @staticmethod
    def _what_if_unavailable(
        refusal: RefusalCode | None, reason: str, caveats: list[str]
    ) -> WhatIfResult:
        none = dict.fromkeys(
            (
                "baseline_action alt_action baseline_exp_pts alt_exp_pts delta_pts ci_90 "
                "p_alt_better distinguishable position_dist_baseline position_dist_alt "
                "projected_lap_trace mc_se param_se"
            ).split()
        )
        return WhatIfResult(
            **none,
            priors_dominant=[],
            prior_sources={},
            inventory_unverified=False,
            backend_name=NAME,
            status="unavailable",
            refusal=refusal,
            reason=reason,
            caveats=caveats,
        )

    @staticmethod
    def _audit_unavailable(
        race_id: str,
        driver: str,
        decision_lap: int,
        refusal: RefusalCode | None,
        reason: str,
        caveats: list[str],
    ) -> DecisionAuditResult:
        return DecisionAuditResult(
            race_id=race_id,
            driver=driver,
            decision_lap=max(decision_lap, 1),
            verdict=None,
            threshold_verdicts=None,
            ex_ante_regret_pts=None,
            ex_post_regret_pts=None,
            p_poor_ex_ante=None,
            p_poor_ex_post=None,
            ci_90=None,
            recommended_action=None,
            actual_action=None,
            priors_dominant=[],
            prior_sources={},
            inventory_unverified=False,
            backend_name=NAME,
            status="unavailable",
            refusal=refusal,
            reason=reason,
            caveats=caveats,
        )

    def _refusal_of(self, race_id: str) -> tuple[RaceStore | None, RefusalCode | None, str]:
        """The store, or the refusal code and reason when the race is unknown or not eligible."""
        try:
            store = self._store_for(race_id)
        except _UnknownRace as e:
            return None, RefusalCode.OUT_OF_SCOPE_V1, str(e)
        if store.eligibility != "ok":
            code = RefusalCode(store.eligibility)
            return None, code, f"the race {race_id} is refused ({code}); no part of it is answered"
        return store, None, ""

    # ---- the protocol --------------------------------------------------------------------------

    def fit_at_cut(self, race_id: str, cut_lap: int) -> RaceModelState:
        """The fit at `cut_lap` as a RaceModelState. Raises RaceNotEligible for an ineligible
        race and LookupError for a race not in the data folder."""
        store = self._store_for(race_id)
        return fitting.to_state(self._fit(store, cut_lap), self.cfg, NAME)

    def legal_alternatives(self, race_id: str, driver: str, cut_lap: int) -> list[LegalAlternative]:
        """Every legal alternative for `driver` at `cut_lap` under the backend's rule config (or
        the season default), in enumeration order."""
        store = self._store_for(race_id)
        rules = self._rules(_season(race_id))
        state = fitting.driver_state(store, self.cfg, driver, cut_lap)
        alts = enumerate_alternatives(
            state,
            cut_lap,
            store.total_laps,
            tuple(self.cfg.compounds.dry),
            rules,
            self.cfg.enumeration.max_further_stops,
        )
        return [
            LegalAlternative(alts.action(i), int(alts.stops[i]), int(alts.max_stint_laps[i]))
            for i in range(len(alts))
        ]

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
        caveats = self._base_caveats(None)
        store, refusal, why = self._refusal_of(race_id)
        if store is None:
            return self._what_if_unavailable(refusal, why, caveats)
        deadline = time.perf_counter() + self.cfg.enumeration.budget_s
        try:
            return self._what_if(
                store,
                driver,
                cut_lap,
                alt_pit_lap,
                alt_compound,
                alt_stops,
                n_runs,
                seed,
                deadline,
            )
        except RaceNotEligible as e:
            code = RefusalCode(e.code)
            return self._what_if_unavailable(code, f"the race is refused ({code})", caveats)
        except fitting.TyreUnknownAtCut:
            if _in_pits(store, driver, cut_lap) is not None:
                reason = (
                    f"{driver} went into the pits and has not come back out by lap {cut_lap}, "
                    "so there is nothing to decide"
                )
                return self._what_if_unavailable(RefusalCode.INSUFFICIENT_DATA, reason, caveats)
            reason = (
                f"{driver} has just pitted: the tyre fitted shows on the out-lap, which ends after "
                f"the cut at lap {cut_lap}; it can be known at lap {cut_lap + 1} or later"
            )
            return self._what_if_unavailable(RefusalCode.FUTURE_LAP_BLOCKED, reason, caveats)
        except fitting.DriverNotRunning:
            reason = f"{driver} is not running at lap {cut_lap}, so there is nothing to decide"
            return self._what_if_unavailable(RefusalCode.INSUFFICIENT_DATA, reason, caveats)
        except NoMatchingAlternative as e:
            # no refusal code says "not a legal plan"; OUT_OF_SCOPE_V1 is the one the ask layer
            # words with the backend's own reason for a what-if
            return self._what_if_unavailable(RefusalCode.OUT_OF_SCOPE_V1, str(e), caveats)
        except Exception as e:  # noqa: BLE001 - any failure is unavailable, never a pick
            return self._what_if_unavailable(None, f"{type(e).__name__}: {e}", caveats)

    def evaluate_decision(
        self, race_id: str, driver: str, decision_lap: int, view_lap: int | None = None
    ) -> DecisionAuditResult:
        view = decision_lap if view_lap is None else view_lap
        caveats = self._base_caveats(None)
        store, refusal, why = self._refusal_of(race_id)
        if store is None:
            return self._audit_unavailable(race_id, driver, decision_lap, refusal, why, caveats)
        if decision_lap < 1 or decision_lap > view or view > store.total_laps:
            raise FutureOrPastLap(
                f"decision lap {decision_lap} must be at least 1 and at most the view lap {view}, "
                f"and the view lap at most the race's {store.total_laps} laps"
            )
        deadline = time.perf_counter() + self.cfg.enumeration.budget_s
        try:
            return self._audit(store, driver, decision_lap, view, deadline)
        except RaceNotEligible as e:
            code = RefusalCode(e.code)
            reason = f"the race is refused ({code})"
            return self._audit_unavailable(race_id, driver, decision_lap, code, reason, caveats)
        except fitting.TyreUnknownAtCut:
            cut = decision_lap - 1
            if _in_pits(store, driver, cut) is not None:
                code = RefusalCode.INSUFFICIENT_DATA
                reason = (
                    f"{driver} went into the pits and has not come back out by lap {cut}, so "
                    f"the decision at lap {decision_lap} cannot be judged"
                )
                return self._audit_unavailable(race_id, driver, decision_lap, code, reason, caveats)
            code = RefusalCode.FUTURE_LAP_BLOCKED
            in_lap = _last_visible_lap(store, driver, cut)  # the in-lap, visible at the cut
            if in_lap is not None and 1 < in_lap < decision_lap:
                reason = f"{driver}'s stop was on lap {in_lap} (its in-lap): ask about lap {in_lap}"
            else:
                reason = (
                    f"{driver} had just pitted at the cut after lap {cut}: the tyre fitted shows "
                    "on the out-lap, after that cut, so the decision at lap "
                    f"{decision_lap} cannot be judged from what was known then"
                )
            return self._audit_unavailable(race_id, driver, decision_lap, code, reason, caveats)
        except fitting.DriverNotRunning:
            code = RefusalCode.INSUFFICIENT_DATA
            reason = (
                f"{driver} is not running at the cut after lap {decision_lap - 1}, so the "
                f"decision at lap {decision_lap} cannot be judged"
            )
            return self._audit_unavailable(race_id, driver, decision_lap, code, reason, caveats)
        except Exception as e:  # noqa: BLE001 - any failure is unavailable, never a pick
            reason = f"{type(e).__name__}: {e}"
            return self._audit_unavailable(race_id, driver, decision_lap, None, reason, caveats)

    # ---- what-if -------------------------------------------------------------------------------

    def _what_if(
        self,
        store: RaceStore,
        driver: str,
        cut_lap: int,
        alt_pit_lap: int | None,
        alt_compound: str | None,
        alt_stops: int | None,
        n_runs: int,
        seed: int,
        deadline: float,
    ) -> WhatIfResult:
        cfg = self.cfg
        ctx = self._context(store, driver, cut_lap)
        spec, alts, names = ctx.spec, ctx.alts, ctx.fit.compounds

        # the alternative: every legal plan that matches the request is scored, none shortlisted
        k = alt_stops
        if k is None and (alt_pit_lap is not None or alt_compound is not None):
            k = 1
        mask = np.ones(len(alts), dtype=bool)
        if k is not None:
            mask &= alts.stops == k
        if alt_pit_lap is not None or alt_compound is not None:
            mask &= alts.stops >= 1
        has_stop = alts.pit_laps.shape[1] > 0
        if alt_pit_lap is not None:
            mask &= (alts.pit_laps[:, 0] == alt_pit_lap) if has_stop else False
        if alt_compound is not None:
            if has_stop and alt_compound in names:
                mask &= alts.compounds[:, 0] == names.index(alt_compound)
            else:
                mask &= False
        candidates = np.flatnonzero(mask)
        if candidates.size == 0:
            raise NoMatchingAlternative(
                _no_match_reason(store.total_laps, ctx.rules, cut_lap, alt_pit_lap, alt_compound, k)
            )

        # every legal alternative is scored once on the same draws: the alternative is the best
        # of the matching ones, the baseline the best with a different number of further stops
        common = sim.draw_common(seed, n_runs, spec)
        pos_all = self._positions(common, spec, alts.pit_laps, alts.compounds, deadline)
        pts_all = points.points_of(pos_all, ctx.season, cfg)
        expected = pts_all.mean(axis=1)
        pick = _best(expected, candidates)
        alt_action = alts.action(pick)
        other_count = np.flatnonzero(alts.stops != alts.stops[pick])
        other_plan = np.flatnonzero(np.arange(len(alts)) != pick)
        if other_count.size:
            base = _best(expected, other_count)
            base_note = (
                "The baseline is the model's best plan with a different number of further stops "
                f"(here {int(alts.stops[base])}, against {int(alts.stops[pick])}), not the "
                "driver's actual plan, which is not known at the cut."
            )
        elif other_plan.size:
            base = _best(expected, other_plan)
            base_note = (
                "The baseline is the model's best plan other than the alternative (no legal plan "
                "has a different number of further stops), not the driver's actual plan, which "
                "is not known at the cut."
            )
        else:
            base = pick
            base_note = (
                "The alternative is the only legal plan, so the baseline is the alternative "
                "itself and the difference is zero by construction; not the driver's actual plan."
            )
        baseline_action = alts.action(base)
        pos_alt, pos_base = pos_all[pick], pos_all[base]
        pts_alt, pts_base = pts_all[pick], pts_all[base]
        delta = pts_alt - pts_base
        n = delta.size

        mean = float(delta.mean())
        sd = float(delta.std(ddof=1)) if n > 1 else 0.0
        mc_se = sd / np.sqrt(n)
        lo, hi = _mean_interval(mean, float(mc_se), cfg.what_if.ci_level)
        band = cfg.what_if.indistinguishable_band_pts
        distinguishable = (
            base != pick and not (lo <= 0.0 <= hi) and not (lo >= -band and hi <= band)
        )

        # the part of the spread the parameter (and pit-loss) draws explain: the same draws with
        # no lap noise and a green race
        quiet = sim.CommonDraws(
            seed=common.seed,
            n_runs=common.n_runs,
            theta=common.theta,
            pit_loss_s=common.pit_loss_s,
            neutral_state=np.zeros_like(common.neutral_state),
            noise_s=np.zeros_like(common.noise_s),
        )
        ql, qc = _rows([alt_action, baseline_action], names)
        qpos = self._positions(quiet, spec, ql, qc, deadline)
        qpts = points.points_of(qpos, ctx.season, cfg)
        qdelta = qpts[0] - qpts[1]
        param_se = (float(qdelta.std(ddof=1)) if n > 1 else 0.0) / np.sqrt(n)

        cut_note = f"From the cut after lap {cut_lap} to the flag, {n} runs, seed {seed}."
        what_if_mode = "ex_ante"

        def fig(value: float, unit: str, what: str, caveat: str) -> Figure:
            return self._fig(value, unit, what, what_if_mode, f"{caveat} {cut_note}")

        def dist(pos: np.ndarray, which: str) -> dict[int, Figure]:
            values, counts = np.unique(pos, return_counts=True)
            return {
                int(v): fig(
                    float(c) / n,
                    "probability",
                    f"position_dist_{which}",
                    f"Share of runs in which the {which} scenario finishes in this position.",
                )
                for v, c in zip(values, counts, strict=True)
            }

        trace: list[TracePoint] = []
        for scenario, action in (("baseline", baseline_action), ("alt", alt_action)):
            tl, tc = _rows([action], names)
            lt = sim.lap_trace(spec, tl[0], tc[0])
            note = (
                f"Projected {scenario} trace at the mean parameters, the mean pit loss, a green "
                "race and no lap noise."
            )
            for lap, gap, p in zip(lt.laps, lt.gap_to_leader_s, lt.position, strict=True):
                trace.append(
                    TracePoint(
                        lap=int(lap),
                        scenario=scenario,  # type: ignore[arg-type]
                        gap_to_leader_s=fig(float(gap), "s", "projected_lap_trace", note),
                        position=fig(int(p), "position", "projected_lap_trace", note),
                    )
                )

        caveats = self._base_caveats(ctx.fit) + [
            base_note,
            "Rivals run on their best isolated plans at the cut (their least nominal remaining "
            "time ignoring other cars, ex_ante).",
            f"The {cfg.what_if.ci_level:.0%} interval is the confidence interval of the mean "
            "difference (mean +/- z * mc_se), not the spread of per-run differences; "
            "p_alt_better is the per-run share. param_se replays each run's parameter and "
            "pit-loss draw with no lap noise and a green race.",
            cfg.caveats.inventory_assumed,
            *self._assumed_tyre_note(ctx),
        ]
        return WhatIfResult(
            baseline_action=baseline_action,
            alt_action=alt_action,
            baseline_exp_pts=fig(
                float(pts_base.mean()),
                "points",
                "baseline_exp_pts",
                f"Expected points of the baseline scenario. {base_note}",
            ),
            alt_exp_pts=fig(
                float(pts_alt.mean()),
                "points",
                "alt_exp_pts",
                "Expected points of the alternative.",
            ),
            delta_pts=fig(
                mean, "points", "delta_pts", f"Alternative minus baseline, mean. {base_note}"
            ),
            ci_90=(
                fig(
                    lo,
                    "points",
                    "ci_90",
                    "Lower end of the 90% confidence interval of the mean difference.",
                ),
                fig(
                    hi,
                    "points",
                    "ci_90",
                    "Upper end of the 90% confidence interval of the mean difference.",
                ),
            ),
            p_alt_better=fig(
                float((delta > 0).mean()),
                "probability",
                "p_alt_better",
                "Share of runs in which the alternative scores more points.",
            ),
            distinguishable=bool(distinguishable),
            position_dist_baseline=dist(pos_base, "baseline"),
            position_dist_alt=dist(pos_alt, "alt"),
            projected_lap_trace=trace,
            mc_se=fig(float(mc_se), "points", "mc_se", "Monte Carlo standard error of the mean."),
            param_se=fig(
                float(param_se),
                "points",
                "param_se",
                "Standard error from the parameter and pit-loss draws alone.",
            ),
            priors_dominant=list(ctx.fit.priors_dominant),
            prior_sources=dict(ctx.fit.prior_sources),
            inventory_unverified=self._inventory_unverified(alt_action)
            or self._inventory_unverified(baseline_action),
            backend_name=NAME,
            status="ok",
            caveats=caveats,
        )

    # ---- audit ---------------------------------------------------------------------------------

    @staticmethod
    def _consistent(alts: Alternatives, actual: Action, decision_lap: int) -> np.ndarray:
        """Indices of the alternatives that make the actual decision at `decision_lap`: first stop
        there on the compound fitted, or (stayed out) no stop there."""
        first_lap = alts.pit_laps[:, 0] if alts.pit_laps.shape[1] else np.zeros(len(alts))
        if not actual.pit_laps:
            return np.flatnonzero((alts.stops == 0) | (first_lap > decision_lap))
        names = alts.compounds_names
        if actual.compounds[0] not in names:
            return np.zeros(0, dtype=np.int64)
        c = names.index(actual.compounds[0])
        return np.flatnonzero(
            (alts.stops >= 1) & (first_lap == decision_lap) & (alts.compounds[:, 0] == c)
        )

    def _points(
        self, ctx: _Context, common: sim.CommonDraws, spec: sim.SimSpec, deadline: float
    ) -> np.ndarray:
        """Points (A, runs) of every legal alternative of `ctx` on `common`."""
        alts = ctx.alts
        pos = self._positions(common, spec, alts.pit_laps, alts.compounds, deadline)
        return points.points_of(pos, ctx.season, self.cfg)

    def audit_scores(
        self, race_id: str, driver: str, decision_lap: int
    ) -> tuple[list[Action], list[float]]:
        """Not part of the protocol: every legal alternative the audit of `decision_lap` scores
        (cut `decision_lap - 1`, `what_if.n_runs` runs, `what_if.seed`), in enumeration order,
        with its expected points. Exists so a test can compare the audit's enumeration and scores
        with the exhaustive reference."""
        store = self._store_for(race_id)
        ctx = self._context(store, driver, decision_lap - 1)
        common = sim.draw_common(self.cfg.what_if.seed, self.cfg.what_if.n_runs, ctx.spec)
        deadline = time.perf_counter() + self.cfg.enumeration.budget_s
        expected = self._points(ctx, common, ctx.spec, deadline).mean(axis=1)
        return [ctx.alts.action(i) for i in range(len(ctx.alts))], [float(e) for e in expected]

    def _regret(
        self,
        ctx: _Context,
        common: sim.CommonDraws,
        spec: sim.SimSpec,
        actual: Action,
        decision_lap: int,
        deadline: float,
    ) -> tuple[int, np.ndarray]:
        """(best alternative, per-run regret of the actual decision) over every legal
        alternative on `common`."""
        alts = ctx.alts
        pts = self._points(ctx, common, spec, deadline)
        expected = pts.mean(axis=1)
        best = _best(expected, np.arange(len(alts)))
        same = self._consistent(alts, actual, decision_lap)
        if same.size == 0:
            raise ValueError(
                f"the actual action at lap {decision_lap} ({actual.pit_laps}, {actual.compounds}) "
                "has no legal continuation among the alternatives"
            )
        mine = _best(expected, same)
        return best, pts[best] - pts[mine]

    def _expost_spec(
        self, ctx: _Context, driver: str, view: int
    ) -> tuple[sim.SimSpec, np.ndarray, list[str]]:
        """The hindsight spec: the flag fit's parameters, rivals' real stops after the cut and the
        realised neutralisations. Reads the real race only through `expost.ex_post_inputs`."""
        cfg, store, cut = self.cfg, ctx.store, ctx.cut_lap
        inputs = expost.ex_post_inputs(store, driver, ctx.rivals, view)
        post = self._fit(store, store.total_laps)
        names = ctx.fit.compounds
        notes: list[str] = []
        strategies: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] = {}
        for r in ctx.rivals:
            act = inputs.rival_actions[r]
            laps, comps = [], []
            for lap, comp in zip(act.pit_laps, act.compounds, strict=True):
                if not cut < lap < store.total_laps:
                    continue
                if comp not in names:
                    notes.append(
                        f"{r}'s compound after its stop on lap {lap} is not seen ({comp}); the "
                        f"reference compound {ctx.fit.reference} is ASSUMED."
                    )
                    comp = ctx.fit.reference
                laps.append(int(lap))
                comps.append(comp)
            strategies[r] = (tuple(laps), tuple(comps))
        spec = fitting.build_sim_spec(store, cfg, ctx.fit, driver, cut, strategies)
        lay = post.layout
        sel = [lay.b.start + post.drivers.index(d) for d in (driver, *ctx.rivals)]
        sel += list(range(lay.o.start, lay.o.stop)) + list(range(lay.k.start, lay.k.stop))
        sel += [lay.f]
        spec = replace(
            spec,
            theta_mean=post.theta_mean[sel].copy(),
            theta_chol=fitting.chol_psd(post.theta_cov[np.ix_(sel, sel)]),
            noise_sd_s=np.full(1 + len(ctx.rivals), post.noise_sd_s),
            pit_loss_range_s=post.pit_loss_range_s,
        )
        forced = _forced_states(inputs.sc_windows, cut, store.total_laps)
        return spec, forced, notes

    def _audit(
        self, store: RaceStore, driver: str, decision_lap: int, view: int, deadline: float
    ) -> DecisionAuditResult:
        cfg = self.cfg
        cut = decision_lap - 1
        if _in_pits(store, driver, cut) is not None:  # its next lap would never show: not running
            raise fitting.TyreUnknownAtCut(f"driver {driver!r} is in the pits at cut {cut}")
        try:
            actual = expost.actual_action_at(store, driver, decision_lap, view)
        except expost.ActionNotKnown:
            return self._audit_unavailable(
                store.race_id,
                driver,
                decision_lap,
                None,
                NOT_VISIBLE_YET,
                self._base_caveats(None),
            )
        ctx = self._context(store, driver, cut)
        n, seed = cfg.what_if.n_runs, cfg.what_if.seed
        common = sim.draw_common(seed, n, ctx.spec)
        best, regret = self._regret(ctx, common, ctx.spec, actual, decision_lap, deadline)
        recommended = ctx.alts.action(best)

        thresholds = cfg.verdict.regret_thresholds_pts
        key = {t: f"{t:g}" for t in thresholds}
        p_ante = {t: float((regret >= t).mean()) for t in thresholds}
        default = cfg.verdict.default_threshold_pts
        mean = float(regret.mean())
        sd = float(regret.std(ddof=1)) if regret.size > 1 else 0.0
        lo, hi = _mean_interval(mean, sd / float(np.sqrt(regret.size)), cfg.what_if.ci_level)

        ante_note = (
            f"ex_ante, at the cut after lap {cut}: the actual decision at lap {decision_lap}, "
            f"with its best legal continuation, against the best of {len(ctx.alts)} legal "
            f"alternatives; {n} runs, seed {seed}."
        )
        caveats = self._base_caveats(ctx.fit) + [
            "The actual decision is only the stop made at the decision lap (or none); later "
            "decisions are not judged here: " + ACTUAL_SCORING_CAVEAT + ".",
            cfg.caveats.inventory_assumed,
            "Rivals run on their best isolated plans at the cut (ex_ante).",
            *self._assumed_tyre_note(ctx),
        ]

        p_post: dict[float, float] | None = None
        post_regret: float | None = None
        if view == store.total_laps:
            spec_post, forced, notes = self._expost_spec(ctx, driver, view)
            common_post = sim.draw_common(seed, n, spec_post, forced_neutral=forced)
            _, regret_post = self._regret(
                ctx, common_post, spec_post, actual, decision_lap, deadline
            )
            p_post = {t: float((regret_post >= t).mean()) for t in thresholds}
            post_regret = float(regret_post.mean())
            caveats += [
                "ex_post (hindsight): the same alternatives on the same seed, with the model "
                "refitted on every lap of the race, rivals on their real stops after the cut and "
                "the realised safety cars and VSCs imposed; rivals' later positions are realised, "
                "not reacted to.",
                *notes,
            ]

        def verdict(t: float) -> Verdict:
            return classify_verdict(
                p_ante[t],
                None if p_post is None else p_post[t],
                cfg.verdict.poor_probability,
                cfg.verdict.sound_probability,
            )

        post_note = (
            "ex_post, hindsight at the flag: model refitted on the whole race, rivals' real "
            f"stops, realised neutralisations; {n} runs, seed {seed}."
        )
        return DecisionAuditResult(
            race_id=store.race_id,
            driver=driver,
            decision_lap=decision_lap,
            verdict=verdict(default),
            threshold_verdicts={key[t]: verdict(t) for t in thresholds},
            ex_ante_regret_pts=self._fig(
                mean,
                "points",
                "ex_ante_regret_pts",
                "ex_ante",
                f"Expected points lost against the best alternative; {ACTUAL_SCORING_CAVEAT}; {ante_note}",
            ),
            ex_post_regret_pts=None
            if post_regret is None
            else self._fig(
                post_regret,
                "points",
                "ex_post_regret_pts",
                "ex_post",
                f"Expected points lost against the best alternative in hindsight; {ACTUAL_SCORING_CAVEAT}; {post_note}",
            ),
            p_poor_ex_ante=self._fig(
                p_ante[default],
                "probability",
                "p_poor_ex_ante",
                "ex_ante",
                f"Share of runs with a regret of at least {default:g} points; {ante_note}",
            ),
            p_poor_ex_post=None
            if p_post is None
            else self._fig(
                p_post[default],
                "probability",
                "p_poor_ex_post",
                "ex_post",
                f"Share of runs with a regret of at least {default:g} points; {post_note}",
            ),
            ci_90=(
                self._fig(
                    lo,
                    "points",
                    "ci_90",
                    "ex_ante",
                    f"Lower end of the 90% confidence interval of the mean regret; {ante_note}",
                ),
                self._fig(
                    hi,
                    "points",
                    "ci_90",
                    "ex_ante",
                    f"Upper end of the 90% confidence interval of the mean regret; {ante_note}",
                ),
            ),
            recommended_action=recommended,
            actual_action=actual,
            priors_dominant=list(ctx.fit.priors_dominant),
            prior_sources=dict(ctx.fit.prior_sources),
            inventory_unverified=self._inventory_unverified(recommended),
            backend_name=NAME,
            status="ok",
            caveats=caveats,
        )
