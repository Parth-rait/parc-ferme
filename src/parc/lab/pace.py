"""Reduced race-pace model and analytic one-stop oracle from the project maths."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CompoundPace:
    offset_s: float
    wear_linear_s_per_lap: float
    wear_quadratic_s_per_lap2: float = 0.0

    def __post_init__(self) -> None:
        values = (self.offset_s, self.wear_linear_s_per_lap, self.wear_quadratic_s_per_lap2)
        if not all(math.isfinite(v) for v in values):
            raise ValueError("compound pace parameters must be finite")
        if self.wear_linear_s_per_lap < 0 or self.wear_quadratic_s_per_lap2 < 0:
            raise ValueError("degradation coefficients must be non-negative")


@dataclass(frozen=True)
class PaceModel:
    base_lap_s: float
    fuel_s_per_lap: float
    compounds: dict[str, CompoundPace]
    driver_id: str = "MODEL_DRIVER"

    def __post_init__(self) -> None:
        if not math.isfinite(self.base_lap_s) or self.base_lap_s <= 0:
            raise ValueError("base_lap_s must be finite and positive")
        if not math.isfinite(self.fuel_s_per_lap) or self.fuel_s_per_lap < 0:
            raise ValueError("fuel_s_per_lap must be finite and non-negative")
        if not self.compounds:
            raise ValueError("at least one compound pace definition is required")
        if any(not name.strip() for name in self.compounds):
            raise ValueError("compound identifiers cannot be blank")

    def predict_green_lap(
        self,
        compound: str,
        *,
        tyre_age_eq: float,
        fuel_left_eq: float,
    ) -> float:
        if compound not in self.compounds:
            raise KeyError(f"unknown compound: {compound}")
        if tyre_age_eq < 0 or fuel_left_eq < 0:
            raise ValueError("equivalent tyre age and fuel remaining cannot be negative")
        c = self.compounds[compound]
        return (
            self.base_lap_s
            + c.offset_s
            + c.wear_linear_s_per_lap * tyre_age_eq
            + c.wear_quadratic_s_per_lap2 * tyre_age_eq**2
            + self.fuel_s_per_lap * fuel_left_eq
        )


def one_stop_optimum_lap(
    *,
    wear_first: float,
    wear_second: float,
    total_laps: int,
    offset_second_minus_first_s: float,
    first_set_starting_age: float = 0.0,
) -> float:
    """Closed-form stop-lap optimum for the linear-wear two-stint toy problem.

    This is an analytic oracle only. Track position, traffic, neutralisations,
    compound inventory and non-linear wear are handled by the race evaluator.
    """
    if wear_first <= 0 or wear_second <= 0 or total_laps < 2:
        raise ValueError("positive wear rates and at least two laps are required")
    return (
        wear_second * total_laps
        + offset_second_minus_first_s
        + (wear_first - wear_second) * (0.5 - first_set_starting_age)
    ) / (wear_first + wear_second)


def one_stop_regret_s(
    *,
    wear_first: float,
    wear_second: float,
    stop_lap_error: float,
) -> float:
    """Quadratic loss away from the one-stop optimum in the linear-wear model."""
    if wear_first < 0 or wear_second < 0:
        raise ValueError("wear rates cannot be negative")
    return 0.5 * (wear_first + wear_second) * stop_lap_error**2
