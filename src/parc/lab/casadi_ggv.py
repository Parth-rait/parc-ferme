"""CasADi interpolants of a `GGVEnvelope`, shared by the fixed-line and free-trajectory OCPs.

``kind="linear"`` is the piecewise-linear table the QSS uses (kinks at every knot, which IPOPT dislikes).
``kind="bspline"`` is a smooth cubic fit through the same knots for the NLP only; the post-solve checks always
use the piecewise-linear table, so a smooth-fit overshoot cannot hide a violation.
"""

from __future__ import annotations

import uuid

from parc.lab.envelope import GGVEnvelope


def make_interpolants(envelope: GGVEnvelope, kind: str = "linear"):
    import casadi as ca

    if kind not in ("linear", "bspline"):
        raise ValueError("interpolation kind must be 'linear' or 'bspline'")
    token = uuid.uuid4().hex
    ay = ca.interpolant(
        f"pf_ay_{token}", kind, [envelope.speed_mps.tolist()], envelope.lateral_max_mps2.tolist()
    )
    grid = [envelope.speed_mps.tolist(), envelope.lateral_fraction.tolist()]
    drive = ca.interpolant(
        f"pf_drive_{token}", kind, grid, envelope.drive_ax_mps2.flatten(order="F").tolist()
    )
    brake = ca.interpolant(
        f"pf_brake_{token}", kind, grid, envelope.brake_ax_mps2.flatten(order="F").tolist()
    )
    return ay, drive, brake
