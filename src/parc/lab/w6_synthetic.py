"""W6 synthetic recovery generator: races with known coefficients, recovered by ordinary least squares.

Independent of every engine (no parc or world import): it is the second implementation the engine is checked against
(CLAUDE.md "How to work"). Each race is a reference first stint on the medium set and one stop to a soft or hard set.
Per lap i of N (1-indexed), with age = laps on the current set and fuel_laps = N - i:

  lap_time = intercept + soft * b_soft + hard * b_hard + tyre_age * tau + fuel_laps * phi + noise

Standard library plus numpy only.
"""

from __future__ import annotations

import numpy as np

# The truth the recovery test uses. Toy values, not fitted to anything.
TRUE = {"intercept": 90.0, "soft": -0.5, "hard": 0.3, "tyre_age": 0.05, "fuel_laps": 0.03}
COLUMNS = ("intercept", "soft", "hard", "tyre_age", "fuel_laps")


def generate_races(params: dict[str, float], n_races: int, laps: int, sigma: float, seed: int) -> list[dict[str, np.ndarray]]:
    """Synthetic one-stop races. Each dict has arrays lap_time, soft, hard, tyre_age, fuel_laps, and the stop lap."""
    if laps < 6:
        raise ValueError("need at least 6 laps for a stop with a non-trivial stint")
    rng = np.random.default_rng(seed)
    races = []
    for race_index in range(n_races):
        stop = int(rng.integers(2, laps - 1))  # a stop after lap 2..laps-2, so both stints have laps
        compound = "soft" if race_index % 2 == 0 else "hard"  # alternate, so both compounds are always present
        i = np.arange(1, laps + 1)
        second = i > stop
        age = np.where(second, i - stop - 1, i - 1).astype(float)
        soft = (second & (compound == "soft")).astype(float)
        hard = (second & (compound == "hard")).astype(float)
        fuel = (laps - i).astype(float)
        mean = (
            params["intercept"]
            + params["soft"] * soft
            + params["hard"] * hard
            + params["tyre_age"] * age
            + params["fuel_laps"] * fuel
        )
        lap_time = mean + sigma * rng.standard_normal(laps)
        races.append(
            {"lap_time": lap_time, "soft": soft, "hard": hard, "tyre_age": age, "fuel_laps": fuel, "stop": stop}
        )
    return races


def _design(races: list[dict[str, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    X = np.column_stack(
        [
            np.ones(sum(r["lap_time"].size for r in races)),
            np.concatenate([r["soft"] for r in races]),
            np.concatenate([r["hard"] for r in races]),
            np.concatenate([r["tyre_age"] for r in races]),
            np.concatenate([r["fuel_laps"] for r in races]),
        ]
    )
    y = np.concatenate([r["lap_time"] for r in races])
    return X, y


def ols_recover(races: list[dict[str, np.ndarray]]) -> dict[str, float]:
    """Least-squares estimates of the five coefficients, keyed as TRUE."""
    X, y = _design(races)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return {name: float(value) for name, value in zip(COLUMNS, beta)}


def standard_errors(races: list[dict[str, np.ndarray]]) -> dict[str, float]:
    """Classical standard errors: sqrt(diag(sigma^2 (X'X)^-1)) with sigma^2 from the residuals."""
    X, y = _design(races)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    dof = max(y.size - X.shape[1], 1)
    sigma2 = float(resid @ resid) / dof
    cov = sigma2 * np.linalg.inv(X.T @ X)
    return {name: float(np.sqrt(cov[k, k])) for k, name in enumerate(COLUMNS)}
