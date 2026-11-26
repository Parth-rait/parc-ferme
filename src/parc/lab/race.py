"""Reduced race strategy evaluator, graded against World-generated scenarios.

This is the fast Lab search model. It is not the authoritative physical World
and does not yet model overtaking, contact, damage, full race-control logic or
red flags. Candidate plans are only accepted if the World can execute them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np

from parc.lab.pace import PaceModel

TrackState = Literal["green", "vsc", "sc"]


class IllegalStrategyError(ValueError):
    """A candidate plan breaks a sporting or inventory rule. Anything else is a defect, not a rejection."""


@dataclass(frozen=True)
class Stint:
    compound: str
    start_lap: int
    end_lap: int
    start_age_eq: float = 0.0  # green-lap-equivalent age of the set when this stint starts (D03)


@dataclass(frozen=True)
class Strategy:
    stints: tuple[Stint, ...]

    def validate(
        self,
        total_laps: int,
        *,
        inventory: dict[str, int] | None = None,
        maximum_sets: int,
        require_two_compounds: bool,
    ) -> None:
        if total_laps < 1 or maximum_sets < 1:
            raise IllegalStrategyError("total_laps and maximum_sets must be positive")
        if not self.stints:
            raise IllegalStrategyError("strategy must contain at least one stint")
        if self.stints[0].start_lap != 1 or self.stints[-1].end_lap != total_laps:
            raise IllegalStrategyError("stints must cover lap 1 through total_laps")
        for i, stint in enumerate(self.stints):
            if not stint.compound.strip():
                raise IllegalStrategyError("stint compound cannot be blank")
            if stint.start_lap < 1 or stint.end_lap < stint.start_lap:
                raise IllegalStrategyError("invalid stint lap bounds")
            if not math.isfinite(stint.start_age_eq) or stint.start_age_eq < 0:
                raise IllegalStrategyError("stint start age must be finite and non-negative")
            if i and self.stints[i - 1].end_lap + 1 != stint.start_lap:
                raise IllegalStrategyError("stints must be contiguous and non-overlapping")
        if len(self.stints) > maximum_sets:
            raise IllegalStrategyError("strategy exceeds the configured dry-set maximum")
        if require_two_compounds and len({s.compound for s in self.stints}) < 2:
            raise IllegalStrategyError("dry-race strategy must use at least two compounds")
        if inventory is not None:
            if any(count < 0 for count in inventory.values()):
                raise IllegalStrategyError("inventory counts cannot be negative")
            counts: dict[str, int] = {}
            for stint in self.stints:
                counts[stint.compound] = counts.get(stint.compound, 0) + 1
            for compound, used in counts.items():
                if used > inventory.get(compound, 0):
                    raise IllegalStrategyError(
                        f"insufficient allocated sets of {compound}: need {used}"
                    )

    def stint_for_lap(self, lap: int) -> tuple[int, Stint]:
        for index, stint in enumerate(self.stints):
            if stint.start_lap <= lap <= stint.end_lap:
                return index, stint
        raise IndexError(f"lap {lap} is not covered by this strategy")


@dataclass(frozen=True)
class RaceScenario:
    states: tuple[TrackState, ...]
    lap_noise_s: tuple[float, ...]

    def validate(self, total_laps: int) -> None:
        if len(self.states) != total_laps or len(self.lap_noise_s) != total_laps:
            raise ValueError("scenario arrays must have one entry per race lap")
        if any(s not in {"green", "vsc", "sc"} for s in self.states):
            raise ValueError("unsupported race-control state")
        if not all(math.isfinite(x) for x in self.lap_noise_s):
            raise ValueError("scenario lap noise must be finite")


@dataclass(frozen=True)
class Neutralisation:
    """How often safety cars start and how long they last: assumptions, loaded from config."""

    p_sc_start_per_green_lap: float
    p_vsc_start_per_green_lap: float
    mean_sc_laps: float
    mean_vsc_laps: float


@dataclass(frozen=True)
class RaceParameters:
    total_laps: int
    pit_loss_green_s: float
    pit_loss_vsc_multiplier: float
    pit_loss_sc_multiplier: float
    vsc_lap_time_multiplier: float
    sc_lap_time_multiplier: float
    tyre_age_weight_vsc: float
    tyre_age_weight_sc: float
    fuel_weight_vsc: float
    fuel_weight_sc: float
    maximum_dry_sets: int
    require_two_dry_compounds: bool

    def __post_init__(self) -> None:
        values = (
            self.pit_loss_green_s,
            self.pit_loss_vsc_multiplier,
            self.pit_loss_sc_multiplier,
            self.vsc_lap_time_multiplier,
            self.sc_lap_time_multiplier,
            self.tyre_age_weight_vsc,
            self.tyre_age_weight_sc,
            self.fuel_weight_vsc,
            self.fuel_weight_sc,
        )
        if not all(math.isfinite(x) for x in values):
            raise ValueError("race parameters must be finite")
        if self.total_laps < 2 or self.pit_loss_green_s < 0:
            raise ValueError("race distance and pit loss are invalid")
        if (
            min(
                self.pit_loss_vsc_multiplier,
                self.pit_loss_sc_multiplier,
                self.vsc_lap_time_multiplier,
                self.sc_lap_time_multiplier,
            )
            <= 0
        ):
            raise ValueError("race multipliers must be positive")
        if self.vsc_lap_time_multiplier < 1 or self.sc_lap_time_multiplier < 1:
            raise ValueError("neutralisation lap-time multipliers cannot be below one")
        weights = (
            self.tyre_age_weight_vsc,
            self.tyre_age_weight_sc,
            self.fuel_weight_vsc,
            self.fuel_weight_sc,
        )
        if any(not 0 <= weight <= 1 for weight in weights):
            raise ValueError("neutralisation age/fuel weights must lie in [0, 1]")


def sample_scenario(
    total_laps: int,
    *,
    p_sc_start_per_green_lap: float,
    p_vsc_start_per_green_lap: float,
    mean_sc_laps: float,
    mean_vsc_laps: float,
    lap_noise_sd_s: float = 0.0,
    rng: np.random.Generator,
) -> RaceScenario:
    """Sample separate SC/VSC starts and durations for a reproducible seed."""
    if total_laps < 2:
        raise ValueError("total_laps must be at least two")
    probabilities = (p_sc_start_per_green_lap, p_vsc_start_per_green_lap)
    if not all(math.isfinite(p) for p in probabilities):
        raise ValueError("neutralisation probabilities must be finite")
    if not 0 <= p_sc_start_per_green_lap <= 1 or not 0 <= p_vsc_start_per_green_lap <= 1:
        raise ValueError("neutralisation probabilities must lie in [0, 1]")
    if p_sc_start_per_green_lap + p_vsc_start_per_green_lap > 1:
        raise ValueError("SC and VSC start probabilities cannot sum above one")
    if not all(math.isfinite(x) for x in (mean_sc_laps, mean_vsc_laps, lap_noise_sd_s)):
        raise ValueError("neutralisation durations and noise must be finite")
    if mean_sc_laps < 1 or mean_vsc_laps < 1 or lap_noise_sd_s < 0:
        raise ValueError("durations must be >= 1 and noise standard deviation non-negative")

    states: list[TrackState] = []
    remaining = 0
    active: TrackState = "green"
    for _ in range(total_laps):
        if remaining > 0:
            states.append(active)
            remaining -= 1
            continue
        draw = rng.random()
        if draw < p_sc_start_per_green_lap:
            active = "sc"
            remaining = max(0, int(rng.geometric(1.0 / mean_sc_laps)) - 1)
            states.append("sc")
        elif draw < p_sc_start_per_green_lap + p_vsc_start_per_green_lap:
            active = "vsc"
            remaining = max(0, int(rng.geometric(1.0 / mean_vsc_laps)) - 1)
            states.append("vsc")
        else:
            active = "green"
            states.append("green")
    noise = rng.normal(0.0, lap_noise_sd_s, size=total_laps)
    return RaceScenario(tuple(states), tuple(float(x) for x in noise))


def evaluate_strategy(
    strategy: Strategy,
    pace: PaceModel,
    parameters: RaceParameters,
    scenario: RaceScenario,
    *,
    inventory: dict[str, int] | None = None,
) -> float:
    """Return total race time for one candidate under one fixed scenario."""
    total = parameters.total_laps
    strategy.validate(
        total,
        maximum_sets=parameters.maximum_dry_sets,
        require_two_compounds=parameters.require_two_dry_compounds,
        inventory=inventory,
    )
    scenario.validate(total)

    fastest_possible_green = min(
        pace.predict_green_lap(name, tyre_age_eq=0.0, fuel_left_eq=0.0) for name in pace.compounds
    )
    age_eq = strategy.stints[0].start_age_eq
    fuel_left_eq = float(total - 1)
    elapsed = 0.0
    previous_stint_index = 0

    for lap in range(1, total + 1):
        stint_index, stint = strategy.stint_for_lap(lap)
        state = scenario.states[lap - 1]
        if stint_index != previous_stint_index:
            # The stop is made at the end of the previous lap, so that lap's state sets its cost.
            stop_state = scenario.states[lap - 2]
            pit_multiplier = {
                "green": 1.0,
                "vsc": parameters.pit_loss_vsc_multiplier,
                "sc": parameters.pit_loss_sc_multiplier,
            }[stop_state]
            elapsed += parameters.pit_loss_green_s * pit_multiplier
            age_eq = stint.start_age_eq
            previous_stint_index = stint_index

        green_lap = pace.predict_green_lap(
            stint.compound,
            tyre_age_eq=age_eq,
            fuel_left_eq=max(0.0, fuel_left_eq),
        )
        if state == "vsc":
            lap_time = max(green_lap, fastest_possible_green * parameters.vsc_lap_time_multiplier)
            age_weight = parameters.tyre_age_weight_vsc
            fuel_weight = parameters.fuel_weight_vsc
        elif state == "sc":
            lap_time = max(green_lap, fastest_possible_green * parameters.sc_lap_time_multiplier)
            age_weight = parameters.tyre_age_weight_sc
            fuel_weight = parameters.fuel_weight_sc
        else:
            lap_time = green_lap
            age_weight = 1.0
            fuel_weight = 1.0
        realised_lap_time = lap_time + scenario.lap_noise_s[lap - 1]
        if not math.isfinite(realised_lap_time) or realised_lap_time <= 0:
            raise ValueError("scenario noise produced a non-positive or non-finite lap time")
        elapsed += realised_lap_time
        age_eq += age_weight
        fuel_left_eq = max(0.0, fuel_left_eq - fuel_weight)

    return elapsed


@dataclass(frozen=True)
class StrategyScore:
    strategy: Strategy
    mean_time_s: float
    std_time_s: float
    p05_time_s: float
    p95_time_s: float
    standard_error_s: float
    scenario_count: int


def score_strategy(
    strategy: Strategy,
    pace: PaceModel,
    parameters: RaceParameters,
    scenarios: list[RaceScenario],
    *,
    inventory: dict[str, int] | None = None,
) -> StrategyScore:
    times = np.array(
        [evaluate_strategy(strategy, pace, parameters, s, inventory=inventory) for s in scenarios]
    )
    if len(times) == 0:
        raise ValueError("at least one scenario is required")
    sd = float(np.std(times, ddof=1)) if len(times) > 1 else 0.0
    return StrategyScore(
        strategy=strategy,
        mean_time_s=float(np.mean(times)),
        std_time_s=sd,
        p05_time_s=float(np.quantile(times, 0.05)),
        p95_time_s=float(np.quantile(times, 0.95)),
        standard_error_s=sd / np.sqrt(len(times)),
        scenario_count=len(times),
    )


@dataclass(frozen=True)
class StrategyComparison:
    """Paired comparison where negative delta means strategy A is faster."""

    mean_delta_a_minus_b_s: float
    standard_deviation_s: float
    standard_error_s: float
    probability_a_faster: float
    scenario_count: int


def compare_strategies_paired(
    strategy_a: Strategy,
    strategy_b: Strategy,
    pace: PaceModel,
    parameters: RaceParameters,
    scenarios: list[RaceScenario],
    *,
    inventory: dict[str, int] | None = None,
) -> StrategyComparison:
    """Compare two plans on identical race scenarios (common random numbers)."""
    if len(scenarios) < 2:
        raise ValueError("at least two shared scenarios are required for paired uncertainty")
    deltas = np.asarray(
        [
            evaluate_strategy(strategy_a, pace, parameters, scenario, inventory=inventory)
            - evaluate_strategy(strategy_b, pace, parameters, scenario, inventory=inventory)
            for scenario in scenarios
        ],
        dtype=float,
    )
    sd = float(np.std(deltas, ddof=1))
    return StrategyComparison(
        mean_delta_a_minus_b_s=float(np.mean(deltas)),
        standard_deviation_s=sd,
        standard_error_s=sd / math.sqrt(len(deltas)),
        probability_a_faster=float(np.mean(deltas < 0.0)),
        scenario_count=len(deltas),
    )


def search_one_stop(
    pace: PaceModel,
    parameters: RaceParameters,
    *,
    compounds: tuple[str, ...],
    neutralisation: Neutralisation,
    min_stint_laps: int = 3,
    scenarios: int = 128,
    seed: int = 20261125,
    inventory: dict[str, int] | None = None,
) -> list[StrategyScore]:
    """Enumerate one-stop plans using common random numbers across candidates."""
    if scenarios < 2:
        raise ValueError("at least two Monte Carlo scenarios are required")
    if min_stint_laps < 1 or parameters.total_laps < 2 * min_stint_laps:
        raise ValueError("min_stint_laps leaves no legal one-stop window")
    if len(set(compounds)) != len(compounds):
        raise ValueError("compound list must not contain duplicates")
    unknown = set(compounds) - set(pace.compounds)
    if unknown:
        raise ValueError(f"unknown compounds in search: {sorted(unknown)}")
    rng = np.random.default_rng(seed)
    common_scenarios = [
        sample_scenario(
            parameters.total_laps,
            p_sc_start_per_green_lap=neutralisation.p_sc_start_per_green_lap,
            p_vsc_start_per_green_lap=neutralisation.p_vsc_start_per_green_lap,
            mean_sc_laps=neutralisation.mean_sc_laps,
            mean_vsc_laps=neutralisation.mean_vsc_laps,
            rng=rng,
        )
        for _ in range(scenarios)
    ]
    candidates: list[StrategyScore] = []
    lo = min_stint_laps
    hi = parameters.total_laps - min_stint_laps
    for stop_lap in range(lo, hi + 1):
        for first in compounds:
            for second in compounds:
                strategy = Strategy(
                    (
                        Stint(first, 1, stop_lap),
                        Stint(second, stop_lap + 1, parameters.total_laps),
                    )
                )
                try:
                    strategy.validate(
                        parameters.total_laps,
                        maximum_sets=parameters.maximum_dry_sets,
                        require_two_compounds=parameters.require_two_dry_compounds,
                        inventory=inventory,
                    )
                except IllegalStrategyError:
                    continue  # a rejected plan; any other error is a defect and must surface
                candidates.append(
                    score_strategy(
                        strategy, pace, parameters, common_scenarios, inventory=inventory
                    )
                )
    if not candidates:
        raise ValueError("no legal one-stop strategy exists with the supplied compounds/inventory")
    return sorted(candidates, key=lambda item: item.mean_time_s)
