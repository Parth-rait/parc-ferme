"""Energy-store bookkeeping and a rule-limited MGU-K step."""

from __future__ import annotations

import math
from dataclasses import dataclass

from parc.lab.rules import RuleSet, ers_k_cap_kw


@dataclass(frozen=True)
class EnergyState:
    """Usable energy above the minimum SoC, in MJ."""

    energy_mj: float
    harvested_this_lap_mj: float = 0.0
    lap_number: int = 1


@dataclass(frozen=True)
class PowertrainStep:
    state: EnergyState
    deployed_kw: float
    harvested_kw: float
    energy_delta_mj: float
    clipped_deploy_kw: float
    clipped_harvest_kw: float


def step_powertrain(
    state: EnergyState,
    *,
    speed_kph: float,
    dt_s: float,
    requested_deploy_kw: float = 0.0,
    requested_harvest_kw: float = 0.0,
    overtake: bool = False,
    restricted_race_sector: bool = False,
    rules: RuleSet | None = None,
) -> PowertrainStep:
    """Advance the store by one interval, enforcing power and energy limits.

    Harvest and deployment are mutually exclusive over one integration step.
    Positive ``energy_delta_mj`` charges the store. kW × seconds / 1000 = MJ.
    """
    cfg = rules or RuleSet()
    if not all(
        math.isfinite(x)
        for x in (
            state.energy_mj,
            state.harvested_this_lap_mj,
            dt_s,
            requested_deploy_kw,
            requested_harvest_kw,
        )
    ):
        raise ValueError("powertrain state, timestep and requested powers must be finite")
    if dt_s <= 0:
        raise ValueError("dt_s must be positive")
    if min(requested_deploy_kw, requested_harvest_kw) < 0:
        raise ValueError("requested powers cannot be negative")
    if state.lap_number < 1:
        raise ValueError("lap_number must be positive")
    if requested_deploy_kw > 0 and requested_harvest_kw > 0:
        raise ValueError("deployment and harvest cannot be requested simultaneously")
    if not 0.0 <= state.energy_mj <= cfg.energy.usable_window_mj:
        raise ValueError("initial energy is outside the usable store window")
    if not 0.0 <= state.harvested_this_lap_mj <= cfg.energy.recharge_per_lap_mj + 1e-9:
        raise ValueError("harvested_this_lap_mj is outside the per-lap recharge allowance")

    cap = ers_k_cap_kw(
        speed_kph,
        overtake=overtake,
        restricted_race_sector=restricted_race_sector,
        rules=cfg,
    )
    max_power = cfg.ers.max_power_kw
    available_discharge_kw = state.energy_mj * 1000.0 / dt_s
    deployed = min(requested_deploy_kw, cap, max_power, available_discharge_kw)
    used_mj = deployed * dt_s / 1000.0

    room_mj = cfg.energy.usable_window_mj - state.energy_mj
    lap_room_mj = cfg.energy.recharge_per_lap_mj - state.harvested_this_lap_mj
    max_charge_kw = max(0.0, min(room_mj, lap_room_mj)) * 1000.0 / dt_s
    harvested = min(requested_harvest_kw, max_power, max_charge_kw)
    charged_mj = harvested * dt_s / 1000.0

    delta = charged_mj - used_mj
    next_energy = state.energy_mj + delta
    next_state = EnergyState(
        energy_mj=min(cfg.energy.usable_window_mj, max(0.0, next_energy)),
        harvested_this_lap_mj=state.harvested_this_lap_mj + charged_mj,
        lap_number=state.lap_number,
    )
    return PowertrainStep(
        state=next_state,
        deployed_kw=deployed,
        harvested_kw=harvested,
        energy_delta_mj=delta,
        clipped_deploy_kw=max(0.0, requested_deploy_kw - deployed),
        clipped_harvest_kw=max(0.0, requested_harvest_kw - harvested),
    )


def start_new_lap(state: EnergyState) -> EnergyState:
    """Reset the per-lap harvested-energy counter without changing SoC."""
    return EnergyState(
        energy_mj=state.energy_mj,
        harvested_this_lap_mj=0.0,
        lap_number=state.lap_number + 1,
    )
