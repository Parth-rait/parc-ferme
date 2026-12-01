"""Energy-store bookkeeping and a rule-limited MGU-K step."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from parc.lab.rules import RuleSet, ers_k_cap_kw

DEPLOY_ROUND_TRIP = 0.95  # the World's physical store-to-shaft round trip, deploy
HARVEST_ROUND_TRIP = 0.92  # shaft-to-store, harvest
_PRODUCT_TOL = 1e-12


@dataclass(frozen=True)
class ErsSplit:
    """Motor and battery efficiencies of each direction, for the DC-bus ledger (conventions 0.2).

    The DC bus sits between the MGU-K and the battery. The World's round trips stay as they are: the products
    `motor_deploy * store_deploy` = 0.95 and `motor_harvest * store_harvest` = 0.92 hold to 1e-12. How a total splits
    between motor and battery is the owner's ASSUMED equal split (config/rules/2026/assumptions.yaml), never tuned."""

    motor_deploy: float
    store_deploy: float
    motor_harvest: float
    store_harvest: float
    check_products: bool = True

    def __post_init__(self) -> None:
        for name in ("motor_deploy", "store_deploy", "motor_harvest", "store_harvest"):
            v = getattr(self, name)
            if not (isinstance(v, int | float) and math.isfinite(v) and 0.0 < v <= 1.0):
                raise ValueError(f"efficiency {name} must be in (0, 1], got {v!r}")
        if self.check_products:
            if abs(self.motor_deploy * self.store_deploy - DEPLOY_ROUND_TRIP) > _PRODUCT_TOL:
                raise ValueError(f"deploy round trip is not {DEPLOY_ROUND_TRIP} to {_PRODUCT_TOL}")
            if abs(self.motor_harvest * self.store_harvest - HARVEST_ROUND_TRIP) > _PRODUCT_TOL:
                raise ValueError(
                    f"harvest round trip is not {HARVEST_ROUND_TRIP} to {_PRODUCT_TOL}"
                )

    @classmethod
    def from_assumptions(cls, owner_assumptions: Mapping[str, Mapping[str, Any]]) -> ErsSplit:
        """Read ASSUMED_ERS_SPLIT_DEPLOY / _HARVEST (RuleSet.owner_assumptions); a missing entry is refused."""
        vals: dict[str, Mapping[str, Any]] = {}
        for rid in ("ASSUMED_ERS_SPLIT_DEPLOY", "ASSUMED_ERS_SPLIT_HARVEST"):
            if rid not in owner_assumptions:
                raise ValueError(f"owner assumption {rid} is not loaded")
            vals[rid] = owner_assumptions[rid]["value"]
        d, h = vals["ASSUMED_ERS_SPLIT_DEPLOY"], vals["ASSUMED_ERS_SPLIT_HARVEST"]
        return cls(
            float(d["motor_efficiency"]),
            float(d["store_efficiency"]),
            float(h["motor_efficiency"]),
            float(h["store_efficiency"]),
        )


@dataclass(frozen=True)
class BusStoreStep:
    energy_mj: float
    bus_deploy_mj: float  # energy delivered at the DC bus (counts against the per-lap allowance)
    bus_harvest_mj: float  # energy offered at the DC bus (counts for C5.2.10, also the part the store cannot take)
    spilled_mj: float  # store-side energy the full store could not take


def dc_bus_store_step(
    energy_mj: float,
    *,
    bus_deploy_kw: float,
    bus_harvest_kw: float,
    dt_s: float,
    split: ErsSplit,
    store_max_mj: float = 4.0,
    deploy_room_mj: float = math.inf,
) -> BusStoreStep:
    """E[k+1] = E[k] + storeHarvest * P_bus_harvest * dt - P_bus_deploy * dt / storeDeploy, within [0, store_max].

    A deploy is scaled down to what the store holds (bus energy at most `energy * store_deploy`) and to
    `deploy_room_mj` of bus energy; harvest beyond the full store is spilled (store side)."""
    if dt_s <= 0:
        raise ValueError("dt_s must be positive")
    if min(bus_deploy_kw, bus_harvest_kw) < 0:
        raise ValueError("bus powers cannot be negative")
    want = bus_deploy_kw * dt_s / 1000.0
    bus_deploy = min(want, energy_mj * split.store_deploy, max(0.0, deploy_room_mj))
    bus_harvest = bus_harvest_kw * dt_s / 1000.0
    energy = max(0.0, energy_mj - bus_deploy / split.store_deploy)
    new = energy + bus_harvest * split.store_harvest
    spilled = max(0.0, new - store_max_mj)
    return BusStoreStep(min(new, store_max_mj), bus_deploy, bus_harvest, spilled)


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
    split: ErsSplit | None = None,
    rules: RuleSet,
) -> PowertrainStep:
    """Advance the store by one interval, enforcing power and energy limits.

    Harvest and deployment are mutually exclusive over one integration step.
    Positive ``energy_delta_mj`` charges the store. kW × seconds / 1000 = MJ.

    Without `split` the powers are store-side and lossless (the original path, unchanged). With an `ErsSplit` the
    requested and returned powers are DC-bus powers (the quantities the rules limit), the store changes by
    storeHarvest * bus harvest - bus deploy / storeDeploy, and the per-lap recharge counter adds bus energy.
    """
    cfg = rules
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
    deploy_eff = 1.0 if split is None else split.store_deploy
    harvest_eff = 1.0 if split is None else split.store_harvest
    available_discharge_kw = state.energy_mj * deploy_eff * 1000.0 / dt_s
    deployed = min(requested_deploy_kw, cap, max_power, available_discharge_kw)
    used_mj = deployed * dt_s / 1000.0

    room_mj = cfg.energy.usable_window_mj - state.energy_mj
    lap_room_mj = cfg.energy.recharge_per_lap_mj - state.harvested_this_lap_mj
    max_charge_kw = max(0.0, min(room_mj / harvest_eff, lap_room_mj)) * 1000.0 / dt_s
    harvested = min(requested_harvest_kw, max_power, max_charge_kw)
    charged_mj = harvested * dt_s / 1000.0  # at the bus when a split is given

    delta = charged_mj * harvest_eff - used_mj / deploy_eff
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
