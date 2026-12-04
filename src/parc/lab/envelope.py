"""Validated World-exported g-g-v envelope and interpolation utilities.

This is a Lab-side data contract, not another tyre or vehicle physics model.
The World remains the only source of transient tyre/suspension/aero physics.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(frozen=True)
class LongitudinalLimits:
    drive_mps2: float
    brake_mps2: float
    lateral_max_mps2: float


@dataclass(frozen=True)
class GGVEnvelope:
    speed_mps: np.ndarray
    lateral_fraction: np.ndarray
    lateral_max_mps2: np.ndarray
    drive_ax_mps2: np.ndarray
    brake_ax_mps2: np.ndarray
    source: str = "world"
    world_commit: str = "unknown"
    # "table": bilinear interpolation of the two surfaces. "ellipse2": drive and brake are the r = 0 column
    # (straight-line values) times sqrt(1 - r^2), evaluated exactly (the World's declared ASSUMED friction ellipse).
    combined_law: str = "table"

    def __post_init__(self) -> None:
        speed = np.array(self.speed_mps, dtype=float, copy=True)
        frac = np.array(self.lateral_fraction, dtype=float, copy=True)
        ay = np.array(self.lateral_max_mps2, dtype=float, copy=True)
        drive = np.array(self.drive_ax_mps2, dtype=float, copy=True)
        brake = np.array(self.brake_ax_mps2, dtype=float, copy=True)
        object.__setattr__(self, "speed_mps", speed)
        object.__setattr__(self, "lateral_fraction", frac)
        object.__setattr__(self, "lateral_max_mps2", ay)
        object.__setattr__(self, "drive_ax_mps2", drive)
        object.__setattr__(self, "brake_ax_mps2", brake)
        self.validate()
        # Frozen dataclasses do not make NumPy buffers immutable by themselves.
        for array in (speed, frac, ay, drive, brake):
            array.setflags(write=False)

    def validate(self) -> None:
        if self.combined_law not in ("table", "ellipse2"):
            raise ValueError("combined_law must be 'table' or 'ellipse2'")
        if self.speed_mps.ndim != 1 or len(self.speed_mps) < 2:
            raise ValueError("speed_mps must be a 1D axis with at least two values")
        if self.lateral_fraction.ndim != 1 or len(self.lateral_fraction) < 2:
            raise ValueError("lateral_fraction must be a 1D axis with at least two values")
        if not all(
            np.all(np.isfinite(a))
            for a in (
                self.speed_mps,
                self.lateral_fraction,
                self.lateral_max_mps2,
                self.drive_ax_mps2,
                self.brake_ax_mps2,
            )
        ):
            raise ValueError("all g-g-v axes and surfaces must be finite")
        if self.speed_mps[0] < 0:
            raise ValueError("speed_mps cannot contain negative speeds")
        if np.any(np.diff(self.speed_mps) <= 0):
            raise ValueError("speed_mps must be strictly increasing")
        if np.any(np.diff(self.lateral_fraction) <= 0):
            raise ValueError("lateral_fraction must be strictly increasing")
        if self.lateral_fraction[0] != 0 or self.lateral_fraction[-1] != 1:
            raise ValueError("lateral_fraction must span exactly [0, 1]")
        if self.lateral_max_mps2.shape != self.speed_mps.shape:
            raise ValueError("lateral_max_mps2 shape must match speed_mps")
        expected = (len(self.speed_mps), len(self.lateral_fraction))
        if self.drive_ax_mps2.shape != expected or self.brake_ax_mps2.shape != expected:
            raise ValueError(f"drive_ax_mps2 and brake_ax_mps2 must have shape {expected}")
        for arr, name in (
            (self.lateral_max_mps2, "lateral_max_mps2"),
            (self.drive_ax_mps2, "drive_ax_mps2"),
            (self.brake_ax_mps2, "brake_ax_mps2"),
        ):
            if not np.all(np.isfinite(arr)) or np.any(arr < 0):
                raise ValueError(f"{name} must contain finite non-negative values")
        if np.any(self.lateral_max_mps2 <= 0):
            raise ValueError("lateral_max_mps2 must be positive")
        if np.any(np.diff(self.drive_ax_mps2, axis=1) > 1e-8):
            raise ValueError("drive acceleration must not rise as lateral demand rises")
        if np.any(np.diff(self.brake_ax_mps2, axis=1) > 1e-8):
            raise ValueError("braking deceleration must not rise as lateral demand rises")

    @property
    def max_speed_mps(self) -> float:
        return float(self.speed_mps[-1])

    def lateral_limit(self, speed_mps: float) -> float:
        return float(np.interp(speed_mps, self.speed_mps, self.lateral_max_mps2))

    def longitudinal_limits(self, speed_mps: float, lateral_mps2: float) -> LongitudinalLimits:
        """Bilinearly interpolate the World envelope at speed and lateral demand."""
        if not np.isfinite(speed_mps) or not np.isfinite(lateral_mps2):
            raise ValueError("speed and lateral acceleration demand must be finite")
        if speed_mps < 0 or lateral_mps2 < 0:
            raise ValueError("speed and lateral acceleration demand must be non-negative")
        if speed_mps < self.speed_mps[0] or speed_mps > self.speed_mps[-1]:
            raise ValueError("speed is outside the exported g-g-v envelope")
        v = float(speed_mps)
        ay_max = self.lateral_limit(v)
        if lateral_mps2 > ay_max * (1.0 + 1e-8):
            raise ValueError("lateral demand exceeds the World g-g-v envelope")
        frac = min(1.0, lateral_mps2 / ay_max)
        if self.combined_law == "ellipse2":
            share = float(np.sqrt(max(0.0, 1.0 - frac * frac)))
            return LongitudinalLimits(
                drive_mps2=float(np.interp(v, self.speed_mps, self.drive_ax_mps2[:, 0])) * share,
                brake_mps2=float(np.interp(v, self.speed_mps, self.brake_ax_mps2[:, 0])) * share,
                lateral_max_mps2=ay_max,
            )
        drive_by_speed = np.array(
            [np.interp(frac, self.lateral_fraction, row) for row in self.drive_ax_mps2]
        )
        brake_by_speed = np.array(
            [np.interp(frac, self.lateral_fraction, row) for row in self.brake_ax_mps2]
        )
        return LongitudinalLimits(
            drive_mps2=float(np.interp(v, self.speed_mps, drive_by_speed)),
            brake_mps2=float(np.interp(v, self.speed_mps, brake_by_speed)),
            lateral_max_mps2=ay_max,
        )

    @classmethod
    def from_json(cls, path: str | Path) -> GGVEnvelope:
        raw: dict[str, Any] = json.loads(Path(path).read_text())
        return cls(
            speed_mps=np.asarray(raw["speed_mps"], dtype=float),
            lateral_fraction=np.asarray(raw["lateral_fraction"], dtype=float),
            lateral_max_mps2=np.asarray(raw["lateral_max_mps2"], dtype=float),
            drive_ax_mps2=np.asarray(raw["drive_ax_mps2"], dtype=float),
            brake_ax_mps2=np.asarray(raw["brake_ax_mps2"], dtype=float),
            source=raw.get("source", "unknown"),
            world_commit=raw.get("world_commit", "unknown"),
            combined_law=raw.get("combined_law", "table"),
        )
