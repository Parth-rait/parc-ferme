"""Sequential energy stage of an ideal-driver plan (line and speed first, then the deployment schedule).

Why sequential: the World's exported drive authority already contains the ERS in its RAC mode and has no ICE/ERS
split, so putting ERS-K power inside the line OCP would invent that split (owner decision, W5_GAP.json). This stage
therefore takes the solved speed profile, derives how many seconds an extra MJ buys in each acceleration zone from
quasi-steady perturbations (a sensitivity probe, labelled ASSUMED), and calls the existing deployment OCP.

D44: only a qualifying lap may end with less energy than it started with. Every other style is charge-sustaining
(or must end above its start), and a request that ends lower is refused, never clipped.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from parc.lab.energy_ocp import DeploymentSchedule, solve_deployment_ocp
from parc.lab.envelope import GGVEnvelope
from parc.lab.powertrain import DEPLOY_ROUND_TRIP, HARVEST_ROUND_TRIP
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.rules import RuleSet
from parc.lab.styles import DrivingStyle

_TOL_MJ = 1e-6


class EnergyPolicyError(ValueError):
    """The requested end-of-lap energy breaks the style's rule (D44)."""


@dataclass(frozen=True)
class EnergyPlan:
    style_name: str
    schedule: DeploymentSchedule
    initial_energy_mj: float
    terminal_energy_mj: float
    harvest_mj: np.ndarray
    benefit_s_per_mj: np.ndarray
    label: str = "ASSUMED sensitivity surrogate; MODELLED schedule; not an energy-aware lap time"


def segment_times(speed_mps: np.ndarray, ds_m: np.ndarray) -> np.ndarray:
    return 2.0 * ds_m / (speed_mps + np.roll(speed_mps, -1))


def harvest_from_speed(
    speed_mps: np.ndarray, ds_m: np.ndarray, *, mass_kg: float, rules: RuleSet
) -> np.ndarray:
    """Store-side harvest per segment (MJ) from the kinetic energy shed in each braking segment.

    Kinetic energy only (drag and rolling are ignored, so this is a lower bound), times the World's harvest round
    trip, scaled down so the lap total never exceeds the rule's recharge per lap. ``mass_kg`` is the caller's
    explicit (MODELLED, from the g-g-v context) vehicle mass; there is no default.
    """
    if mass_kg <= 0:
        raise ValueError("mass_kg must be positive")
    v = np.asarray(speed_mps, dtype=float)
    shed = np.maximum(0.5 * mass_kg * (v**2 - np.roll(v, -1) ** 2), 0.0) * HARVEST_ROUND_TRIP / 1e6
    total = float(np.sum(shed))
    cap = rules.energy.recharge_per_lap_mj
    return shed if total <= cap else shed * (cap / total)


def acceleration_zones(speed_mps: np.ndarray, ds_m: np.ndarray, *, threshold_mps2: float = 0.3):
    """Contiguous runs of segments where the car is accelerating (a_x above the threshold)."""
    accel = (np.roll(speed_mps, -1) ** 2 - speed_mps**2) / (2.0 * ds_m)
    mask = accel > threshold_mps2
    zones: list[np.ndarray] = []
    i, n = 0, len(mask)
    start = int(np.argmin(mask)) if not mask.all() else 0  # begin at a non-accelerating segment
    for k in range(n):
        idx = (start + k) % n
        if mask[idx]:
            if zones and zones[-1][-1] == (idx - 1) % n and k > 0:
                zones[-1] = np.append(zones[-1], idx)
            else:
                zones.append(np.array([idx]))
    del i
    return zones


def deployment_benefits(
    track: TrackLine,
    envelope: GGVEnvelope,
    *,
    mass_kg: float,
    probe_mps2: float = 0.2,
) -> tuple[np.ndarray, list[np.ndarray], float]:
    """Seconds saved per MJ spent, per acceleration zone, from QSS perturbations (ASSUMED surrogate).

    An extra drive acceleration ``probe_mps2`` over one zone costs ``mass * probe * zone_length / round_trip``
    of store energy; the lap-time change of the QSS with that bonus is the benefit. Zones are probed one at a
    time on the same line. Returns (benefit per segment, zones, baseline lap time).
    """
    base = solve_qss(track, envelope)
    zones = acceleration_zones(base.speed_mps, track.ds_m)
    benefit = np.zeros(len(track.ds_m))
    for zone in zones:
        bonus = np.zeros(len(track.ds_m))
        bonus[zone] = probe_mps2
        # the node after the zone's last segment is not boosted: bonus acts on the segment's start node
        faster = solve_qss(track, envelope, drive_bonus_mps2=bonus).lap_time_s
        energy_mj = mass_kg * probe_mps2 * float(np.sum(track.ds_m[zone])) / DEPLOY_ROUND_TRIP / 1e6
        benefit[zone] = max(base.lap_time_s - faster, 0.0) / energy_mj
    return benefit, zones, base.lap_time_s


def plan_energy(
    style: DrivingStyle,
    *,
    speed_mps: np.ndarray,
    ds_m: np.ndarray,
    benefit_s_per_mj: np.ndarray,
    initial_energy_mj: float,
    harvest_mj: np.ndarray,
    rules: RuleSet,
    terminal_energy_mj: float | None = None,
    restricted_race_sector: np.ndarray | None = None,
) -> EnergyPlan:
    """Deployment schedule for ``style`` on a solved speed profile, under the D44 end-of-lap rule."""
    v = np.asarray(speed_mps, dtype=float)
    ds = np.asarray(ds_m, dtype=float)
    window = rules.energy.usable_window_mj
    if style.energy_end == "free_floor":
        terminal = 0.0 if terminal_energy_mj is None else float(terminal_energy_mj)
    elif style.energy_end == "charge_sustaining":
        terminal = initial_energy_mj if terminal_energy_mj is None else float(terminal_energy_mj)
        if terminal < initial_energy_mj - _TOL_MJ:
            raise EnergyPolicyError(
                f"D44: a {style.name} lap must be charge-sustaining; only a qualifying lap may end below "
                f"its start ({terminal:.3f} < {initial_energy_mj:.3f} MJ)"
            )
    else:  # margin
        floor = min(initial_energy_mj + style.energy_margin_mj, window)
        terminal = floor if terminal_energy_mj is None else float(terminal_energy_mj)
        if terminal < floor - _TOL_MJ:
            raise EnergyPolicyError(
                f"D44: a {style.name} lap must end at least {style.energy_margin_mj:.3f} MJ above its start"
            )
    s0 = np.concatenate([[0.0], np.cumsum(ds)[:-1]])
    overtake = np.zeros(len(v), dtype=bool)
    for a, b in style.overtake_zones_s_m:
        overtake |= (s0 >= a) & (s0 <= b)
    dt = segment_times(v, ds)
    speed_kph = 0.5 * (v + np.roll(v, -1)) * 3.6
    schedule = solve_deployment_ocp(
        speed_kph=speed_kph,
        dt_s=dt,
        benefit_s_per_mj=np.asarray(benefit_s_per_mj, dtype=float),
        initial_energy_mj=initial_energy_mj,
        harvest_mj=harvest_mj,
        overtake=overtake,
        restricted_race_sector=restricted_race_sector,
        terminal_energy_mj=terminal,
        rules=rules,
    )
    return EnergyPlan(
        style_name=style.name,
        schedule=schedule,
        initial_energy_mj=initial_energy_mj,
        terminal_energy_mj=terminal,
        harvest_mj=np.asarray(harvest_mj, dtype=float),
        benefit_s_per_mj=np.asarray(benefit_s_per_mj, dtype=float),
    )
