"""Store-side energy ledger replay for the World-Lab conventions fixture (LLD 5.5, 15.3; D42).

A separate module rather than a change to `powertrain.py`: that module keeps its energy in MJ above a minimum
state of charge under the rule set, while this one reproduces the World's own bookkeeping (J, store side, with the
MGU-K efficiencies) so a World number and a Lab number can be compared only when they measure the same thing.
Every physical value is a parameter; there are no defaults.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class LedgerStep:
    """State after one step. Counters are store-side and are reported before any reset that follows the step."""

    applied_shaft_power_w: float
    energy_j: float
    lap_deploy_j: float
    lap_harvest_j: float
    spilled_harvest_j: float


def replay_ledger(
    shaft_power_w: Sequence[float],
    *,
    dt_s: float,
    store_start_j: float,
    store_max_j: float,
    deploy_efficiency: float,
    harvest_efficiency: float,
    deploy_cap_per_lap_j: float,
    extra_deploy_j: float,
    reset_counters_after: Iterable[int],
) -> list[LedgerStep]:
    """Replay signed shaft power samples (W; + deploy, - harvest) through the store.

    Deploy takes `P dt / eta_d` from the store; if that would pass the per-lap allowance (plus `extra_deploy_j`) or
    the energy in the store, the power is scaled down so it does not. Harvest adds `|P| dt eta_h`, the store is
    clamped to `store_max_j`, the counter adds the full amount and the part that did not fit is `spilled_harvest_j`.
    The per-lap harvest cap is not enforced here (the World decides it before the step). Counters reset to zero
    after each step index in `reset_counters_after`; the store never resets.
    """
    resets = set(reset_counters_after)
    energy = store_start_j
    lap_deploy = 0.0
    lap_harvest = 0.0
    out: list[LedgerStep] = []
    for k, power in enumerate(shaft_power_w):
        applied = power
        spilled = 0.0
        if power > 0:
            room = min(deploy_cap_per_lap_j + extra_deploy_j - lap_deploy, energy)
            want = power / deploy_efficiency * dt_s
            if want > room:
                applied = power * (max(0.0, room) / want)
            e = applied / deploy_efficiency * dt_s
            energy = max(0.0, energy - e)
            lap_deploy += e
        elif power < 0:
            e = -power * harvest_efficiency * dt_s
            new = energy + e
            if new > store_max_j:
                spilled = new - store_max_j
                new = store_max_j
            energy = new
            lap_harvest += e
        out.append(LedgerStep(applied, energy, lap_deploy, lap_harvest, spilled))
        if k in resets:
            lap_deploy = 0.0
            lap_harvest = 0.0
    return out


def replay_bus_ledger(
    shaft_power_w: Sequence[float],
    *,
    dt_s: float,
    store_start_j: float,
    store_max_j: float,
    motor_deploy_efficiency: float,
    store_deploy_efficiency: float,
    motor_harvest_efficiency: float,
    store_harvest_efficiency: float,
    deploy_allowance_per_lap_j: float,
    reset_counters_after: Iterable[int],
) -> list[LedgerStep]:
    """Replay signed shaft power through the DC-bus ledger (conventions 0.2, `energy_counting_point: dc_bus`).

    Shaft power P (W; + deploy, - harvest) makes a DC-bus power `P / motor_deploy` on deploy and `|P| * motor_harvest`
    on harvest. The counters add bus energy (C5.2.10). The store changes by bus energy over `store_deploy` on deploy
    and by bus energy times `store_harvest` on harvest, clamped to `[0, store_max_j]`. A deploy that would pass
    the per-lap allowance (counted at the bus) or take more than the store holds is scaled down; the harvest counter
    counts the whole bus energy offered and the part the store cannot take is `spilled_harvest_j` (store energy).
    The product of the two efficiencies of each direction is the World's physical round trip; this function uses the
    split as given and knows nothing else. Counters reset after each index in `reset_counters_after`; the store never."""
    resets = set(reset_counters_after)
    energy = store_start_j
    lap_deploy = 0.0
    lap_harvest = 0.0
    out: list[LedgerStep] = []
    for k, power in enumerate(shaft_power_w):
        applied = power
        spilled = 0.0
        if power > 0:
            room = min(deploy_allowance_per_lap_j - lap_deploy, energy * store_deploy_efficiency)
            want = power / motor_deploy_efficiency * dt_s
            if want > room:
                applied = power * (max(0.0, room) / want)
            bus_j = applied / motor_deploy_efficiency * dt_s
            energy = max(0.0, energy - bus_j / store_deploy_efficiency)
            lap_deploy += bus_j
        elif power < 0:
            bus_j = -power * motor_harvest_efficiency * dt_s
            new = energy + bus_j * store_harvest_efficiency
            if new > store_max_j:
                spilled = new - store_max_j
                new = store_max_j
            energy = new
            lap_harvest += bus_j
        out.append(LedgerStep(applied, energy, lap_deploy, lap_harvest, spilled))
        if k in resets:
            lap_deploy = 0.0
            lap_harvest = 0.0
    return out
