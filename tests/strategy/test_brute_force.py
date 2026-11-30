"""The reference enumerator of tests/strategy/brute_force.py (D52).

It is the independent check on the auditor's exhaustive enumeration, so it is checked itself: it
imports none of the engine it checks, it enumerates exactly the legal alternatives (counted here by
formulas that share no code with it), it breaks ties as D52 says, and it returns the empty Action
when staying out is best.
"""

from __future__ import annotations

import ast
import math
from functools import cache
from pathlib import Path

import numpy as np
import pytest

from parc.data.store import RaceStore
from parc.strategy import fitting, sim
from parc.strategy.alternatives import DriverState
from parc.strategy.config import default_rule_config
from parc.strategy.protocol import Action

from . import brute_force
from .brute_force import brute_force_best, brute_force_scores
from .helpers import rules

BRUTE_FORCE = Path(brute_force.__file__)
FORBIDDEN = ("parc.strategy.baseline", "parc.strategy.alternatives", "parc.strategy.expost")


# ---- independence -----------------------------------------------------------------------------


def _imported_names(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            names.add(base)
            names.update(f"{base}.{a.name}" for a in node.names)
    return names


def test_the_reference_imports_none_of_the_engine_it_checks():
    names = _imported_names(BRUTE_FORCE)
    bad = {n for n in names if n.startswith(FORBIDDEN)}
    assert not bad, f"brute_force.py imports {sorted(bad)}"
    # relative imports could reach the same modules by another spelling
    assert not {n for n in names if n.startswith(".")}, "brute_force.py uses a relative import"
    assert {"parc.strategy.sim", "parc.strategy.fitting", "parc.data.store"} <= names


# ---- the count of what it enumerates, from formulas that share no code with it -----------------


def _tuples_with_enough_distinct(n_names: int, used: int, k: int, need: int) -> int:
    """Compound tuples of length k over `n_names` names, of which `used` were already run, whose
    union with the used set has at least `need` names. Only needed for need <= 2 and used >= 1."""
    total = n_names**k
    if need <= used:
        return total
    if need == used + 1:
        return total - used**k  # all inside the used set add nothing new
    raise AssertionError("not needed by these tests")


def test_it_enumerates_exactly_the_legal_alternatives_of_the_small_race(
    small_race, strategy_clean_root, strategy_cfg
):
    store = RaceStore(strategy_clean_root / small_race)
    state = fitting.driver_state(store, strategy_cfg, "AAA", 4)
    assert state.compounds_used == ("MEDIUM",) and state.stops_made == 0
    names = tuple(strategy_cfg.compounds.dry)
    total, cut = store.total_laps, 4

    # stop laps 5 .. 11, seven of them; zero to two further stops; two distinct compounds needed,
    # so staying out is illegal and every tuple must contain a compound other than MEDIUM
    expected = sum(
        math.comb(total - 1 - cut, k)
        * _tuples_with_enough_distinct(len(names), len(state.compounds_used), k, 2)
        for k in range(strategy_cfg.enumeration.max_further_stops + 1)
    )
    assert expected == 182  # 0 + 7 * 2 + 21 * 8, worked by hand

    scored = brute_force_scores(strategy_clean_root, small_race, "AAA", cut, seed=42)
    assert len(scored) == expected
    assert len({(s.pit_laps, s.compounds) for s in scored}) == expected  # no alternative twice
    assert all(cut < p < total for s in scored for p in s.pit_laps)


def _count_by_stints(state, cut, total, names, rules_, max_stops):
    """Legal alternatives counted by composing stint lengths instead of choosing stop laps: the
    race from the current stint's first lap is `total - start + 1` laps, cut into one current
    stint and `k` new ones, whose lengths are then bounded by the rule fields."""
    start = state.stint_start_lap
    n_laps = total - start + 1
    lo_new = max(1, rules_.min_stint_laps or 1)
    hi = rules_.max_stint_laps or n_laps
    lo_current = cut - start + 2  # the first stop is at least the lap after the cut

    @cache
    def compositions(laps_left: int, parts: int) -> int:
        if parts == 0:
            return int(laps_left == 0)
        return sum(compositions(laps_left - n, parts - 1) for n in range(lo_new, hi + 1))

    used = set(state.compounds_used)
    total_count = 0
    for k in range(max_stops + 1):
        stops = state.stops_made + k
        if rules_.mandatory_stops is not None and stops < rules_.mandatory_stops:
            continue
        if rules_.max_stops is not None and stops > rules_.max_stops:
            continue
        ways = 0
        for first in range(lo_current, min(hi, n_laps) + 1):
            if k == 0:
                ways += int(first == n_laps)
            else:
                ways += compositions(n_laps - first, k)
        assigns = 0
        names_sorted = sorted(names)
        for code in range(len(names_sorted) ** k):
            picked, c = set(), code
            for _ in range(k):
                picked.add(names_sorted[c % len(names_sorted)])
                c //= len(names_sorted)
            assigns += int(len(used | picked) >= rules_.min_distinct_dry_compounds)
        total_count += ways * assigns
    return total_count


@pytest.mark.parametrize(
    "limits",
    [
        {},
        {"max_stint_laps": 20},
        {"min_stint_laps": 6, "max_stint_laps": 18},
        {"mandatory_stops": 2, "max_stint_laps": 20},
        {"max_stops": 1, "min_distinct_dry_compounds": 1},
    ],
)
def test_the_rule_fields_cut_the_enumeration_as_stint_counting_says(
    toy_race_with_rules, strategy_clean_root, strategy_cfg, limits
):
    store = RaceStore(strategy_clean_root / toy_race_with_rules)
    state = fitting.driver_state(store, strategy_cfg, "AAA", 4)
    names = tuple(strategy_cfg.compounds.dry)
    rule = rules(**limits)
    got = brute_force.legal_alternatives(
        state, 4, store.total_laps, names, rule, strategy_cfg.enumeration.max_further_stops
    )
    want = _count_by_stints(
        state, 4, store.total_laps, names, rule, strategy_cfg.enumeration.max_further_stops
    )
    assert len(got) == want and want > 0
    assert len(set(got)) == len(got)


# ---- tie-break and stay-out, on a hand-made spec with no randomness in it ----------------------


def _flat_spec(*, rival_offset_s: float | None, n_laps: int = 8, compounds=("HARD", "SOFT")):
    """Every compound identical, no noise, no parameter spread, no neutralisation and a fixed pit
    loss of 20 s. With no rival the target is first however it runs, so every alternative ties
    exactly. With one rival `rival_offset_s` seconds behind (positive), any stop loses the lead."""
    k = len(compounds)
    n_riv = 0 if rival_offset_s is None else 1
    lay = sim.theta_layout(n_riv, k)
    mean = np.zeros(lay.size)
    mean[lay.b] = 90.0
    mean[lay.k] = 0.1
    cut = 4
    return sim.SimSpec(
        cut_lap=cut,
        total_laps=cut + n_laps,
        compounds=compounds,
        theta_mean=mean,
        theta_chol=np.zeros((lay.size, lay.size)),
        target_compound=0,
        target_age_next_lap=5.0,
        rival_offset_s=np.array([] if n_riv == 0 else [rival_offset_s]),
        rival_compound=np.zeros(n_riv, dtype=np.int64),
        rival_age_next_lap=np.full(n_riv, 5.0),
        rival_pit_laps=np.zeros((n_riv, 1), dtype=np.int64),
        rival_pit_compounds=np.zeros((n_riv, 1), dtype=np.int64),
        noise_sd_s=np.zeros(1 + n_riv),
        first_lap_age=1.0,
        pit_loss_range_s=(20.0, 20.0),
        t_seg_s=0.0,
        sc_lap_factor=1.6,
        vsc_lap_factor=1.4,
        sc_duration_laps=3,
        vsc_duration_laps=2,
        hazard_phase=np.zeros(n_laps, dtype=np.int64),
        sc_alpha=np.zeros(1),
        sc_beta=np.ones(1),
        vsc_alpha=np.zeros(1),
        vsc_beta=np.ones(1),
        dirty_gap_s=1.0,
        dirty_penalty_s=0.0,
    )


def _state(compound: str = "HARD", used: tuple[str, ...] = ("HARD",)) -> DriverState:
    return DriverState(
        compounds_used=used,
        current_compound=compound,
        stint_start_lap=1,
        stops_made=0,
        stint_lengths_done=(),
    )


def _best(spec, rule, state, strategy_cfg, max_stops: int | None = None):
    cfg = strategy_cfg
    if max_stops is not None:
        cfg = cfg.model_copy(
            update={
                "enumeration": cfg.enumeration.model_copy(update={"max_further_stops": max_stops})
            }
        )
    common = sim.draw_common(5, 20, spec)
    scored = brute_force.score_all(spec, common, state, rule, cfg, 2024)
    return scored, brute_force.best_of(scored)


def test_exact_ties_go_to_the_earliest_stop_lap_then_the_compound_name(strategy_cfg):
    """One stop is mandatory and the target leads whatever it does: every one-stop alternative has
    the same expected points. The earliest stop lap wins, and on that lap the compound whose name
    comes first."""
    spec = _flat_spec(rival_offset_s=None)  # cut 4 of 12: stop laps 5 .. 11
    rule = rules(mandatory_stops=1, max_stops=1, min_distinct_dry_compounds=1)
    scored, best = _best(spec, rule, _state(), strategy_cfg)
    assert len(scored) == 7 * 2
    assert len({round(s.expected_points, 12) for s in scored}) == 1  # an exact tie
    assert best is not None
    assert (best.pit_laps, best.compounds) == ((5,), ("HARD",))

    # a rule that needs a second compound removes HARD: the only way to tie-break is by lap, SOFT
    forced = rules(mandatory_stops=1, max_stops=1, min_distinct_dry_compounds=2)
    scored, best = _best(spec, forced, _state(), strategy_cfg)
    assert len(scored) == 7
    assert (best.pit_laps, best.compounds) == ((5,), ("SOFT",))


def test_the_compound_name_decides_when_the_lap_is_the_same(strategy_cfg):
    """Order the compounds so that the name order and the order in the spec differ: the pick follows
    the name (HARD before SOFT), not the position in `spec.compounds`."""
    spec = _flat_spec(rival_offset_s=None, compounds=("SOFT", "HARD"))
    rule = rules(mandatory_stops=1, max_stops=1, min_distinct_dry_compounds=1)
    _, best = _best(spec, rule, _state("SOFT", ("SOFT",)), strategy_cfg)
    assert (best.pit_laps, best.compounds) == ((5,), ("HARD",))


def test_a_tie_between_stop_counts_goes_to_the_fewer_stops(strategy_cfg):
    """With no rule forcing a stop and the target first whatever it does, staying out ties with
    every stop plan; the enumeration order puts the fewest stops first."""
    spec = _flat_spec(rival_offset_s=None)
    rule = rules(min_distinct_dry_compounds=1)
    scored, best = _best(spec, rule, _state(), strategy_cfg)
    assert len(scored) == 1 + 7 * 2 + 21 * 4  # stay out, one stop, two stops
    assert (best.pit_laps, best.compounds) == ((), ())


def test_it_returns_the_empty_action_when_staying_out_is_best(strategy_cfg):
    """A rival 5 s behind, equal pace, and a 20 s stop: any stop loses the win, staying out keeps
    it, so the strictly best alternative is to stay out."""
    spec = _flat_spec(rival_offset_s=5.0)
    rule = rules(min_distinct_dry_compounds=1)
    scored, best = _best(spec, rule, _state(), strategy_cfg)
    stay = [s for s in scored if s.pit_laps == ()]
    assert len(stay) == 1 and best is stay[0]
    assert all(s.expected_points < stay[0].expected_points - 1e-6 for s in scored if s.pit_laps)
    assert brute_force.as_action(best) == Action(pit_laps=[], compounds=[])


def test_epsilon_separates_noise_from_real_differences(strategy_cfg):
    spec = _flat_spec(rival_offset_s=5.0)
    scored, _ = _best(spec, rules(min_distinct_dry_compounds=1), _state(), strategy_cfg)
    gaps = sorted({round(s.expected_points, 9) for s in scored})
    assert len(gaps) == 2 and gaps[1] - gaps[0] > 1e3 * brute_force.TIE_EPSILON_PTS


def test_best_of_nothing_is_none():
    assert brute_force.best_of([]) is None


# ---- on the toy race through the real fit ------------------------------------------------------


def test_brute_force_best_returns_a_legal_action_and_is_reproducible(
    small_race, strategy_clean_root, strategy_cfg
):
    a = brute_force_best(strategy_clean_root, small_race, "AAA", cut_lap=4, seed=42)
    b = brute_force_best(strategy_clean_root, small_race, "AAA", cut_lap=4, seed=42)
    assert isinstance(a, Action) and a == b
    store = RaceStore(strategy_clean_root / small_race)
    state = fitting.driver_state(store, strategy_cfg, "AAA", 4)
    rule = default_rule_config(2024, strategy_cfg)
    assert (tuple(a.pit_laps), tuple(a.compounds)) in set(
        brute_force.legal_alternatives(state, 4, 12, tuple(strategy_cfg.compounds.dry), rule, 2)
    )
    assert set(a.compounds) - {"MEDIUM"}  # the season default needs a second dry compound
