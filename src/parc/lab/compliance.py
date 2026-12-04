"""One envelope-compliance checker for every Lab solver (QSS, fixed-line OCP, free-trajectory OCP).

Definition of "no violation" (the discretisation's own rule, D31 study `envelope_compliance`):
  * lateral: q_i = |kappa_i| v_i^2 / ay_max(v_i) <= 1 at every node;
  * longitudinal: with w = v^2, the segment-average acceleration a_i = (w_(i+1) - w_i) / (2 ds_i) must lie
    inside [-brake_avg, drive_avg], where drive_avg and brake_avg are the means of the combined-slip g-g-v limits
    at the two end nodes of the segment (each evaluated at that node's own speed and lateral demand).
It is a check of the supplied envelope only; it says nothing about the World car.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from parc.lab.envelope import GGVEnvelope


@dataclass(frozen=True)
class ComplianceReport:
    max_lateral_utilisation: float
    max_longitudinal_excess_mps2: float
    lateral_tolerance: float = 1e-6
    longitudinal_tolerance_mps2: float = 1e-4

    @property
    def ok(self) -> bool:
        return (
            self.max_lateral_utilisation <= 1.0 + self.lateral_tolerance
            and self.max_longitudinal_excess_mps2 <= self.longitudinal_tolerance_mps2
        )


def check_compliance(
    envelope: GGVEnvelope,
    *,
    curvature_inv_m: np.ndarray,
    path_ds_m: np.ndarray,
    speed_mps: np.ndarray,
    grip_cap: float = 1.0,
    lateral_tolerance: float = 1e-6,
    longitudinal_tolerance_mps2: float = 1e-4,
) -> ComplianceReport:
    """Check a closed speed profile against the envelope.

    ``grip_cap`` (0 < cap <= 1) is a style's tyre-saving fraction: lateral utilisation must stay under it and
    the longitudinal limits are scaled by it. At 1.0 this is the plain envelope check.
    """
    kappa = np.abs(np.asarray(curvature_inv_m, dtype=float))
    ds = np.asarray(path_ds_m, dtype=float)
    v = np.asarray(speed_mps, dtype=float)
    n = len(v)
    if not (len(kappa) == len(ds) == n) or n < 3:
        raise ValueError("curvature, segment length and speed must be matching arrays of length >= 3")
    if not 0 < grip_cap <= 1:
        raise ValueError("grip_cap must lie in (0, 1]")
    if np.any(v < envelope.speed_mps[0] - 1e-9) or np.any(v > envelope.max_speed_mps + 1e-9):
        # Outside the exported speed range the envelope says nothing: that is a violation, not a skip.
        return ComplianceReport(
            float("inf"), float("inf"), lateral_tolerance, longitudinal_tolerance_mps2
        )
    ay_max = np.array([envelope.lateral_limit(float(x)) for x in v])
    lateral = kappa * v**2
    utilisation = lateral / ay_max / grip_cap
    drive = np.empty(n)
    brake = np.empty(n)
    for i in range(n):
        lim = envelope.longitudinal_limits(float(v[i]), float(min(lateral[i], ay_max[i])))
        drive[i], brake[i] = lim.drive_mps2, lim.brake_mps2
    w = v**2
    accel = (np.roll(w, -1) - w) / (2.0 * ds)
    drive_avg = 0.5 * (drive + np.roll(drive, -1)) * grip_cap
    brake_avg = 0.5 * (brake + np.roll(brake, -1)) * grip_cap
    excess = np.maximum(accel - drive_avg, -accel - brake_avg)
    return ComplianceReport(
        float(np.max(utilisation)),
        float(max(np.max(excess), 0.0)),
        lateral_tolerance,
        longitudinal_tolerance_mps2,
    )
