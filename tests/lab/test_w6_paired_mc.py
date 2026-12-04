"""W6 paired Monte Carlo: standard errors, nominal 95 % coverage on a toy with a known difference, common random numbers.

Tests first: run on the HPC only.
"""

from __future__ import annotations

import numpy as np

from parc.lab.w6_paired import paired_difference, run_paired

TRUE_DIFF = -0.3  # strategy A minus strategy B, by construction


def sim_a(common: float, rng: np.random.Generator) -> float:
    return 10.0 + common + 0.5 * rng.standard_normal()


def sim_b(common: float, rng: np.random.Generator) -> float:
    # a - b = (10 + c + e_a) - (10 - TRUE_DIFF + c + e_b) = TRUE_DIFF + e_a - e_b
    return 10.0 - TRUE_DIFF + common + 0.5 * rng.standard_normal()


def test_paired_difference_se_matches_the_textbook_formula():
    a = np.array([3.0, 4.0, 5.0, 6.0])
    b = np.array([1.0, 1.0, 1.0, 1.0])
    out = paired_difference(a, b)
    d = a - b
    assert out["n"] == 4
    assert out["mean"] == np.mean(d)
    assert out["se"] == np.std(d, ddof=1) / np.sqrt(4)
    assert out["ci95"][0] < out["mean"] < out["ci95"][1]


def test_coverage_of_the_nominal_95_percent_interval_on_a_known_difference():
    n_experiments, n_pairs = 400, 200
    hits = 0
    for e in range(n_experiments):
        diffs = run_paired(seed=1000 + e, n_pairs=n_pairs, sim_a=sim_a, sim_b=sim_b, common=True)
        out = paired_difference(diffs[:, 0], diffs[:, 1])
        lo, hi = out["ci95"]
        hits += int(lo <= TRUE_DIFF <= hi)
    coverage = hits / n_experiments
    # binomial standard error at 400 experiments is about 0.011; +/- 3 SE around 0.95
    assert 0.917 <= coverage <= 0.983, coverage


def test_common_random_numbers_cut_the_variance_of_the_difference():
    crn = run_paired(seed=11, n_pairs=2000, sim_a=sim_a, sim_b=sim_b, common=True)
    indep = run_paired(seed=11, n_pairs=2000, sim_a=sim_a, sim_b=sim_b, common=False)
    sd_crn = np.std(crn[:, 0] - crn[:, 1], ddof=1)
    sd_indep = np.std(indep[:, 0] - indep[:, 1], ddof=1)
    assert sd_crn < 0.5 * sd_indep


def test_run_paired_is_repeatable_for_a_seed_and_differs_across_seeds():
    a = run_paired(seed=7, n_pairs=50, sim_a=sim_a, sim_b=sim_b, common=True)
    b = run_paired(seed=7, n_pairs=50, sim_a=sim_a, sim_b=sim_b, common=True)
    c = run_paired(seed=8, n_pairs=50, sim_a=sim_a, sim_b=sim_b, common=True)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_mean_difference_is_unbiased_for_the_known_difference():
    diffs = run_paired(seed=99, n_pairs=20000, sim_a=sim_a, sim_b=sim_b, common=True)
    est = paired_difference(diffs[:, 0], diffs[:, 1])
    assert abs(est["mean"] - TRUE_DIFF) < 4 * est["se"]
