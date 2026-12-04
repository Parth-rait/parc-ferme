"""What any StrategyBackend must do (PLAN_TRACK_A.md Task A2; D49, D52; the owner's amendments).

The tests take a `backend` fixture over the strategy clean root of tests/synth.py, so another
backend (Track B's, at W9) runs the same file by adding itself to the fixture's params. They check
the interface and the cross-backend contract: result shapes, refusals, the knowledge cut and the
verdict mapping. Baseline-only behaviour (the enumeration, the rule hook, the figures' source
string) is in test_baseline.py.
"""

from __future__ import annotations

import inspect

import pytest

from parc.core import Figure, RefusalCode
from parc.data.models import RaceNotEligible
from parc.strategy.protocol import (
    Action,
    DecisionAuditResult,
    FutureOrPastLap,
    RaceModelState,
    StrategyBackend,
    TracePoint,
    WhatIfResult,
    classify_verdict,
)

from .helpers import PIA_VISIBLE_CUT, figures_in

MONZA = "2024_monza"
SMALL = "2024_small_fixture"
REFUSED = {
    "2024_wet_fixture": RefusalCode.UNSUPPORTED_RACE_CONDITION,
    "2024_red_fixture": RefusalCode.UNSUPPORTED_RACE_CONDITION,
    "2024_thin_fixture": RefusalCode.INSUFFICIENT_DATA,
}
FINAL_VERDICTS = {"good_call", "unlucky", "lucky", "mistake", "too_close_to_call"}
# (race, driver, decision lap): the in-lap each toy driver actually stops on; the race has 12 laps
SMALL_DECISIONS = [(SMALL, "AAA", 5), (SMALL, "BBB", 6), (SMALL, "CCC", 4)]
SMALL_TOTAL = 12


@pytest.fixture(params=["baseline_v1"])
def backend(request, make_backend, strategy_clean_root):
    return make_backend(strategy_clean_root)


# ---- the interface -----------------------------------------------------------------------------


def test_backend_satisfies_the_protocol(backend):
    assert isinstance(backend, StrategyBackend)
    assert isinstance(backend.name, str) and backend.name


def test_signatures_match_the_frozen_interface(backend):
    expected = {
        "fit_at_cut": [("race_id", None), ("cut_lap", None)],
        "evaluate_decision": [
            ("race_id", None),
            ("driver", None),
            ("decision_lap", None),
            ("view_lap", "none"),
        ],
        "run_what_if": [
            ("race_id", None),
            ("driver", None),
            ("cut_lap", None),
            ("alt_pit_lap", None),
            ("alt_compound", None),
            ("alt_stops", "none"),
            ("n_runs", 500),
            ("seed", 42),
        ],
    }
    for method, params in expected.items():
        for target in (StrategyBackend, backend):
            sig = inspect.signature(getattr(target, method))
            got = [(n, p.default) for n, p in sig.parameters.items() if n != "self"]
            assert [n for n, _ in got] == [n for n, _ in params], f"{method} on {target}"
            for (name, default), (_, want) in zip(got, params, strict=True):
                if want == "none":
                    assert default is None, f"{method}({name}) default"
                elif want is not None:
                    assert default == want, f"{method}({name}) default"


def test_future_or_past_lap_is_an_exception_type():
    assert issubclass(FutureOrPastLap, Exception)


# ---- fit_at_cut ---------------------------------------------------------------------------------


def test_fit_at_cut_returns_a_race_model_state(backend):
    s = backend.fit_at_cut(MONZA, 25)
    assert isinstance(s, RaceModelState) and s.race_id == MONZA and s.cut_lap == 25
    assert s.params and all(isinstance(f, Figure) for f in s.params.values())
    assert isinstance(s.pit_loss_s, Figure) and isinstance(s.sc_hazard, Figure)
    assert set(s.priors_dominant) <= set(s.params)
    assert "pit_loss" in s.prior_sources
    assert all(isinstance(f, Figure) for f in s.prior_influence.values())
    assert all(f.mode == "ex_ante" for f in figures_in(s))  # a fit at a cut is what was known


def test_fit_at_cut_is_deterministic(backend):
    assert backend.fit_at_cut(MONZA, 25).model_dump() == backend.fit_at_cut(MONZA, 25).model_dump()


# ---- run_what_if --------------------------------------------------------------------------------


