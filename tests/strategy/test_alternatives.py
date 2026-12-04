"""Legal strategy enumeration (A2): `parc.strategy.alternatives`.

The reference below is a plain nested-loop enumeration with its own legality predicate, written
without importing the module under test. Compound and rule values are made-up toy names and
numbers; the module itself carries none.
"""

from __future__ import annotations

import ast
import itertools
import time
from pathlib import Path

import numpy as np
import pytest

from parc.strategy import alternatives as alt_mod
from parc.strategy.alternatives import Alternatives, DriverState, enumerate_alternatives
from parc.strategy.config import RuleConfig
from parc.strategy.protocol import Action
from parc.strategy.sim import NO_STOP, _check_stops

DRY = ["SOFT_T", "MED_T", "HARD_T"]  # toy names, deliberately not the real ones
TOTAL = 14
CUT = 4


def make_rules(**kw) -> RuleConfig:
    base = dict(season=2024, min_distinct_dry_compounds=2, evidence="ASSUMED", source="toy rule")
    base.update(kw)
    return RuleConfig(**base)


def first_stint_state(compound="MED_T", cut=CUT) -> DriverState:
    return DriverState(
        compounds_used=(compound,),
        current_compound=compound,
        stint_start_lap=1,
        stops_made=0,
        stint_lengths_done=(),
    )


def second_stint_state() -> DriverState:
    # stopped at the end of lap 2: first stint 2 laps, now on its second compound from lap 3
    return DriverState(
        compounds_used=("MED_T", "HARD_T"),
        current_compound="HARD_T",
        stint_start_lap=3,
        stops_made=1,
        stint_lengths_done=(2,),
    )


# ---- an independent reference ---------------------------------------------------------------


def legal(state, rules, cut, total, laps, comps) -> bool:
    """The legality predicate on one full further-stop sequence, written from the rules."""
    if any(not (cut < p < total) for p in laps):
        return False
    if any(b <= a for a, b in zip(laps, laps[1:], strict=False)):
        return False
    n_total = state.stops_made + len(laps)
    if len(set(state.compounds_used) | set(comps)) < rules.min_distinct_dry_compounds:
        return False
    if rules.mandatory_stops is not None and n_total < rules.mandatory_stops:
        return False
    if rules.max_stops is not None and n_total > rules.max_stops:
        return False
    if rules.min_sets_used is not None and n_total + 1 < rules.min_sets_used:
        return False
    starts = [state.stint_start_lap, *[p + 1 for p in laps]]
    ends = [*laps, total]
    lengths = [e - s + 1 for s, e in zip(starts, ends, strict=True)]
    new = lengths[1:]
    if rules.min_stint_laps is not None and any(n < rules.min_stint_laps for n in new):
        return False
    return not (rules.max_stint_laps is not None and any(n > rules.max_stint_laps for n in lengths))


def reference(state, rules, cut, total, dry, max_further, stops=None):
    """Rows (k, laps, compound names, longest stint) in the deterministic order, by nested loops."""
    rows = []
    counts = [stops] if stops is not None else range(max_further + 1)
    for k in counts:
        for laps in itertools.combinations(range(cut + 1, total), k):
            for comps in itertools.product(sorted(dry), repeat=k):
                if not legal(state, rules, cut, total, laps, comps):
                    continue
                starts = [state.stint_start_lap, *[p + 1 for p in laps]]
                ends = [*laps, total]
                longest = max(e - s + 1 for s, e in zip(starts, ends, strict=True))
                rows.append((k, laps, comps, longest))
    return sorted(rows, key=lambda r: (r[0], r[1], r[2]))


def as_rows(a: Alternatives):
    out = []
    for i in range(len(a)):
        k = int(a.stops[i])
        out.append(
            (
                k,
                tuple(int(p) for p in a.pit_laps[i, :k]),
                tuple(a.compounds_names[int(c)] for c in a.compounds[i, :k]),
                int(a.max_stint_laps[i]),
            )
        )
    return out


