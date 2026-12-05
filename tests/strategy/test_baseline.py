"""The baseline backend (PLAN_TRACK_A.md Task A2, its test block, and the Review Focus leak tests).

Data: the synthetic strategy races of tests/synth.py. The ids ("2024_monza") and driver codes
(PIA, LEC, NOR) are fixture names; the engine learns the circuit and layout from meta.json.

Assumptions the implementation follows (they are also in the A2 wave-1 report):
- `BaselineBackend(store, cfg, rule_config=None)`: `rule_config` is a RuleConfig applied to every
  race the backend reads; None means the season default (two distinct dry compounds, no other rule).
- `legal_alternatives(race_id, driver, cut_lap)` returns objects with `.stops` (further stops after
  the cut) and `.max_stint_laps` (the longest stint from the cut on).
- Before the flag the only `parc.strategy.expost` function the baseline calls is `actual_action_at`
  (the decision-lap action, at the view cut); at the flag it reads hindsight through the others.
- Only expost.py calls `actual_strategy` and `actual_sc_windows` (CLAUDE.md invariant 4).
- Parameter keys of RaceModelState: "b_<driver>", "o_<compound>", "k_<compound>" and "f".
- Every store read a backend call makes has a cut at or before the call's own knowledge lap.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
import yaml

import synth
from parc.core import Cut
from parc.data.models import RaceNotEligible
from parc.data.store import RaceStore
from parc.strategy.protocol import FutureOrPastLap, StrategyBackend

from .helpers import (
    PIA_TYRE_HIDDEN_CUT,
    PIA_VISIBLE_CUT,
    calls_outside,
    figures_in,
    importers_of,
    load_expectation,
    rules,
)

MONZA = "2024_monza"
ROOT = Path(__file__).resolve().parents[2]
STRATEGY_SRC = ROOT / "src" / "parc" / "strategy"


# ---- the plan's test block --------------------------------------------------------------------


def test_baseline_satisfies_the_protocol(baseline):
    assert isinstance(baseline, StrategyBackend) and baseline.name == "baseline_v1"


def test_what_if_is_deterministic_for_a_seed(baseline):
    a = baseline.run_what_if(
        MONZA, "PIA", 37, alt_pit_lap=None, alt_compound=None, alt_stops=1, seed=42
    )
    b = baseline.run_what_if(
        MONZA, "PIA", 37, alt_pit_lap=None, alt_compound=None, alt_stops=1, seed=42
    )
    assert a.status == "ok" and b.status == "ok"  # two unavailable results would match vacuously
    assert a.model_dump() == b.model_dump()


def test_what_if_ignores_laps_after_the_cut(baseline, scrambled_backend):  # scrambled after lap 38
    a = baseline.run_what_if(MONZA, "LEC", 38, 42, "HARD", seed=7)
    b = scrambled_backend.run_what_if(MONZA, "LEC", 38, 42, "HARD", seed=7)
    assert a.status == "ok" and b.status == "ok"  # two unavailable results would match vacuously
    assert a.model_dump() == b.model_dump()


def test_alternative_pit_lap_must_be_after_the_cut(baseline):
    with pytest.raises(FutureOrPastLap):
        baseline.run_what_if(MONZA, "LEC", 38, alt_pit_lap=30, alt_compound="HARD")


def test_every_number_is_a_labelled_figure(baseline):
    r = baseline.run_what_if(MONZA, "NOR", 20, 25, "HARD")
    figures = figures_in(r)
    assert figures
    for f in figures:
        assert f.evidence == "MODELLED" and f.caveat and f.source.startswith("baseline_v1")


def test_every_audit_number_is_a_labelled_figure(baseline):
    r = baseline.evaluate_decision("2024_small_fixture", "AAA", decision_lap=5, view_lap=12)
    figures = figures_in(r)
    assert figures
    for f in figures:
        assert f.evidence == "MODELLED" and f.caveat and f.source.startswith("baseline_v1")
        assert f.mode in ("ex_ante", "ex_post")


def test_the_what_if_carries_the_simulator_caveat_beside_the_figures(baseline):
    r = baseline.run_what_if(MONZA, "NOR", 20, 25, "HARD")
    assert r.caveats and all(isinstance(c, str) and c.strip() for c in r.caveats)
    assert all(f.caveat and f.caveat.strip() for f in figures_in(r))  # D28: the caveat is on each


def test_auditor_matches_exhaustive_enumeration(baseline, small_race, strategy_clean_root):
    """A 12-lap toy race of 3 cars. The reference enumerator, tests/strategy/brute_force.py, is
    written without the auditor, uses the same common random numbers and the D52 tie-break:
    lowest expected points loss, then earliest stop lap, then compound name."""
    from .brute_force import brute_force_best  # written in wave 2; absent until then

    best = baseline.evaluate_decision(small_race, "AAA", decision_lap=5, view_lap=12)
    assert best.recommended_action == brute_force_best(
        strategy_clean_root, small_race, "AAA", cut_lap=4, seed=42
    )


def test_strategic_figures_carry_their_mode(baseline):
    r = baseline.run_what_if(MONZA, "NOR", 20, 25, "HARD")
    assert all(f.mode == "ex_ante" for f in figures_in(r))


def test_only_expost_reads_real_strategies():  # also an import-linter contract
    assert importers_of("parc.strategy.expost") <= {"parc.strategy.baseline"}
    assert not calls_outside("actual_strategy", "expost.py")
    assert not calls_outside("actual_sc_windows", "expost.py")


def test_rule_file_limits_the_alternatives(make_backend, strategy_clean_root, toy_race_with_rules):
    """Mandatory two stops and a 20-lap stint limit, injected through the rule_config hook."""
    rule = rules(min_distinct_dry_compounds=2, mandatory_stops=2, max_stint_laps=20)
    backend = make_backend(strategy_clean_root, toy_race_with_rules, rule_config=rule)
    alts = backend.legal_alternatives(toy_race_with_rules, "AAA", cut_lap=4)
    assert alts and all(a.stops >= 2 and a.max_stint_laps <= 20 for a in alts)


def test_hindsight_is_hidden_until_the_flag(baseline):
    r = baseline.evaluate_decision(MONZA, "LEC", decision_lap=15, view_lap=30)
    assert r.verdict == "pending_hindsight" and r.ex_post_regret_pts is None


def test_priors_dominant_before_any_stop(baseline):
    s = baseline.fit_at_cut(MONZA, 10)  # no stops before lap 14
    assert "f" in s.priors_dominant or any(k.startswith("k_") for k in s.priors_dominant)


def test_pit_loss_falls_back_to_earlier_races_at_the_circuit(baseline_three_seasons):
    s = baseline_three_seasons.fit_at_cut(MONZA, 10)  # no stop yet; 2022 and 2023 are earlier
    assert s.prior_sources["pit_loss"] == "circuit_history"
    assert s.pit_loss_s.evidence == "INFERRED"
    # the median green stop loss of the earlier races: the generator's true loss is pit_lane_s +
    # synth.IN_LAP_EXTRA_S + synth.OUT_LAP_EXTRA_S, about 24 and 25 s (D64)
    assert 24.0 < s.pit_loss_s.value < 26.0


def test_pit_loss_falls_back_to_the_default_without_history(baseline):
    s = baseline.fit_at_cut(MONZA, 10)  # no stop yet and no earlier race at this circuit
    assert s.prior_sources["pit_loss"] == "default"
    assert s.pit_loss_s.evidence == "ASSUMED"


def test_pit_loss_uses_this_races_own_stops_once_they_are_visible(baseline_three_seasons):
    s = baseline_three_seasons.fit_at_cut(MONZA, 30)  # five stops visible, each about 20 s
    assert s.prior_sources["pit_loss"] not in ("default", "circuit_history")
    # this race's green stops: true loss about 22 s (pit-lane time about 20 s plus the generator's
    # in-lap and out-lap extras, D64), not the earlier races' 24 to 25 s
    assert 21.0 < s.pit_loss_s.value < 23.0


def test_priors_matter_less_as_laps_accumulate(baseline):
    early, late = baseline.fit_at_cut(MONZA, 10), baseline.fit_at_cut(MONZA, 45)
    assert late.prior_influence["f"].value <= early.prior_influence["f"].value


def test_fit_names_its_parameters(baseline):
    s = baseline.fit_at_cut(MONZA, 25)
    assert {"b_PIA", "b_LEC", "b_NOR", "f"} <= set(s.params)
    assert {"k_SOFT", "k_MEDIUM", "k_HARD"} <= set(s.params)
    assert "o_MEDIUM" not in s.params or s.params["o_MEDIUM"].value == 0  # MEDIUM is the reference


def test_ineligible_race_is_refused(baseline):
    r = baseline.evaluate_decision("2024_wet_fixture", "AAA", 5)
    assert r.status == "unavailable" and r.refusal == "UNSUPPORTED_RACE_CONDITION"


def test_ineligible_race_cannot_be_fitted(baseline):
    with pytest.raises(RaceNotEligible):
        baseline.fit_at_cut("2024_wet_fixture", 5)


def test_failure_returns_unavailable_without_a_pick(broken_backend):
    r = broken_backend.evaluate_decision(MONZA, "LEC", 15, 53)
    assert r.status == "unavailable" and r.recommended_action is None
    assert r.reason and figures_in(r) == []


def test_a_broken_simulator_makes_the_what_if_unavailable_too(broken_backend):
    r = broken_backend.run_what_if(MONZA, "NOR", 20, 25, "HARD")
    assert r.status == "unavailable" and r.reason and figures_in(r) == []


@pytest.mark.needs_cache
def test_monza_one_stop_vs_two_stop_is_sensible(real_monza_backend):
    # alt_stops=0: one stop in all instead of two (D52)
    # n_runs=1000: at the protocol default of 500 the Monte Carlo error is 0.203 after D64 (owner ruling, D65); threshold unchanged.
    r = real_monza_backend.run_what_if(
        MONZA, "PIA", 37, alt_pit_lap=None, alt_compound=None, alt_stops=0, seed=42, n_runs=1000
    )
    expected = load_expectation("monza_2024_pia_one_stop_vs_two")  # a person's direction (H5)
    assert r.status == "ok" and r.mc_se.value < 0.2 and expected.check(r)


# ---- legal strategies come from the rule file, never from code ------------------------------------


def test_the_season_default_needs_a_second_dry_compound(baseline, small_race):
    alts = baseline.legal_alternatives(small_race, "AAA", cut_lap=4)  # AAA has run MEDIUM only
    assert alts and all(1 <= a.stops <= 2 for a in alts)  # zero to two further stops, and not zero
    rec = baseline.evaluate_decision(small_race, "AAA", decision_lap=5, view_lap=12)
    assert set(rec.recommended_action.compounds) - {"MEDIUM"}  # a second dry compound is used


def test_a_rule_of_one_compound_allows_no_further_stop(
    make_backend, strategy_clean_root, small_race
):
    backend = make_backend(
        strategy_clean_root, small_race, rule_config=rules(min_distinct_dry_compounds=1)
    )
    assert any(a.stops == 0 for a in backend.legal_alternatives(small_race, "AAA", cut_lap=4))


def test_a_stop_cap_in_the_rule_file_caps_the_alternatives(
    make_backend, strategy_clean_root, small_race
):
    backend = make_backend(strategy_clean_root, small_race, rule_config=rules(max_stops=1))
    alts = backend.legal_alternatives(small_race, "AAA", cut_lap=4)
    assert alts and all(a.stops <= 1 for a in alts)


def test_a_stint_limit_in_the_rule_file_caps_every_stint(
    make_backend, strategy_clean_root, toy_race_with_rules
):
    backend = make_backend(
        strategy_clean_root, toy_race_with_rules, rule_config=rules(max_stint_laps=12)
    )
    alts = backend.legal_alternatives(toy_race_with_rules, "AAA", cut_lap=4)
    assert alts and all(a.max_stint_laps <= 12 for a in alts)


# ---- no information from the future (invariant 3) -------------------------------------------------
# Each test proves a result at a cut identical to the result on a copy of the race whose every row
# after the cut moment is permuted (tests/synth.scramble_after). The scrambled-root fixture refuses
# a scramble that changed nothing, so none of these is vacuous.


@pytest.mark.parametrize("cut", [10, 25, 38])
def test_fit_at_cut_ignores_everything_after_the_cut(baseline, scrambled_backend_at, cut):
    a = baseline.fit_at_cut(MONZA, cut)
    b = scrambled_backend_at(cut).fit_at_cut(MONZA, cut)
    assert a.model_dump() == b.model_dump()


@pytest.mark.parametrize(
    ("driver", "cut", "pit_lap"),
    [
        ("PIA", PIA_VISIBLE_CUT, 25),
        ("LEC", 38, 42),
        ("NOR", 20, 25),
        ("LEC", 10, 12),
        ("PIA", 30, 33),
    ],
)
def test_a_what_if_at_lap_n_is_identical_whatever_happens_after_n(
    baseline, scrambled_backend_at, driver, cut, pit_lap
):
    a = baseline.run_what_if(MONZA, driver, cut, pit_lap, "HARD", seed=7)
    b = scrambled_backend_at(cut).run_what_if(MONZA, driver, cut, pit_lap, "HARD", seed=7)
    assert a.status == "ok" and b.status == "ok"  # two unavailable results would match vacuously
    assert a.model_dump() == b.model_dump()


@pytest.mark.parametrize(("driver", "cut"), [("PIA", PIA_VISIBLE_CUT), ("LEC", 25), ("NOR", 30)])
def test_a_stop_count_what_if_is_identical_whatever_happens_after_the_cut(
    baseline, scrambled_backend_at, driver, cut
):
    kw = dict(alt_pit_lap=None, alt_compound=None, alt_stops=1, seed=3)
    a = baseline.run_what_if(MONZA, driver, cut, **kw)
    b = scrambled_backend_at(cut).run_what_if(MONZA, driver, cut, **kw)
    assert a.status == "ok" and b.status == "ok"  # two unavailable results would match vacuously
    assert a.model_dump() == b.model_dump()


@pytest.mark.parametrize(("driver", "decision"), [("PIA", 19), ("LEC", 15), ("NOR", 22)])
def test_an_audit_before_the_flag_does_not_depend_on_the_view_lap(baseline, driver, decision):
    """The ex_ante half is read at the cut, decision_lap - 1, whatever lap the scrubber is on: the
    same decision seen from lap 30 and from lap 36 is the same result, to the last figure."""
    a = baseline.evaluate_decision(MONZA, driver, decision, view_lap=30)
    b = baseline.evaluate_decision(MONZA, driver, decision, view_lap=36)
    assert a.status == "ok" and b.status == "ok"  # two unavailable results would match vacuously
    assert a.verdict == b.verdict == "pending_hindsight"
    assert a.recommended_action is not None and a.model_dump() == b.model_dump()


@pytest.mark.parametrize(
    ("driver", "decision", "view"), [("PIA", 19, 30), ("LEC", 15, 30), ("NOR", 22, 36)]
)
def test_an_audit_at_a_view_lap_is_identical_whatever_happens_after_the_view(
    baseline, scrambled_backend_at, driver, decision, view
):
    """Before the flag the whole result, regret included, is a function of the rows up to the view."""
    a = baseline.evaluate_decision(MONZA, driver, decision, view_lap=view)
    b = scrambled_backend_at(view).evaluate_decision(MONZA, driver, decision, view_lap=view)
    assert a.status == "ok" and b.status == "ok"  # two unavailable results would match vacuously
    assert a.verdict == "pending_hindsight" and a.model_dump() == b.model_dump()


def _record_store_cuts(monkeypatch) -> list[int]:
    """Spy on every cut a RaceStore read is given (table, weekend_table, cut_moment_s)."""
    seen: list[int] = []
    for name in ("table", "weekend_table", "cut_moment_s"):
        original = getattr(RaceStore, name)

        def spy(self, *args, _original=original, **kwargs):
            cut = next(a for a in (*args, *kwargs.values()) if isinstance(a, Cut))
            seen.append(cut.lap)
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(RaceStore, name, spy)
    return seen


def test_fit_at_cut_never_reads_past_the_cut(baseline, monkeypatch):
    seen = _record_store_cuts(monkeypatch)
    baseline.fit_at_cut(MONZA, 10)
    assert seen and max(seen) <= 10


def test_a_what_if_never_reads_past_the_cut(baseline, monkeypatch):
    seen = _record_store_cuts(monkeypatch)
    r = baseline.run_what_if(MONZA, "PIA", PIA_VISIBLE_CUT, 25, "HARD")
    assert r.status == "ok"  # an unavailable result would stop reading early and prove less
    assert seen and max(seen) <= PIA_VISIBLE_CUT


def test_an_audit_before_the_flag_never_reads_past_the_view(baseline, monkeypatch):
    seen = _record_store_cuts(monkeypatch)
    r = baseline.evaluate_decision(MONZA, "LEC", decision_lap=15, view_lap=30)
    assert r.status == "ok"  # an unavailable result would stop reading early and prove less
    assert r.ex_post_regret_pts is None and r.p_poor_ex_post is None
    assert seen and max(seen) <= 30


def test_the_audits_ex_ante_reads_are_all_at_or_before_the_cut_before_the_decision_lap(
    baseline, monkeypatch
):
    """Every ex_ante read of an audit (the fit, the spec, the rivals' plans) is at a cut of
    decision_lap - 1 or earlier, even with the scrubber far past the decision. The one read that
    may use the view is `actual_action_at`, and it is kept apart so it cannot excuse the others."""
    from parc.strategy import expost, fitting

    decision, view = 15, 40
    ante: list[tuple[str, int]] = []
    action: list[tuple[str, int]] = []
    fit_cuts: list[int] = []
    in_action = [False]
    for name in ("table", "weekend_table", "cut_moment_s"):
        original = getattr(RaceStore, name)

        def spy(self, *args, _original=original, **kwargs):
            cut = next(a for a in (*args, *kwargs.values()) if isinstance(a, Cut))
            (action if in_action[0] else ante).append((cut.race_id, cut.lap))
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(RaceStore, name, spy)

    original_action = expost.actual_action_at

    def action_spy(*args, **kwargs):
        in_action[0] = True
        try:
            return original_action(*args, **kwargs)
        finally:
            in_action[0] = False

    monkeypatch.setattr(expost, "actual_action_at", action_spy)
    original_fit = fitting.fit_at_cut

    def fit_spy(store, cfg, cut_lap, *args, **kwargs):
        fit_cuts.append(cut_lap)
        return original_fit(store, cfg, cut_lap, *args, **kwargs)

    monkeypatch.setattr(fitting, "fit_at_cut", fit_spy)

    r = baseline.evaluate_decision(MONZA, "LEC", decision_lap=decision, view_lap=view)
    assert r.status == "ok"  # an unavailable result would stop reading early and prove less
    assert action and max(lap for _, lap in action) == view  # the view read is real and separate
    assert ante and max(lap for _, lap in ante) <= decision - 1, sorted(set(ante))
    assert fit_cuts and max(fit_cuts) <= decision - 1, fit_cuts


HINDSIGHT_READERS = {
    "ex_post_inputs",
    "actual_strategy",
    "actual_rival_strategies",
    "actual_sc_windows",
    "realised_final_positions",
}


def _spy_expost(monkeypatch) -> list[str]:
    """Record every call of a public expost function, where the baseline sees it."""
    import inspect

    from parc.strategy import baseline as baseline_module
    from parc.strategy import expost

    calls: list[str] = []
    for name, original in list(vars(expost).items()):
        if (
            name.startswith("_")
            or not inspect.isfunction(original)
            or original.__module__ != expost.__name__
        ):
            continue

        def spy(*args, _original=original, _name=name, **kwargs):
            calls.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(expost, name, spy)
        if getattr(baseline_module, name, None) is original:
            monkeypatch.setattr(baseline_module, name, spy)
    return calls


def test_the_audit_asks_for_no_hindsight_before_the_flag(baseline, monkeypatch):
    """Before the flag the only expost read is the decision-lap action, at the view cut. Real
    strategies, real safety-car windows and the final positions are hindsight."""
    calls = _spy_expost(monkeypatch)
    r = baseline.evaluate_decision(MONZA, "LEC", decision_lap=15, view_lap=30)
    assert r.verdict == "pending_hindsight" and r.ex_post_regret_pts is None
    assert set(calls) <= {"actual_action_at"}, calls


def test_the_audit_asks_for_hindsight_at_the_flag(baseline, monkeypatch):
    """The spy works: at the flag the real strategies are read."""
    calls = _spy_expost(monkeypatch)
    baseline.evaluate_decision("2024_small_fixture", "AAA", decision_lap=5, view_lap=12)
    assert set(calls) & HINDSIGHT_READERS, calls


# ---- the audit enumerates exactly what the exhaustive reference enumerates -----------------------


@pytest.mark.parametrize(
    ("race", "driver", "decision"),
    [("2024_small_fixture", "AAA", 5), ("2024_toy_rules", "AAA", 5)],
)
def test_the_audit_scores_every_alternative_the_brute_force_reference_does(
    baseline, strategy_clean_root, race, driver, decision
):
    from .brute_force import brute_force_scores

    actions, expected = baseline.audit_scores(race, driver, decision)
    reference = brute_force_scores(
        strategy_clean_root, race, driver, cut_lap=decision - 1, seed=baseline.cfg.what_if.seed
    )
    assert len(actions) == len(reference) > 0
    got = {
        (tuple(a.pit_laps), tuple(a.compounds)): e for a, e in zip(actions, expected, strict=True)
    }
    want = {(s.pit_laps, s.compounds): s.expected_points for s in reference}
    assert len(got) == len(actions)  # no alternative scored twice
    assert got.keys() == want.keys()
    assert max(abs(got[k] - want[k]) for k in want) < 1e-9


# ---- the D52 tie-break: fewest further stops, earliest stop laps, then compound names -------------


def test_best_takes_the_first_of_the_exactly_tied_alternatives():
    import numpy as np

    from parc.strategy.baseline import _best

    expected = np.array([1.0, 3.0, 3.0, 3.0 - 1e-12, 2.0])  # enumeration order, three-way tie
    assert _best(expected, np.arange(5)) == 1
    assert _best(expected, np.array([2, 3, 4])) == 2  # within the candidates only
    assert _best(np.array([2.0, 3.0 + 1e-6, 3.0]), np.arange(3)) == 1  # a real gap is not a tie


@pytest.mark.parametrize(("race", "driver", "decision"), [("2024_small_fixture", "AAA", 5)])
def test_the_audit_breaks_exact_ties_by_stops_then_stop_laps_then_compound(
    baseline, race, driver, decision
):
    """On this synthetic race two plans (a stop on lap 5 or on lap 6, the same tyre) give the same
    positions in every run, so the same expected points. The audit recommends the earlier."""
    actions, expected = baseline.audit_scores(race, driver, decision)
    top = max(expected)
    tied = [a for a, e in zip(actions, expected, strict=True) if e >= top - 1e-9]
    assert (
        len(tied) > 1 and len({tuple(a.pit_laps) for a in tied}) > 1
    )  # a real tie, not a vacuous one
    want = min(tied, key=lambda a: (len(a.pit_laps), a.pit_laps, a.compounds))
    got = baseline.evaluate_decision(race, driver, decision, view_lap=12)
    assert got.status == "ok" and got.recommended_action == want


def test_best_prefers_fewer_further_stops_over_an_earlier_first_stop():
    """Tied expected points: the enumeration order puts fewer further stops first, so a one-stop
    plan wins over a two-stop plan whose first stop is earlier."""
    import numpy as np

    from parc.strategy.alternatives import DriverState, enumerate_alternatives
    from parc.strategy.baseline import _best

    state = DriverState(("MED_T",), "MED_T", 1, 0, ())
    dry = ["SOFT_T", "MED_T", "HARD_T"]
    alts = enumerate_alternatives(state, 4, 14, dry, rules(min_distinct_dry_compounds=1), 2)
    one = next(i for i in range(len(alts)) if alts.stops[i] == 1 and alts.pit_laps[i, 0] == 9)
    two = next(
        i
        for i in range(len(alts))
        if alts.stops[i] == 2 and alts.pit_laps[i, 0] == 5 and alts.pit_laps[i, 1] == 10
    )
    assert alts.pit_laps[two, 0] < alts.pit_laps[one, 0]  # the two-stop plan stops earlier
    expected = np.zeros(len(alts))
    expected[[one, two]] = 5.0
    assert _best(expected, np.arange(len(alts))) == one


# ---- inventory_unverified: True when a plan has a further stop, False when it has none -----------


def test_inventory_unverified_follows_whether_a_plan_has_a_further_stop(
    make_backend, strategy_clean_root, small_race, baseline
):
    one_stop = baseline.run_what_if(small_race, "AAA", 4, None, None, alt_stops=1)
    assert one_stop.status == "ok" and one_stop.alt_action.pit_laps
    assert one_stop.inventory_unverified is True

    # alt_stops=0 under a rule that allows no stop: the alternative is the only legal plan, so the
    # baseline is the alternative itself and neither plan has a further stop
    none = make_backend(
        strategy_clean_root,
        small_race,
        rule_config=rules(min_distinct_dry_compounds=1, max_stops=0),
    )
    zero = none.run_what_if(small_race, "AAA", 4, None, None, alt_stops=0)
    assert (
        zero.status == "ok" and not zero.alt_action.pit_laps and not zero.baseline_action.pit_laps
    )
    assert zero.inventory_unverified is False

    # alt_stops=0 where the best other plan stops: the baseline's stop is enough
    free = make_backend(
        strategy_clean_root, small_race, rule_config=rules(min_distinct_dry_compounds=1)
    )
    mixed = free.run_what_if(small_race, "AAA", 4, None, None, alt_stops=0)
    assert mixed.status == "ok" and not mixed.alt_action.pit_laps and mixed.baseline_action.pit_laps
    assert mixed.inventory_unverified is True


def test_the_audits_inventory_flag_follows_the_recommended_plan(
    make_backend, strategy_clean_root, small_race, baseline
):
    stops = baseline.evaluate_decision(small_race, "AAA", decision_lap=5, view_lap=12)
    assert stops.status == "ok" and stops.recommended_action.pit_laps
    assert stops.inventory_unverified is True
    none = make_backend(
        strategy_clean_root,
        small_race,
        rule_config=rules(min_distinct_dry_compounds=1, max_stops=0),
    )
    stay = none.evaluate_decision(small_race, "AAA", decision_lap=4, view_lap=12)
    assert stay.status == "ok" and not stay.recommended_action.pit_laps
    assert stay.inventory_unverified is False


# ---- unavailable means no recommendation --------------------------------------------------------


def test_a_driver_who_has_just_pitted_is_unavailable_until_the_new_tyre_shows(baseline):
    """The limit the leak tests must stay clear of: PIA stops on lap 19, and at cut 20 his out-lap
    ends after the leader's lap 20, so the tyre he fitted is not visible (D56). The backend says so
    instead of guessing a tyre; two laps later it answers."""
    r = baseline.run_what_if(MONZA, "PIA", PIA_TYRE_HIDDEN_CUT, 25, "HARD")
    assert r.status == "unavailable" and r.reason
    assert figures_in(r) == []
    assert r.baseline_action is None and r.alt_action is None and not r.projected_lap_trace
    assert baseline.run_what_if(MONZA, "PIA", PIA_VISIBLE_CUT, 25, "HARD").status == "ok"


def test_a_refusal_at_the_cut_says_so_in_plain_words(baseline):
    """The hidden tyre and a car that is not running are refusals at the cut, coded, worded
    plainly (no exception name) and naming only the laps the call gave (the cut and the next)."""
    cut = PIA_TYRE_HIDDEN_CUT
    r = baseline.run_what_if(MONZA, "PIA", cut, 25, "HARD")
    assert r.status == "unavailable" and r.refusal == "FUTURE_LAP_BLOCKED"
    assert "TyreUnknownAtCut" not in r.reason and "Error" not in r.reason
    assert r.reason.startswith("PIA has just pitted") and f"lap {cut + 1} or later" in r.reason
    a = baseline.evaluate_decision(MONZA, "PIA", cut + 1, view_lap=cut + 3)
    assert a.status == "unavailable" and a.refusal == "FUTURE_LAP_BLOCKED"
    assert "TyreUnknownAtCut" not in a.reason
    # the stop was the in-lap visible at the audit's cut (lap 19): the user is pointed to it
    assert a.reason == "PIA's stop was on lap 19 (its in-lap): ask about lap 19"
    assert baseline.evaluate_decision(MONZA, "PIA", 19, view_lap=cut + 3).status == "ok"
    gone = baseline.run_what_if(MONZA, "ZZZ", cut, 25, "HARD")
    assert gone.status == "unavailable" and gone.refusal == "INSUFFICIENT_DATA"
    assert gone.reason == f"ZZZ is not running at lap {cut}, so there is nothing to decide"
    assert figures_in(r) == figures_in(a) == figures_in(gone) == []


def _retire_in_the_pits(monkeypatch, driver: str, in_lap: int) -> None:
    """Every laps read loses `driver`'s rows after `in_lap`: the car went in and never came out."""
    real = RaceStore.table

    def table(self, name, cut):
        df = real(self, name, cut)
        if name != "laps" or df.empty:
            return df
        return df[~((df["driver"] == driver) & (df["lap"].astype(int) > in_lap))]

    monkeypatch.setattr(RaceStore, "table", table)


@pytest.mark.parametrize("cut", [21, 22])
def test_a_car_that_went_into_the_pits_and_never_came_out_is_not_running(
    baseline, monkeypatch, cut
):
    """PIA's in-lap 19 is the last lap two or more laps before the cut, with no out-lap: not
    "view the next lap" (it would never show), but a plain not-running refusal."""
    _retire_in_the_pits(monkeypatch, "PIA", 19)
    r = baseline.run_what_if(MONZA, "PIA", cut, None, None, alt_stops=1)
    assert r.status == "unavailable" and r.refusal == "INSUFFICIENT_DATA"
    assert r.reason.startswith(f"PIA went into the pits and has not come back out by lap {cut}")
    a = baseline.evaluate_decision(MONZA, "PIA", cut + 1, view_lap=cut + 3)
    assert a.status == "unavailable" and a.refusal == "INSUFFICIENT_DATA"
    assert a.reason.startswith(f"PIA went into the pits and has not come back out by lap {cut}")
    assert figures_in(r) == figures_in(a) == []


def test_one_lap_after_the_in_lap_is_still_just_pitted(baseline, monkeypatch):
    _retire_in_the_pits(monkeypatch, "PIA", 19)
    r = baseline.run_what_if(MONZA, "PIA", PIA_TYRE_HIDDEN_CUT, None, None, alt_stops=1)
    assert r.refusal == "FUTURE_LAP_BLOCKED" and r.reason.startswith("PIA has just pitted")


@pytest.mark.parametrize("pit_lap", [53, 60])
def test_a_stop_on_or_after_the_last_lap_is_a_plain_refusal(
    baseline, scrambled_backend_at, pit_lap
):
    """The bound comes from the race length (53 laps), not from any row after the cut: the answer
    is the same over a race scrambled after the cut."""
    r = baseline.run_what_if(MONZA, "LEC", 45, pit_lap, None)
    assert r.status == "unavailable" and r.refusal == "OUT_OF_SCOPE_V1"
    assert r.reason == (
        f"A stop on lap {pit_lap} is not a legal plan from here: the last lap you can stop on "
        "is lap 52"
    )
    assert "Error" not in r.reason and figures_in(r) == []
    other = scrambled_backend_at(45).run_what_if(MONZA, "LEC", 45, pit_lap, None)
    assert other.model_dump() == r.model_dump()


@pytest.mark.parametrize("race", ["2024_wet_fixture", "2024_red_fixture", "2024_thin_fixture"])
def test_a_refused_race_carries_no_recommended_action(baseline, race):
    r = baseline.evaluate_decision(race, "AAA", 5)
    assert r.status == "unavailable" and r.refusal is not None
    assert r.recommended_action is None and r.actual_action is None and r.verdict is None
    assert figures_in(r) == []


# ---- no race, circuit or driver is named in the strategy code -----------------------------------


def _fixture_driver_codes() -> set[str]:
    codes = set(synth.STRATEGY_REAL_LIKE_DRIVERS) | set(synth.STRATEGY_TOY_DRIVERS)
    codes |= {f"D{i:02d}" for i in range(1, 21)}  # the generic synthetic grid
    return codes


def _config_names() -> set[str]:
    names: set[str] = set()
    circuits = yaml.safe_load((ROOT / "config" / "circuits.yaml").read_text(encoding="utf-8"))
    for key, entry in circuits["circuits"].items():
        names.update({str(key), str(entry.get("name", ""))})
    for path in (ROOT / "config" / "races").glob("*.yaml"):
        for race in yaml.safe_load(path.read_text(encoding="utf-8")).get("races", []):
            names.update({str(race["race_id"]), str(race["circuit_key"]), str(race["event_name"])})
    aliases = yaml.safe_load((ROOT / "config" / "circuit_aliases.yaml").read_text(encoding="utf-8"))
    for location, key in (aliases.get("locations") or {}).items():
        names.update({str(location), str(key)})
    return {n for n in names if n}


NOT_DRIVER_CODES = {
    "RPM",  # FastF1 car-data column
    "DRS",  # FastF1 car-data column
    "RED",  # red flag
    "WET",  # wet tyre compound
    "VSC",  # virtual safety car, the label of a neutralisation window
}


def test_no_circuit_or_driver_constant_in_the_strategy_code():
    """Strings and identifiers in code (not docstrings, not comments) may not name a circuit, a
    race, a venue, a fixture driver or any three-capital-letter driver code."""
    files = sorted(STRATEGY_SRC.rglob("*.py"))
    assert files, "src/parc/strategy has no module"
    banned = _config_names() | _fixture_driver_codes()
    pattern = re.compile(
        r"(?<![A-Za-z0-9])(?:"
        + "|".join(re.escape(n) for n in sorted(banned, key=len, reverse=True))
        + r")(?![A-Za-z0-9])",
        re.I,
    )
    hits: list[str] = []
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        docs = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        }
        for node in ast.walk(tree):
            idents = []
            if isinstance(node, ast.Name):
                idents = [node.id]
            elif isinstance(node, ast.Attribute):
                idents = [node.attr]
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                idents = [node.name]
            elif isinstance(node, ast.arg):
                idents = [node.arg]
            for ident in idents:
                if pattern.search(ident):
                    hits.append(f"{path.name}:{node.lineno} identifier {ident!r}")
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docs
            ):
                text = node.value
                if pattern.search(text) or (
                    re.fullmatch(r"[A-Z]{3}", text) and text not in NOT_DRIVER_CODES
                ):
                    hits.append(f"{path.name}:{node.lineno} string {text!r}")
    assert hits == [], "race, circuit or driver constants in src/parc/strategy:\n" + "\n".join(hits)


def test_the_strategy_package_imports_no_track_b_package():
    track_b = ("parc.lab", "parc.runs", "parc.world", "parc.bridge")
    for path in sorted(STRATEGY_SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith(track_b), f"{path.name} imports {name}"
                assert name != "world" and not name.startswith("world."), (
                    f"{path.name} imports {name}"
                )