def test_what_if_result_shape(backend):
    r = backend.run_what_if(MONZA, "NOR", 20, 25, "HARD")
    assert isinstance(r, WhatIfResult) and r.status == "ok" and r.refusal is None
    for name in (
        "baseline_exp_pts",
        "alt_exp_pts",
        "delta_pts",
        "p_alt_better",
        "mc_se",
        "param_se",
    ):
        assert isinstance(getattr(r, name), Figure), name
    assert r.delta_pts.value == pytest.approx(r.alt_exp_pts.value - r.baseline_exp_pts.value)
    assert 0.0 <= r.p_alt_better.value <= 1.0 and r.mc_se.value >= 0.0
    lo, hi = r.ci_90
    assert lo.value <= r.delta_pts.value <= hi.value
    assert isinstance(r.distinguishable, bool) and isinstance(r.inventory_unverified, bool)
    assert r.caveats and r.backend_name == backend.name
    for dist in (r.position_dist_baseline, r.position_dist_alt):
        assert dist and sum(f.value for f in dist.values()) == pytest.approx(1.0, abs=1e-6)
        assert all(isinstance(k, int) for k in dist)
    assert r.projected_lap_trace and all(isinstance(p, TracePoint) for p in r.projected_lap_trace)
    assert all(21 <= p.lap <= 53 for p in r.projected_lap_trace)  # from the cut to the flag
    assert {p.scenario for p in r.projected_lap_trace} == {"baseline", "alt"}
    assert r.alt_action == Action(pit_laps=[25], compounds=["HARD"])
    assert isinstance(r.baseline_action, Action)


@pytest.mark.parametrize("alt_stops", [0, 1, 2])
def test_alt_stops_counts_further_stops_after_the_cut(backend, alt_stops):
    """D52: alt_stops is the number of further stops, and with no stop lap given the backend picks
    the best laps for that count."""
    r = backend.run_what_if(MONZA, "PIA", PIA_VISIBLE_CUT, None, None, alt_stops=alt_stops)
    assert r.status == "ok" and r.delta_pts is not None
    assert len(r.alt_action.pit_laps) == alt_stops
    assert all(PIA_VISIBLE_CUT < lap <= 53 for lap in r.alt_action.pit_laps)


def test_zero_further_stops_is_one_stop_in_all_for_a_driver_who_has_stopped_once(backend):
    r = backend.run_what_if(MONZA, "PIA", 37, None, None, alt_stops=0)  # PIA stopped on lap 19
    assert r.status == "ok" and r.alt_action == Action(pit_laps=[], compounds=[])


def test_a_given_stop_lap_and_compound_are_the_alternative(backend):
    r = backend.run_what_if(MONZA, "LEC", 38, 42, "HARD")
    assert r.alt_action == Action(pit_laps=[42], compounds=["HARD"])


def test_what_if_is_deterministic_for_a_seed(backend):
    kw = dict(alt_pit_lap=None, alt_compound=None, alt_stops=1)
    a = backend.run_what_if(MONZA, "PIA", 37, seed=42, **kw)
    b = backend.run_what_if(MONZA, "PIA", 37, seed=42, **kw)
    assert a.status == "ok" and b.status == "ok"  # two unavailable results would match vacuously
    assert a.model_dump() == b.model_dump()


@pytest.mark.parametrize("alt_pit_lap", [30, 38])  # before the cut, and on it
def test_alternative_pit_lap_must_be_after_the_cut(backend, alt_pit_lap):
    with pytest.raises(FutureOrPastLap):
        backend.run_what_if(MONZA, "LEC", 38, alt_pit_lap=alt_pit_lap, alt_compound="HARD")


# ---- evaluate_decision --------------------------------------------------------------------------


def test_a_decision_cannot_be_judged_before_the_view(backend):
    with pytest.raises(FutureOrPastLap):
        backend.evaluate_decision(MONZA, "LEC", decision_lap=30, view_lap=20)


def test_hindsight_is_hidden_until_the_flag(backend):
    r = backend.evaluate_decision(MONZA, "LEC", decision_lap=15, view_lap=30)
    assert isinstance(r, DecisionAuditResult) and r.status == "ok"
    assert r.verdict == "pending_hindsight"
    assert r.ex_post_regret_pts is None and r.p_poor_ex_post is None
    assert r.ex_ante_regret_pts is not None and r.p_poor_ex_ante is not None
    assert all(f.mode == "ex_ante" for f in figures_in(r))


