"""Driving styles as objectives and constraints, never as lap-time offsets (D14).

Each style changes what the optimiser is asked to do:
  * `grip_cap` (0 < cap <= 1) is a CONSTRAINT: lateral utilisation and the longitudinal authority used stay under
    that share of the World g-g-v envelope (tyre saving uses part of the grip);
  * `tyre_weight` is an OBJECTIVE term: lap time plus weight * mean(q^2) over the lap, q the lateral utilisation
    (a dimensionless stand-in for sliding work: ASSUMED, not a tyre model);
  * `lateral_bands` are CONSTRAINTS on the line in named stretches of track (defend takes the inside line);
  * `energy_end` is a CONSTRAINT on the store at the end of the lap (D44): only qualifying may end below where it
    started. Race pace, tyre saving, energy saving, attack and defend are charge-sustaining; energy saving must end
    above its start by `energy_margin_mj`; attack may use the Overtake ERS-K curve in `overtake_zones` but still
    ends where it began.
All numbers here are ASSUMED (no source), to be frozen or replaced by the owner. Nothing here adds seconds to a lap.
"""

from __future__ import annotations

from dataclasses import dataclass, field

STYLE_NAMES = ("qualifying", "race_pace", "tyre_saving", "energy_saving", "attack", "defend")
# LLD 4.5 names the objective differently; this is the mapping (flagged to the owner).
LLD_OBJECTIVE = {
    "qualifying": "minimum_lap_time",
    "race_pace": "minimum_stint_time",
    "tyre_saving": "tyre_saving",
    "energy_saving": "energy_saving",
    "attack": "attack",
    "defend": "defend",
}


@dataclass(frozen=True)
class LateralBand:
    """Keep the Lab-frame lateral offset (positive left) within [min_offset_m, max_offset_m] for s in [s0, s1]."""

    s_start_m: float
    s_end_m: float
    min_offset_m: float
    max_offset_m: float

    def __post_init__(self) -> None:
        if not self.s_start_m < self.s_end_m or not self.min_offset_m <= self.max_offset_m:
            raise ValueError("a lateral band needs s_start < s_end and min_offset <= max_offset")


@dataclass(frozen=True)
class DrivingStyle:
    name: str
    grip_cap: float = 1.0
    tyre_weight: float = 0.0
    lateral_bands: tuple[LateralBand, ...] = field(default_factory=tuple)
    energy_end: str = "charge_sustaining"  # "free_floor" (qualifying only) | "charge_sustaining" | "margin"
    energy_margin_mj: float = 0.0
    overtake_zones_s_m: tuple[tuple[float, float], ...] = field(default_factory=tuple)
    label: str = "ASSUMED"

    def __post_init__(self) -> None:
        if self.name not in STYLE_NAMES:
            raise ValueError(f"unknown style {self.name!r}")
        if not 0 < self.grip_cap <= 1 or self.tyre_weight < 0 or self.energy_margin_mj < 0:
            raise ValueError("grip_cap must be in (0, 1]; weights and margins non-negative")
        if self.energy_end not in ("free_floor", "charge_sustaining", "margin"):
            raise ValueError("unknown energy_end rule")
        if self.energy_end == "free_floor" and self.name != "qualifying":
            raise ValueError("D44: only a qualifying lap may end with less energy than it started with")

    @property
    def lld_objective(self) -> str:
        return LLD_OBJECTIVE[self.name]


def make_style(name: str, **overrides) -> DrivingStyle:
    """The six styles with ASSUMED default numbers; ``overrides`` replace fields (e.g. lateral_bands)."""
    base: dict[str, dict] = {
        "qualifying": dict(grip_cap=1.0, tyre_weight=0.0, energy_end="free_floor"),
        "race_pace": dict(grip_cap=1.0, tyre_weight=0.02, energy_end="charge_sustaining"),
        "tyre_saving": dict(grip_cap=0.93, tyre_weight=0.05, energy_end="charge_sustaining"),
        "energy_saving": dict(
            grip_cap=1.0, tyre_weight=0.02, energy_end="margin", energy_margin_mj=0.3
        ),
        "attack": dict(grip_cap=1.0, tyre_weight=0.0, energy_end="charge_sustaining"),
        "defend": dict(grip_cap=1.0, tyre_weight=0.02, energy_end="charge_sustaining"),
    }
    if name not in base:
        raise ValueError(f"unknown style {name!r}")
    return DrivingStyle(name=name, **{**base[name], **overrides})
