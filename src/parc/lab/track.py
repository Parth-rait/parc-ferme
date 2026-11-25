"""Track geometry contracts for the Lab's Frenet-coordinate line optimiser."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from parc.lab.qss import TrackLine


@dataclass(frozen=True)
class TrackCorridor:
    """Closed 2D centreline plus left/right usable widths in metres.

    ``ds_m[i]`` is centreline arc length from node i to node i+1. Curvature is
    signed (positive left) at each node. Widths are measured along the local
    centreline normal; they are not a substitute for a polygon/collision mesh.
    """

    ds_m: np.ndarray
    curvature_inv_m: np.ndarray
    left_width_m: np.ndarray
    right_width_m: np.ndarray
    speed_limit_mps: np.ndarray | None = None
    name: str = "unnamed corridor"

    def __post_init__(self) -> None:
        ds = np.array(self.ds_m, dtype=float, copy=True)
        curvature = np.array(self.curvature_inv_m, dtype=float, copy=True)
        left = np.array(self.left_width_m, dtype=float, copy=True)
        right = np.array(self.right_width_m, dtype=float, copy=True)
        speed_limit = (
            None
            if self.speed_limit_mps is None
            else np.array(self.speed_limit_mps, dtype=float, copy=True)
        )
        object.__setattr__(self, "ds_m", ds)
        object.__setattr__(self, "curvature_inv_m", curvature)
        object.__setattr__(self, "left_width_m", left)
        object.__setattr__(self, "right_width_m", right)
        object.__setattr__(self, "speed_limit_mps", speed_limit)
        self.validate()
        for array in (ds, curvature, left, right):
            array.setflags(write=False)
        if speed_limit is not None:
            speed_limit.setflags(write=False)

    def validate(self) -> None:
        n = len(self.ds_m)
        arrays = (self.ds_m, self.curvature_inv_m, self.left_width_m, self.right_width_m)
        if n < 8 or any(array.ndim != 1 or len(array) != n for array in arrays):
            raise ValueError("track corridor arrays must be matching 1D arrays with >= 8 nodes")
        if not all(np.all(np.isfinite(array)) for array in arrays):
            raise ValueError("track corridor geometry must be finite")
        if np.any(self.ds_m <= 0):
            raise ValueError("centreline segment lengths must be positive")
        if np.any(self.left_width_m <= 0) or np.any(self.right_width_m <= 0):
            raise ValueError("left and right track widths must be positive")
        if self.speed_limit_mps is not None:
            if (
                self.speed_limit_mps.shape != self.ds_m.shape
                or not np.all(np.isfinite(self.speed_limit_mps))
                or np.any(self.speed_limit_mps <= 0)
            ):
                raise ValueError("speed limits must be finite, positive and match the corridor")

    @property
    def length_m(self) -> float:
        return float(np.sum(self.ds_m))

    def centreline(self) -> TrackLine:
        """Return the corridor centreline in the fixed-line solver contract."""
        return TrackLine(
            ds_m=self.ds_m,
            curvature_inv_m=self.curvature_inv_m,
            speed_limit_mps=self.speed_limit_mps,
            name=f"{self.name} centreline",
        )