def test_the_default_view_is_the_decision_lap(backend):
    """At the decision lap itself no hindsight is shown. (A rival's lap-N row ends after the
    leader's, so the action at the view lap may not be known yet: a backend may then say
    unavailable, but never show ex_post figures.)"""
    r = backend.evaluate_decision(SMALL, "AAA", decision_lap=5)
    assert r.ex_post_regret_pts is None and r.p_poor_ex_post is None
    assert r.verdict == "pending_hindsight" if r.status == "ok" else r.verdict is None


def test_every_threshold_verdict_is_pending_before_the_flag(backend):
    r = backend.evaluate_decision(MONZA, "NOR", decision_lap=22, view_lap=30)
    assert set(r.threshold_verdicts) == {"0.5", "1", "2"}
    assert set(r.threshold_verdicts.values()) == {"pending_hindsight"}


@pytest.mark.parametrize(("race", "driver", "lap"), SMALL_DECISIONS)
def test_the_full_race_view_shows_hindsight(backend, race, driver, lap):
    r = backend.evaluate_decision(race, driver, decision_lap=lap, view_lap=SMALL_TOTAL)
    assert r.status == "ok" and r.verdict in FINAL_VERDICTS
    assert r.ex_post_regret_pts is not None and r.p_poor_ex_post is not None
    assert r.ex_ante_regret_pts.mode == "ex_ante" and r.p_poor_ex_ante.mode == "ex_ante"
    assert r.ex_post_regret_pts.mode == "ex_post" and r.p_poor_ex_post.mode == "ex_post"
    assert all(f.mode in ("ex_ante", "ex_post") for f in figures_in(r))  # every figure has a mode
    lo, hi = r.ci_90
    assert lo.value <= hi.value
    assert isinstance(r.inventory_unverified, bool) and r.caveats
    assert r.backend_name == backend.name


@pytest.mark.parametrize(("race", "driver", "lap"), SMALL_DECISIONS)
def test_actions_are_next_stops_from_the_decision_lap(backend, race, driver, lap):
    r = backend.evaluate_decision(race, driver, decision_lap=lap, view_lap=SMALL_TOTAL)
    action = r.recommended_action
    assert isinstance(action, Action)
    assert all(lap <= p <= SMALL_TOTAL for p in action.pit_laps)  # the cut is decision_lap - 1


@pytest.mark.parametrize(("race", "driver", "lap"), SMALL_DECISIONS)
def test_the_actual_action_is_the_stop_made_at_the_decision_lap(backend, race, driver, lap):
    """Each toy driver stops on its decision lap and fits HARD; nothing later is the action."""
    r = backend.evaluate_decision(race, driver, decision_lap=lap, view_lap=SMALL_TOTAL)
    assert r.actual_action == Action(pit_laps=[lap], compounds=["HARD"])


def test_no_stop_at_the_decision_lap_is_the_empty_action(backend):
    r = backend.evaluate_decision(SMALL, "AAA", decision_lap=3, view_lap=SMALL_TOTAL)  # stops on 5
    assert r.actual_action == Action(pit_laps=[], compounds=[])


@pytest.mark.parametrize(("race", "driver", "lap"), SMALL_DECISIONS)
def test_threshold_verdicts_and_the_headline_verdict(backend, race, driver, lap):
    r = backend.evaluate_decision(race, driver, decision_lap=lap, view_lap=SMALL_TOTAL)
    assert set(r.threshold_verdicts) == {"0.5", "1", "2"}  # regret thresholds in points (D07)
    assert set(r.threshold_verdicts.values()) <= FINAL_VERDICTS
    assert r.verdict == r.threshold_verdicts["1"]  # the headline is the one-point verdict


def _class(p: float) -> str:
    """poor when P(regret >= 1 point) >= 0.8, sound when <= 0.2 (D07); otherwise undecided."""
    return "poor" if p >= 0.8 else "sound" if p <= 0.2 else "mid"


def expected_verdict(p_ante: float, p_post: float) -> str:
    a, b = _class(p_ante), _class(p_post)
    return {
        ("sound", "sound"): "good_call",
        ("sound", "poor"): "unlucky",
        ("poor", "sound"): "lucky",
        ("poor", "poor"): "mistake",
    }.get((a, b), "too_close_to_call")


