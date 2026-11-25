"""Quasi-steady-state lap solver on the World's exported g-g-v envelope.

The solver optimises speed on a supplied racing line. It does not model tyre,
suspension or aero states; those are exported by the World in the envelope.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from parc.lab.envelope import GGVEnvelope


@dataclass(frozen=True)
class TrackLine:
    ds_m: np.ndarray
    curvature_inv_m: np.ndarray
    speed_limit_mps: np.ndarray | None = None
    name: str = "unnamed"

    def __post_init__(self) -> None:
        ds = np.asarray(self.ds_m, dtype=float)
        curvature = np.asarray(self.curvature_inv_m, dtype=float)
        speed_limit = (
            None if self.speed_limit_mps is None else np.asarray(self.speed_limit_mps, dtype=float)
        )
        object.__setattr__(self, "ds_m", ds)
        object.__setattr__(self, "curvature_inv_m", curvature)
        object.__setattr__(self, "speed_limit_mps", speed_limit)
        if ds.ndim != 1 or len(ds) < 3 or curvature.shape != ds.shape:
            raise ValueError("ds_m and curvature_inv_m must be matching 1D arrays of length >= 3")
        if not np.all(np.isfinite(ds)) or np.any(ds <= 0):
            raise ValueError("all segment lengths must be finite and positive")
        if not np.all(np.isfinite(curvature)):
            raise ValueError("curvature must be finite")
        if speed_limit is not None:
            if (
                speed_limit.shape != ds.shape
                or not np.all(np.isfinite(speed_limit))
                or np.any(speed_limit <= 0)
            ):
                raise ValueError(
                    "speed_limit_mps must be finite, positive and match the track arrays"
                )

    @property
    def length_m(self) -> float:
        return float(np.sum(self.ds_m))


@dataclass(frozen=True)
class QSSResult:
    lap_time_s: float
    speed_mps: np.ndarray
    lateral_accel_mps2: np.ndarray
    iterations: int
    converged: bool
    track_length_m: float
    max_lateral_utilisation: float


def _corner_speed_cap(kappa: float, envelope: GGVEnvelope, extra_cap: float) -> float:
    if abs(kappa) < 1e-12:
        return min(envelope.max_speed_mps, extra_cap)

    lo = 0.0
    hi = min(envelope.max_speed_mps, extra_cap)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        ay_required = abs(kappa) * mid * mid
        if ay_required <= envelope.lateral_limit(mid):
            lo = mid
        else:
            hi = mid
    return lo


def _drive_limit(v: float, kappa: float, envelope: GGVEnvelope) -> float:
    ay = abs(kappa) * v * v
    return envelope.longitudinal_limits(v, ay).drive_mps2


def _brake_limit(v: float, kappa: float, envelope: GGVEnvelope) -> float:
    ay = abs(kappa) * v * v
    return envelope.longitudinal_limits(v, ay).brake_mps2


def _forward_cap(
    start_speed: float,
    current_end_speed: float,
    ds: float,
    k_start: float,
    k_end: float,
    envelope: GGVEnvelope,
) -> float:
    """Largest end speed satisfying the trapezoidal drive-envelope step."""
    upper = float(current_end_speed)
    if upper <= start_speed:
        return upper
    a_start = _drive_limit(start_speed, k_start, envelope)

    def feasible(candidate: float) -> bool:
        a_end = _drive_limit(candidate, k_end, envelope)
        return candidate**2 - start_speed**2 <= ds * (a_start + a_end) + 1e-10

    if feasible(upper):
        return upper
    low, high = start_speed, upper
    for _ in range(45):
        mid = 0.5 * (low + high)
        if feasible(mid):
            low = mid
        else:
            high = mid
    return low


def _backward_cap(
    end_speed: float,
    current_start_speed: float,
    ds: float,
    k_start: float,
    k_end: float,
    envelope: GGVEnvelope,
) -> float:
    """Largest start speed satisfying the trapezoidal braking-envelope step."""
    upper = float(current_start_speed)
    if upper <= end_speed:
        return upper
    b_end = _brake_limit(end_speed, k_end, envelope)

    def feasible(candidate: float) -> bool:
        b_start = _brake_limit(candidate, k_start, envelope)
        return candidate**2 - end_speed**2 <= ds * (b_start + b_end) + 1e-10

    if feasible(upper):
        return upper
    low, high = end_speed, upper
    for _ in range(45):
        mid = 0.5 * (low + high)
        if feasible(mid):
            low = mid
        else:
            high = mid
    return low


def solve_qss(
    track: TrackLine,
    envelope: GGVEnvelope,
    *,
    tolerance_mps: float = 1e-7,
    max_iterations: int = 500,
) -> QSSResult:
    """Solve a closed-lap speed profile with implicit Heun forward/backward passes.

    State is ``w = v²`` and ``dw/ds = 2 a_x``. Each segment uses the
    trapezoidal endpoint acceleration rule
    ``w[j] - w[i] <= ds * (a_i + a_j)``. A bisection corrector solves the
    endpoint speed because the exported acceleration surface depends on both
    speed and lateral demand. This avoids an explicit-predictor overshoot into
    a corner and makes the solution share its segment constraints with the
    direct minimum-time OCP.

    The time integral ``2 ds / (v_i + v_(i+1))`` is exact for the segment's
    constant average longitudinal acceleration.
    """
    if tolerance_mps <= 0 or max_iterations < 1:
        raise ValueError("positive tolerance and max_iterations are required")

    n = len(track.ds_m)
    extra = (
        np.full(n, envelope.max_speed_mps)
        if track.speed_limit_mps is None
        else np.minimum(track.speed_limit_mps, envelope.max_speed_mps)
    )
    corner_cap = np.array(
        [
            _corner_speed_cap(k, envelope, cap)
            for k, cap in zip(track.curvature_inv_m, extra, strict=True)
        ],
        dtype=float,
    )
    speed = corner_cap.copy()

    converged = False
    for iteration in range(1, max_iterations + 1):  # noqa: B007 (reported after the loop)
        before = speed.copy()

        # Forward acceleration pass; the final segment wraps to the start line.
        for i in range(n):
            j = (i + 1) % n
            speed[j] = min(
                speed[j],
                _forward_cap(
                    float(speed[i]),
                    float(corner_cap[j]),
                    float(track.ds_m[i]),
                    float(track.curvature_inv_m[i]),
                    float(track.curvature_inv_m[j]),
                    envelope,
                ),
            )

        # Backward braking pass uses the same endpoint-averaged envelope.
        for i in range(n - 1, -1, -1):
            j = (i + 1) % n
            speed[i] = min(
                speed[i],
                _backward_cap(
                    float(speed[j]),
                    float(corner_cap[i]),
                    float(track.ds_m[i]),
                    float(track.curvature_inv_m[i]),
                    float(track.curvature_inv_m[j]),
                    envelope,
                ),
            )

        if float(np.max(np.abs(before - speed))) <= tolerance_mps:
            converged = True
            break

    next_speed = np.roll(speed, -1)
    denom = speed + next_speed
    if np.any(denom <= 1e-10):
        raise RuntimeError("QSS solution contains a zero-speed segment")
    lap_time = float(np.sum(2.0 * track.ds_m / denom))
    lateral = np.abs(track.curvature_inv_m) * speed**2
    ay_max = np.array([envelope.lateral_limit(float(v)) for v in speed])
    utilisation = lateral / ay_max
    return QSSResult(
        lap_time_s=lap_time,
        speed_mps=speed,
        lateral_accel_mps2=lateral,
        iterations=iteration,
        converged=converged,
        track_length_m=track.length_m,
        max_lateral_utilisation=float(np.max(utilisation)),
    )
