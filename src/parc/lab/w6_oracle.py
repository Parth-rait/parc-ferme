"""W6 one-stop analytic oracle: a restricted, closed-form case with no traffic and no safety car.

Lap model (deterministic, linear), lap i of N, one stop after lap x (2 <= x <= N-1):
  lap time_i = base + deg * age_i + fuel_slope * (N - i)
  age_i = i - 1 on the first set (i <= x); age_i = i - x - 1 on the second set (i > x)
  total = sum of lap times + pit_loss (once)

`total_time` is the definition (a sum over laps). `closed_form_total` and `analytic_optimum` are derived from it.
The fuel term sums to the same constant for every x, so it cannot move the optimum. Standard library only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class OneStopParams:
    laps: int
    base_first: float  # s, first set's base lap time (MODELLED toy value)
    base_second: float
    deg_first: float  # s per lap of tyre age on the first set
    deg_second: float
    fuel_slope: float  # s per remaining lap of fuel (same for every stop, so it cancels in the optimum)
    pit_loss: float  # s, added once


def _check_stop(p: OneStopParams, x: int) -> None:
    if not (2 <= x <= p.laps - 1):
        raise ValueError(f"stop lap {x} is outside 2..{p.laps - 1}")


def total_time(p: OneStopParams, x: int) -> float:
    """The lap-by-lap sum: the definition the closed form must reproduce."""
    _check_stop(p, x)
    total = p.pit_loss
    for i in range(1, p.laps + 1):
        if i <= x:
            lap = p.base_first + p.deg_first * (i - 1)
        else:
            lap = p.base_second + p.deg_second * (i - x - 1)
        total += lap + p.fuel_slope * (p.laps - i)
    return total


def closed_form_total(p: OneStopParams, x: int) -> float:
    """The same total in closed form, from the sums of 1..x and x+1..N."""
    _check_stop(p, x)
    n, m = p.laps, p.laps - x
    fuel = p.fuel_slope * n * (n - 1) / 2  # sum of (N - i) over all laps: independent of x
    first = x * p.base_first + p.deg_first * x * (x - 1) / 2
    second = m * p.base_second + p.deg_second * m * (m - 1) / 2
    return p.pit_loss + fuel + first + second


def _quadratic(p: OneStopParams) -> tuple[float, float]:
    """Coefficients (c1, c2) of T(x) - constant = c1 x + c2 x^2, from closed_form_total."""
    n = p.laps
    c2 = (p.deg_first + p.deg_second) / 2
    c1 = p.base_first - p.deg_first / 2 - p.base_second + p.deg_second / 2 * (1 - 2 * n)
    return c1, c2


def analytic_optimum(p: OneStopParams) -> tuple[float, int]:
    """(continuous minimiser, best integer stop lap in 2..N-1).

    With positive degradation T is convex in x, so the best integer is the better of the two integers around the
    continuous minimiser. With no degradation T is linear: the latest legal stop if the first set is faster, else the
    earliest. Ties go to the earlier stop, as a brute-force `min` over an increasing range does.
    """
    c1, c2 = _quadratic(p)
    lo, hi = 2, p.laps - 1
    if c2 > 0:
        x_star = -c1 / (2 * c2)
        candidates = {min(max(math.floor(x_star), lo), hi), min(max(math.ceil(x_star), lo), hi)}
        best = min(sorted(candidates), key=lambda x: closed_form_total(p, x))
        return x_star, best
    x_star = math.nan
    if c1 < 0:
        return x_star, hi
    return x_star, lo