def test_the_verdict_mapping_is_the_documented_one():
    assert expected_verdict(0.1, 0.1) == "good_call"
    assert expected_verdict(0.1, 0.9) == "unlucky"
    assert expected_verdict(0.9, 0.1) == "lucky"
    assert expected_verdict(0.9, 0.9) == "mistake"
    assert expected_verdict(0.5, 0.1) == "too_close_to_call"
    assert expected_verdict(0.1, 0.5) == "too_close_to_call"


def test_the_protocols_classifier_agrees_with_the_documented_mapping():
    grid = [0.0, 0.1, 0.2, 0.21, 0.5, 0.79, 0.8, 0.9, 1.0]
    for a in grid:
        for b in grid:
            assert classify_verdict(a, b, 0.8, 0.2) == expected_verdict(a, b), (a, b)
        assert classify_verdict(a, None, 0.8, 0.2) == "pending_hindsight"


@pytest.mark.parametrize(("race", "driver", "lap"), SMALL_DECISIONS)
def test_the_verdict_follows_the_two_probabilities(backend, race, driver, lap):
    r = backend.evaluate_decision(race, driver, decision_lap=lap, view_lap=SMALL_TOTAL)
    assert r.verdict == expected_verdict(r.p_poor_ex_ante.value, r.p_poor_ex_post.value)


# ---- refusals and unavailable results -------------------------------------------------------------


@pytest.mark.parametrize("race", sorted(REFUSED))
def test_fit_at_cut_raises_for_a_refused_race(backend, race):
    with pytest.raises(RaceNotEligible) as err:
        backend.fit_at_cut(race, 5)
    assert err.value.code == REFUSED[race]


@pytest.mark.parametrize("race", sorted(REFUSED))
def test_a_refused_race_is_unavailable_for_the_audit(backend, race):
    r = backend.evaluate_decision(race, "AAA", 5)
    assert r.status == "unavailable" and r.refusal == REFUSED[race]
    assert r.reason
    assert r.verdict is None and r.recommended_action is None and r.actual_action is None
    assert r.ex_ante_regret_pts is None and r.ex_post_regret_pts is None
    assert r.p_poor_ex_ante is None and r.p_poor_ex_post is None
    assert figures_in(r) == []  # an unavailable result carries no number at all


@pytest.mark.parametrize("race", sorted(REFUSED))
def test_a_refused_race_is_unavailable_for_the_what_if(backend, race):
    r = backend.run_what_if(race, "AAA", 4, 8, "HARD")
    assert r.status == "unavailable" and r.refusal == REFUSED[race] and r.reason
    for name in ("baseline_exp_pts", "alt_exp_pts", "delta_pts", "p_alt_better", "mc_se", "ci_90"):
        assert getattr(r, name) is None, name
    assert figures_in(r) == [] and not r.projected_lap_trace


def test_a_wet_race_is_refused_as_an_unsupported_condition(backend):
    r = backend.evaluate_decision("2024_wet_fixture", "AAA", 5)
    assert r.status == "unavailable" and r.refusal == RefusalCode.UNSUPPORTED_RACE_CONDITION
    w = backend.run_what_if("2024_wet_fixture", "AAA", 4, 8, "HARD")
    assert w.status == "unavailable" and w.refusal == RefusalCode.UNSUPPORTED_RACE_CONDITION


def test_a_refusal_is_not_an_approximation(backend):
    """No part of a refused race is answered, at any cut."""
    for lap in (2, 5, 11):
        assert backend.evaluate_decision("2024_wet_fixture", "BBB", lap).status == "unavailable"


# ---- the reusable suite (A7): any backend, one call ---------------------------------------------

TRACK_B_BACKEND = "advanced_ecm_v1"
TRACK_B_MODULE = "parc.bridge"


def _track_b_skip_reason() -> str:
    """Why `advanced_ecm_v1` is not run here. It is never faked: a backend that is not there is a
    skipped case with its reason, not a stub that passes."""
    import importlib.util

    try:
        present = importlib.util.find_spec(TRACK_B_MODULE) is not None
    except (ImportError, ValueError):
        present = False
    if not present:
        return (
            f"{TRACK_B_BACKEND} does not exist yet: {TRACK_B_MODULE} (Parth's W9 backend) is not "
            "importable"
        )
    return (
        f"{TRACK_B_MODULE} is importable, but the module:callable registration that builds "
        f"{TRACK_B_BACKEND} waits for Parth's agreement (D38), so there is no way to construct it here"
    )