CASES = {
    "default_two_compound_rule": (first_stint_state(), make_rules(), None),
    "one_compound_allowed": (first_stint_state(), make_rules(min_distinct_dry_compounds=1), None),
    "mandatory_two_stops_20_lap_cap": (
        first_stint_state(),
        make_rules(mandatory_stops=2, max_stint_laps=20),
        None,
    ),
    "mandatory_two_stops_tight_cap": (
        first_stint_state(),
        make_rules(mandatory_stops=2, max_stint_laps=6),
        None,
    ),
    "min_stint": (first_stint_state(), make_rules(min_stint_laps=3), None),
    "max_stops_1": (first_stint_state(), make_rules(max_stops=1), None),
    "min_sets_used_3": (
        first_stint_state(),
        make_rules(min_distinct_dry_compounds=1, min_sets_used=3),
        None,
    ),
    "stops_0_restriction": (
        first_stint_state(),
        make_rules(min_distinct_dry_compounds=1),
        0,
    ),
    "stops_1_restriction": (first_stint_state(), make_rules(), 1),
    "second_stint_driver": (second_stint_state(), make_rules(), None),
    "second_stint_driver_stint_cap": (second_stint_state(), make_rules(max_stint_laps=8), None),
    "already_two_compounds_no_stop_ok": (second_stint_state(), make_rules(), 0),
    "three_distinct_needed": (
        first_stint_state(),
        make_rules(min_distinct_dry_compounds=3),
        None,
    ),
    "everything_at_once": (
        first_stint_state(),
        make_rules(
            min_distinct_dry_compounds=2,
            mandatory_stops=1,
            max_stops=2,
            min_stint_laps=2,
            max_stint_laps=9,
        ),
        None,
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_matches_the_nested_loop_reference(name):
    state, rules, stops = CASES[name]
    got = enumerate_alternatives(state, CUT, TOTAL, DRY, rules, 2, stops=stops)
    want = reference(state, rules, CUT, TOTAL, DRY, 2, stops=stops)
    assert len(got) == len(want)
    assert as_rows(got) == want  # same rows, in the same deterministic order


@pytest.mark.parametrize("name", list(CASES))
def test_every_returned_row_is_legal_and_padding_is_sim_shaped(name):
    state, rules, stops = CASES[name]
    got = enumerate_alternatives(state, CUT, TOTAL, DRY, rules, 2, stops=stops)
    for _k, laps, comps, _ in as_rows(got):
        assert legal(state, rules, CUT, TOTAL, laps, comps)
    n = len(got)
    assert got.pit_laps.shape == got.compounds.shape and got.pit_laps.shape[0] == n
    assert got.stops.shape == (n,) and got.max_stint_laps.shape == (n,)
    assert got.pit_laps.dtype.kind == "i" and got.compounds.dtype.kind == "i"
    # unused slots are NO_STOP and come last; the sim's own validator accepts the arrays
    for i in range(n):
        k = int(got.stops[i])
        assert (got.pit_laps[i, k:] == NO_STOP).all() and (got.pit_laps[i, :k] != NO_STOP).all()
    _check_stops(got.pit_laps, got.compounds, CUT, TOTAL, len(DRY), "alt")


def test_default_rules_for_a_driver_on_one_compound_give_one_or_two_further_stops():
    got = enumerate_alternatives(first_stint_state(), CUT, TOTAL, DRY, make_rules(), 2)
    assert len(got) > 0 and set(got.stops.tolist()) == {1, 2}
    assert all(set(r[2]) - {"MED_T"} for r in as_rows(got))  # a second compound is always fitted


def test_one_compound_rule_allows_zero_stops_and_max_stops_caps():
    free = enumerate_alternatives(
        first_stint_state(), CUT, TOTAL, DRY, make_rules(min_distinct_dry_compounds=1), 2
    )
    assert 0 in set(free.stops.tolist())
    capped = enumerate_alternatives(
        first_stint_state(),
        CUT,
        TOTAL,
        DRY,
        make_rules(min_distinct_dry_compounds=1, max_stops=1),
        2,
    )
    assert set(capped.stops.tolist()) == {0, 1}


def test_max_stops_counts_stops_already_made():
    got = enumerate_alternatives(second_stint_state(), CUT, TOTAL, DRY, make_rules(max_stops=2), 2)
    assert set(got.stops.tolist()) == {0, 1}  # one stop made, so at most one more


def test_stint_cap_covers_the_current_stint_and_every_new_one():
    rules = make_rules(min_distinct_dry_compounds=1, max_stint_laps=8)
    got = enumerate_alternatives(first_stint_state(), CUT, TOTAL, DRY, rules, 2)
    assert len(got) > 0 and (got.max_stint_laps <= 8).all()
    assert (got.stops >= 1).all()  # 14 laps cannot be one 8-lap stint


def test_mandatory_two_stops_with_a_20_lap_cap_on_a_55_lap_race():
    rules = make_rules(mandatory_stops=2, max_stint_laps=20)
    got = enumerate_alternatives(first_stint_state(), 4, 55, DRY, rules, 3)
    assert len(got) > 0 and (got.stops >= 2).all() and (got.max_stint_laps <= 20).all()


def test_max_stint_is_from_the_cut_on_and_excludes_completed_stints():
    state = DriverState(("MED_T", "HARD_T"), "HARD_T", 21, 1, (20,))
    got = enumerate_alternatives(state, 24, 30, DRY, make_rules(), 1, stops=0)
    assert len(got) == 1 and int(got.max_stint_laps[0]) == 10  # the current stint, laps 21 to 30


def test_a_current_stint_already_over_the_cap_leaves_no_legal_alternative():
    state = DriverState(("MED_T", "HARD_T"), "HARD_T", 5, 1, (4,))  # 26-lap stint, cap 12
    got = enumerate_alternatives(state, 24, 30, DRY, make_rules(max_stint_laps=12), 2)
    assert len(got) == 0


def test_a_completed_overlong_stint_does_not_make_alternatives_illegal():
    state = DriverState(("MED_T", "HARD_T"), "HARD_T", 21, 1, (20,))
    got = enumerate_alternatives(state, 24, 30, DRY, make_rules(max_stint_laps=12), 1, stops=0)
    assert len(got) == 1


def test_stop_laps_are_after_the_cut_and_before_the_last_lap():
    got = enumerate_alternatives(first_stint_state(), CUT, TOTAL, DRY, make_rules(), 2)
    used = got.pit_laps[got.pit_laps != NO_STOP]
    assert used.min() == CUT + 1 and used.max() == TOTAL - 1


def test_order_is_stops_then_laps_then_compound_names():
    state, rules = first_stint_state(), make_rules(min_distinct_dry_compounds=1)
    names = ["MED_T", "SOFT_T", "HARD_T"]  # given out of name order on purpose
    got = enumerate_alternatives(state, CUT, TOTAL, names, rules, 2)
    keys = [(r[0], r[1], r[2]) for r in as_rows(got)]
    assert keys == sorted(keys)
    assert got.compounds_names == tuple(names)  # indices follow the argument's order
    # earliest stop lap then compound name is what a stable argmin over equal scores picks
    flat = np.zeros(len(got))
    first = int(np.argmin(flat))
    assert as_rows(got)[first][0] == 0
    one = enumerate_alternatives(state, CUT, TOTAL, names, rules, 2, stops=1)
    row = as_rows(one)[int(np.argmin(np.zeros(len(one))))]
    assert row[1] == (CUT + 1,) and row[2] == ("HARD_T",)


def test_action_has_only_the_further_stops():
    got = enumerate_alternatives(first_stint_state(), CUT, TOTAL, DRY, make_rules(), 2)
    for i in range(len(got)):
        a = got.action(i)
        assert isinstance(a, Action)
        k = int(got.stops[i])
        assert len(a.pit_laps) == k == len(a.compounds)
        assert a.pit_laps == [int(p) for p in got.pit_laps[i, :k]]
        assert a.compounds == [got.compounds_names[int(c)] for c in got.compounds[i, :k]]
    stay_out = enumerate_alternatives(
        first_stint_state(), CUT, TOTAL, DRY, make_rules(min_distinct_dry_compounds=1), 0
    )
    assert stay_out.action(0) == Action(pit_laps=[], compounds=[])


def test_the_stops_argument_restricts_to_exactly_that_many():
    for k in (0, 1, 2):
        got = enumerate_alternatives(
            first_stint_state(),
            CUT,
            TOTAL,
            DRY,
            make_rules(min_distinct_dry_compounds=1),
            2,
            stops=k,
        )
        assert len(got) > 0 and (got.stops == k).all()


def test_no_legal_alternative_is_an_empty_result_not_an_error():
    # two stops are mandatory but only one further stop is allowed
    got = enumerate_alternatives(
        first_stint_state(), CUT, TOTAL, DRY, make_rules(mandatory_stops=2), 1
    )
    assert len(got) == 0
    assert got.pit_laps.shape[0] == 0 and got.compounds.shape == got.pit_laps.shape
    assert got.stops.shape == (0,) and got.max_stint_laps.shape == (0,)
    # a stint cap that cannot be met
    got = enumerate_alternatives(
        first_stint_state(), CUT, TOTAL, DRY, make_rules(max_stint_laps=2), 2
    )
    assert len(got) == 0
    _check_stops(got.pit_laps, got.compounds, CUT, TOTAL, len(DRY), "alt")


def test_last_lap_cut_leaves_only_staying_out():
    state = first_stint_state()
    got = enumerate_alternatives(
        state, TOTAL - 1, TOTAL, DRY, make_rules(min_distinct_dry_compounds=1), 2
    )
    assert len(got) == 1 and int(got.stops[0]) == 0
    refused = enumerate_alternatives(state, TOTAL - 1, TOTAL, DRY, make_rules(), 2)
    assert len(refused) == 0


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(cut_lap=TOTAL),
        dict(cut_lap=-1),
        dict(dry=[]),
        dict(dry=["A_T", "A_T"]),
        dict(max_further=-1),
        dict(stops=-1),
    ],
)
def test_arguments_that_cannot_describe_a_race_are_refused(kwargs):
    with pytest.raises(ValueError):
        enumerate_alternatives(
            first_stint_state(),
            kwargs.get("cut_lap", CUT),
            TOTAL,
            kwargs.get("dry", DRY),
            make_rules(),
            kwargs.get("max_further", 2),
            stops=kwargs.get("stops"),
        )


