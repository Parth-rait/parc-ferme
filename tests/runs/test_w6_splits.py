"""check_disjoint for W6 World splits (D18: never split by lap; CLAUDE.md invariant 13). Tests first."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from parc.runs.splits import (
    OverlapError,
    SplitByLapError,
    UnassignedRunError,
    assign_run,
    check_disjoint,
    check_runs,
    load_split,
)

REPO = Path(__file__).resolve().parents[2]

ROLES = {
    "train": {"circuits": ["monza", "spa"], "seeds": [101, 102]},
    "validation": {"circuits": ["silverstone"], "seeds": [201]},
    "test": {"circuits": ["catalunya"], "seeds": [301]},
}


def test_disjoint_roles_pass_and_report_counts():
    report = check_disjoint(ROLES)
    assert report["ok"] is True
    assert report["n_circuits"] == 4
    assert report["n_seeds"] == 4


def test_empty_split_passes():
    assert check_disjoint({})["ok"] is True
    assert check_disjoint({"train": {"circuits": [], "seeds": []}})["ok"] is True


def test_shared_seed_across_roles_is_refused():
    roles = {**ROLES, "test": {"circuits": ["catalunya"], "seeds": [101]}}
    with pytest.raises(OverlapError, match="seed 101"):
        check_disjoint(roles)


def test_shared_circuit_across_roles_is_refused():
    roles = {**ROLES, "test": {"circuits": ["monza"], "seeds": [301]}}
    with pytest.raises(OverlapError, match="monza"):
        check_disjoint(roles)


def test_split_by_lap_is_refused():
    roles = {"train": {"circuits": ["monza"], "seeds": [1], "laps": [1, 2, 3]}}
    with pytest.raises(SplitByLapError):
        check_disjoint(roles)


def test_excluded_pilot_seed_must_not_be_in_a_role():
    pilot = {"pilot": {"seeds": [101], "circuits": ["monza"]}}
    with pytest.raises(OverlapError, match="seed 101"):
        check_disjoint(ROLES, excluded=pilot)


def test_excluded_pilot_circuits_may_overlap_roles_but_seeds_may_not():
    pilot = {"pilot": {"seeds": [9001], "circuits": ["monza", "catalunya"]}}
    assert check_disjoint(ROLES, excluded=pilot)["ok"] is True


def test_a_race_is_in_the_role_of_its_circuit_and_seed():
    assert assign_run(ROLES, "monza", 101) == "train"
    assert assign_run(ROLES, "silverstone", 201) == "validation"


def test_counterfactual_on_a_held_out_seed_of_a_train_circuit_is_refused():
    # a same-seed re-run (D17 regret) must sit in the same role as its parent race
    with pytest.raises(UnassignedRunError):
        assign_run(ROLES, "monza", 301)


def test_check_runs_refuses_an_unassigned_run():
    with pytest.raises(UnassignedRunError):
        check_runs(ROLES, [("monza", 101), ("monza", 301)])


def test_check_runs_counts_each_role():
    counts = check_runs(ROLES, [("monza", 101), ("spa", 102), ("silverstone", 201), ("catalunya", 301)])
    assert counts == {"train": 2, "validation": 1, "test": 1}


def test_check_runs_empty_list_is_zero_counts():
    assert check_runs(ROLES, []) == {"train": 0, "validation": 0, "test": 0}


def test_shipped_proposed_split_is_disjoint_and_loads():
    roles, excluded = load_split(REPO / "config" / "lab" / "w6_split_PROPOSED.json")
    assert set(roles) == {"train", "validation", "test"}
    report = check_disjoint(roles, excluded=excluded)
    assert report["ok"] is True
    assert report["n_circuits"] == 6
    assert report["n_seeds"] == 8


def test_shipped_split_is_not_marked_frozen():
    doc = json.loads((REPO / "config" / "lab" / "w6_split_PROPOSED.json").read_text())
    assert doc["frozen"] is False
    assert doc["owner_signature"] is None
