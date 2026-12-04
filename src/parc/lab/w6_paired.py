"""W6 paired Monte Carlo: standard errors and common random numbers (CLAUDE.md "Keep simulations reproducible").

Every draw comes from numpy.random.default_rng, seeded through SeedSequence from (seed, pair index, stream), so a
seed repeats exactly and separate streams never share numbers. Used on World and Lab toys before any corpus result.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

Z95 = 1.959964  # the two-sided 95 % normal quantile (nominal; the paired sample is not assumed normal)

Sim = Callable[[float, np.random.Generator], float]


def paired_difference(a: np.ndarray, b: np.ndarray) -> dict[str, object]:
    """Mean of a - b, its standard error (sample sd / sqrt n) and a nominal 95 % interval."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if a.shape != b.shape or a.ndim != 1 or a.size < 2:
        raise ValueError("paired samples must be equal-length 1-D arrays with at least two pairs")
    d = a - b
    n = int(d.size)
    mean = np.mean(d)
    se = np.std(d, ddof=1) / np.sqrt(n)
    return {"n": n, "mean": mean, "se": se, "ci95": (mean - Z95 * se, mean + Z95 * se)}


def run_paired(seed: int, n_pairs: int, sim_a: Sim, sim_b: Sim, common: bool = True) -> np.ndarray:
    """Run two strategies on the same random draws, pair by pair; returns an (n_pairs, 2) array.

    With `common=True` both strategies see the same common shock c (common random numbers). Each keeps its own
    private stream for its own noise. With `common=False` strategy B gets an independent shock, for comparison.
    """
    out = np.empty((n_pairs, 2), dtype=float)
    for k in range(n_pairs):
        c = np.random.default_rng(np.random.SeedSequence([seed, k, 0])).standard_normal()
        c_b = c if common else np.random.default_rng(np.random.SeedSequence([seed, k, 3])).standard_normal()
        out[k, 0] = sim_a(c, np.random.default_rng(np.random.SeedSequence([seed, k, 1])))
        out[k, 1] = sim_b(c_b, np.random.default_rng(np.random.SeedSequence([seed, k, 2])))
    return out