def available_backends() -> list:
    """pytest params: `baseline_v1`, and `advanced_ecm_v1` as a skipped case with its reason."""
    return [
        pytest.param("baseline_v1", id="baseline_v1"),
        pytest.param(
            TRACK_B_BACKEND,
            id=TRACK_B_BACKEND,
            marks=pytest.mark.skip(reason=_track_b_skip_reason()),
        ),
    ]


def run_conformance_suite(backend, scrambled_backend=None) -> None:
    """The conformance checks every `StrategyBackend` must pass, as one callable.

    `backend` reads the strategy clean root of tests/synth.py (2024_monza, 2024_small_fixture and
    the refused wet, red and thin fixtures). `scrambled_backend`, when given, reads the same root
    with 2024_monza permuted after lap 38; the Cut check then also compares the two (invariant 3).
    Checks: the protocol and its signatures; the result models; the Cut (impossible laps raise,
    hindsight stays hidden before the flag, nothing after lap 38 changes an answer); and
    `unavailable` with a refusal or a reason, and no figure, wherever there is no answer.
    """
    # the protocol
    assert isinstance(backend, StrategyBackend)
    assert isinstance(backend.name, str) and backend.name
    for method in ("fit_at_cut", "evaluate_decision", "run_what_if"):
        got = list(inspect.signature(getattr(backend, method)).parameters)
        want = list(inspect.signature(getattr(StrategyBackend, method)).parameters)[1:]  # no self
        assert got == want, f"{method} signature differs from the frozen protocol"

    # result models, and every figure labelled with a mode and the backend's own name
    state = backend.fit_at_cut(MONZA, 25)
    assert isinstance(state, RaceModelState) and state.cut_lap == 25
    assert all(f.mode == "ex_ante" for f in figures_in(state))
    ok = backend.run_what_if(MONZA, "NOR", 20, 25, "HARD")
    assert isinstance(ok, WhatIfResult) and ok.status == "ok" and ok.backend_name == backend.name
    assert ok.caveats and ok.alt_action == Action(pit_laps=[25], compounds=["HARD"])
    figs = figures_in(ok)
    assert figs and all(f.evidence == "MODELLED" and f.mode for f in figs)
    assert all(f.source.startswith(backend.name) for f in figs)
    assert all(21 <= p.lap <= 53 for p in ok.projected_lap_trace)  # from the cut to the flag

    # the Cut: impossible laps raise, hindsight is hidden before the flag
    with pytest.raises(FutureOrPastLap):
        backend.run_what_if(MONZA, "LEC", 38, alt_pit_lap=38, alt_compound="HARD")
    with pytest.raises(FutureOrPastLap):
        backend.evaluate_decision(MONZA, "LEC", decision_lap=30, view_lap=20)
    early = backend.evaluate_decision(MONZA, "NOR", decision_lap=22, view_lap=30)
    assert early.status == "ok" and early.verdict == "pending_hindsight"
    assert early.ex_post_regret_pts is None and early.p_poor_ex_post is None
    assert all(f.mode == "ex_ante" for f in figures_in(early))
    if scrambled_backend is not None:  # no read past the cut
        assert backend.fit_at_cut(MONZA, 38).model_dump() == (
            scrambled_backend.fit_at_cut(MONZA, 38).model_dump()
        )
        a = backend.run_what_if(MONZA, "LEC", 38, 42, "HARD", seed=7)
        b = scrambled_backend.run_what_if(MONZA, "LEC", 38, 42, "HARD", seed=7)
        assert a.status == "ok" and a.model_dump() == b.model_dump()

    # unavailable, with a reason, and no number, where there is no answer
    for race, code in sorted(REFUSED.items()):
        with pytest.raises(RaceNotEligible):
            backend.fit_at_cut(race, 5)
        for r in (
            backend.evaluate_decision(race, "AAA", 5),
            backend.run_what_if(race, "AAA", 4, 8, "HARD"),
        ):
            assert r.status == "unavailable" and r.refusal == code and r.reason
            assert figures_in(r) == []
            assert not getattr(r, "verdict", None) and not getattr(r, "alt_action", None)


@pytest.mark.parametrize("backend_name", available_backends())
def test_any_backend_satisfies_the_protocol(
    backend_name, make_backend, strategy_clean_root, scrambled_backend
):
    assert backend_name == "baseline_v1"  # only reached for a backend this file can construct
    run_conformance_suite(make_backend(strategy_clean_root), scrambled_backend)