def test_a_stint_start_after_the_cut_is_refused():
    bad = DriverState(("MED_T",), "MED_T", CUT + 2, 0, ())
    with pytest.raises(ValueError):
        enumerate_alternatives(bad, CUT, TOTAL, DRY, make_rules(), 2)


def test_the_enumeration_is_pure():
    state = second_stint_state()
    a = enumerate_alternatives(state, CUT, TOTAL, DRY, make_rules(), 2)
    b = enumerate_alternatives(state, CUT, TOTAL, DRY, make_rules(), 2)
    assert np.array_equal(a.pit_laps, b.pit_laps) and np.array_equal(a.compounds, b.compounds)


def test_two_further_stops_three_compounds_over_55_laps_is_fast():
    state = DriverState(("MED_T",), "MED_T", 1, 0, ())
    t0 = time.perf_counter()
    got = enumerate_alternatives(state, 0, 55, DRY, make_rules(min_distinct_dry_compounds=1), 2)
    elapsed = time.perf_counter() - t0
    laps = 54  # stop laps 1..54
    want = 1 + laps * 3 + (laps * (laps - 1) // 2) * 9
    assert len(got) == want
    assert elapsed < 1.0, f"{elapsed:.3f}s for {len(got)} alternatives"
    print(f"\n55 laps, 2 further stops, 3 compounds: {len(got)} alternatives in {elapsed:.4f}s")


# ---- no rule, circuit, driver or compound name in the module --------------------------------


def _strings_and_identifiers(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    doc_ids = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
            ):
                doc_ids.add(id(node.body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in doc_ids:
                yield node.value
        elif isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, ast.Attribute):
            yield node.attr


def test_the_module_hard_codes_no_compound_circuit_or_driver_name():
    forbidden = {
        "soft",
        "medium",
        "hard",
        "intermediate",
        "wet",
        "monza",
        "monaco",
        "qatar",
        "miami",
    }
    path = Path(alt_mod.__file__)
    found = [
        s
        for s in _strings_and_identifiers(path)
        if any(w in s.lower().replace("_", " ").split() for w in forbidden)
    ]
    assert not found, found
    # no literal compound or driver-code strings at all
    literals = [
        s for s in _strings_and_identifiers(path) if s.isupper() and len(s) == 3 and s.isalpha()
    ]
    assert not literals


def test_the_module_imports_no_baseline_expost_or_fitting():
    tree = ast.parse(Path(alt_mod.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
    banned = {"parc.strategy.baseline", "parc.strategy.expost", "parc.strategy.fitting"}
    assert not imported & banned
    assert not any(
        m.startswith(("parc.lab", "parc.runs", "parc.world", "parc.bridge")) for m in imported
    )
