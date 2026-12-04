"""W6 synthetic recovery: an independent generator with known parameters, recovered by least squares.

The generator does not import any engine (it is checked against a second implementation, CLAUDE.md "How to work").
Tests first: these run on the HPC only (scripts/hpc/w6_tests_job.sbatch).
"""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np

from parc.lab.w6_synthetic import TRUE, generate_races, ols_recover, standard_errors

SRC = Path(__file__).resolve().parents[2] / "src" / "parc" / "lab" / "w6_synthetic.py"


def test_generator_imports_no_parc_engine():
    tree = ast.parse(SRC.read_text())
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
    assert not [n for n in names if n.startswith("parc")], names


def test_noise_free_races_recover_the_truth_exactly():
    races = generate_races(TRUE, n_races=6, laps=40, sigma=0.0, seed=1)
    est = ols_recover(races)
    for key, value in TRUE.items():
        assert abs(est[key] - value) < 1e-9, key


def test_noisy_races_recover_within_four_standard_errors():
    races = generate_races(TRUE, n_races=12, laps=50, sigma=0.15, seed=7)
    est = ols_recover(races)
    se = standard_errors(races)
    for key, value in TRUE.items():
        assert abs(est[key] - value) < 4.0 * se[key], (key, est[key], value, se[key])


def test_recovery_is_repeatable_for_a_seed_and_differs_across_seeds():
    a = ols_recover(generate_races(TRUE, n_races=4, laps=30, sigma=0.1, seed=3))
    b = ols_recover(generate_races(TRUE, n_races=4, laps=30, sigma=0.1, seed=3))
    c = ols_recover(generate_races(TRUE, n_races=4, laps=30, sigma=0.1, seed=4))
    assert a == b
    assert a != c


def test_one_stop_races_keep_fuel_and_tyre_age_separable():
    # within a race the fuel count and the tyre age are not collinear once a stop is in the race (D01 warning)
    races = generate_races(TRUE, n_races=4, laps=40, sigma=0.0, seed=2)
    ages = np.concatenate([r["tyre_age"] for r in races])
    fuel = np.concatenate([r["fuel_laps"] for r in races])
    assert np.linalg.matrix_rank(np.column_stack([np.ones_like(ages), ages, fuel])) == 3


def test_standard_errors_shrink_with_more_data():
    small = standard_errors(generate_races(TRUE, n_races=3, laps=30, sigma=0.15, seed=5))
    large = standard_errors(generate_races(TRUE, n_races=12, laps=30, sigma=0.15, seed=5))
    for key in TRUE:
        assert large[key] < small[key]
