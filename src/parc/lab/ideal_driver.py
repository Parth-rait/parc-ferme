"""Fixed-line minimum-time optimal control on the World's g-g-v envelope.

This module optimises longitudinal speed/control on a supplied racing line.
It does not optimise lateral path geometry and does not recreate the World car.
The free-trajectory extension needs track boundaries/geometry and is a later W5
step; the World remains the authority for tyre, suspension and transient effects.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import numpy as np

from parc.lab.casadi_ggv import make_interpolants
from parc.lab.envelope import GGVEnvelope
from parc.lab.qss import TrackLine, solve_qss


@dataclass(frozen=True)
class FixedLineDriverResult:
    lap_time_s: float
    speed_mps: np.ndarray
    longitudinal_accel_mps2: np.ndarray
    lateral_accel_mps2: np.ndarray
    max_lateral_utilisation: float
    dynamics_residual_max_m2ps2: float
    solver_status: str
    iterations: int


def solve_fixed_line_min_time_ocp(
    track: TrackLine,
    envelope: GGVEnvelope,
    *,
    tolerance: float = 1e-8,
    max_iterations: int = 1000,
) -> FixedLineDriverResult:
    """Minimise lap time on a fixed line by direct transcription.

    The states are squared speed ``w_i = v_i**2``. A constant longitudinal
    acceleration ``a_i`` is applied over segment ``i``:

        w_(i+1) - w_i = 2 * a_i * ds_i.

    The objective uses the exact constant-acceleration segment time
    ``2 ds / (v_i + v_(i+1))``. At both segment ends, lateral demand must fit
    within the exported World envelope and combined longitudinal/lateral
    demand must fit the interpolated g-g-v surface.

    IPOPT returns a local solution. The World must replay it before it can be
    called an ideal-driver lap or sent to a race strategy.
    """
    try:
        import casadi as ca
    except ImportError as exc:  # pragma: no cover - depends on optional package
        raise RuntimeError("install the 'optim' extra to use CasADi/IPOPT") from exc

    if tolerance <= 0 or max_iterations < 1:
        raise ValueError("tolerance and max_iterations must be positive")
    n = len(track.ds_m)
    if n < 3:
        raise ValueError("a closed track requires at least three segments")
    if envelope.combined_law == "ellipse2":
        return _solve_ellipse(track, envelope, tolerance, max_iterations)

    # A QSS solution is a physically feasible initial guess for the same
    # envelope and track, and generally places IPOPT near a useful basin.
    qss = solve_qss(track, envelope)
    if not qss.converged:
        raise RuntimeError("QSS initialiser did not converge; OCP was not started")
    w0 = np.maximum((0.995 * qss.speed_mps) ** 2, 1e-4)
    next_w0 = np.roll(w0, -1)
    accel0 = (next_w0 - w0) / (2.0 * track.ds_m)

    token = uuid.uuid4().hex
    ay_interp, drive_interp, brake_interp = make_interpolants(envelope, "linear")

    w = ca.MX.sym("squared_speed", n)
    ax = ca.MX.sym("longitudinal_acceleration", n)
    constraints: list[ca.MX] = []
    lower_constraints: list[float] = []
    upper_constraints: list[float] = []
    segment_times: list[ca.MX] = []

    for i in range(n):
        j = (i + 1) % n
        ds = float(track.ds_m[i])
        k_i = abs(float(track.curvature_inv_m[i]))
        k_j = abs(float(track.curvature_inv_m[j]))
        v_i = ca.sqrt(w[i])
        v_j = ca.sqrt(w[j])
        ay_i_max = ay_interp(v_i)
        ay_j_max = ay_interp(v_j)
        q_i = k_i * w[i] / ay_i_max
        q_j = k_j * w[j] / ay_j_max

        # State transition equality.
        constraints.append(w[j] - w[i] - 2.0 * ax[i] * ds)
        lower_constraints.append(0.0)
        upper_constraints.append(0.0)

        # The line's lateral acceleration must be feasible at both ends.
        for q in (q_i, q_j):
            constraints.append(q - 1.0)
            lower_constraints.append(-np.inf)
            upper_constraints.append(0.0)

        # Heun's QSS update integrates the endpoint accelerations with a
        # trapezoidal average. The direct transcription therefore bounds its
        # segment-average control by that same averaged endpoint envelope.
        drive_i = drive_interp(ca.vertcat(v_i, q_i))
        drive_j = drive_interp(ca.vertcat(v_j, q_j))
        brake_i = brake_interp(ca.vertcat(v_i, q_i))
        brake_j = brake_interp(ca.vertcat(v_j, q_j))
        drive_average = 0.5 * (drive_i + drive_j)
        brake_average = 0.5 * (brake_i + brake_j)
        for residual in (ax[i] - drive_average, -ax[i] - brake_average):
            constraints.append(residual)
            lower_constraints.append(-np.inf)
            upper_constraints.append(0.0)

        segment_times.append(2.0 * ds / (v_i + v_j))

    objective = ca.sum1(ca.vertcat(*segment_times))
    decision = ca.vertcat(w, ax)
    nlp = {"x": decision, "f": objective, "g": ca.vertcat(*constraints)}
    solver = ca.nlpsol(
        f"pf_ideal_driver_{token}",
        "ipopt",
        nlp,
        {
            "ipopt.print_level": 0,
            "ipopt.sb": "yes",
            "ipopt.max_iter": int(max_iterations),
            "ipopt.tol": float(tolerance),
            "ipopt.acceptable_tol": max(float(tolerance) * 10.0, 1e-7),
            "print_time": False,
        },
    )

    max_speed_sq = envelope.max_speed_mps**2
    max_accel = 2.0 * max(
        float(np.max(envelope.drive_ax_mps2)),
        float(np.max(envelope.brake_ax_mps2)),
        1.0,
    )
    x0 = np.concatenate([w0, accel0])
    lbx = np.concatenate([np.full(n, 1e-4), np.full(n, -max_accel)])
    ubx = np.concatenate([np.full(n, max_speed_sq), np.full(n, max_accel)])
    solution = solver(
        x0=x0,
        lbx=lbx,
        ubx=ubx,
        lbg=np.asarray(lower_constraints),
        ubg=np.asarray(upper_constraints),
    )
    stats = solver.stats()
    if not stats.get("success", False):
        raise RuntimeError(f"IPOPT did not converge: {stats.get('return_status', 'unknown')}")

    solved = np.asarray(solution["x"], dtype=float).reshape(-1)
    speed = np.sqrt(np.maximum(solved[:n], 0.0))
    accel = solved[n:]
    next_speed = np.roll(speed, -1)
    lap_time = float(np.sum(2.0 * track.ds_m / (speed + next_speed)))
    lateral = np.abs(track.curvature_inv_m) * speed**2
    lateral_limit = np.asarray([envelope.lateral_limit(float(v)) for v in speed])
    lateral_util = lateral / lateral_limit
    residual = np.roll(speed**2, -1) - speed**2 - 2.0 * accel * track.ds_m
    residual_max = float(np.max(np.abs(residual)))
    if residual_max > max(1e-5, tolerance * 1000):
        raise RuntimeError(f"OCP state-transition residual too large: {residual_max:g}")
    if float(np.max(lateral_util)) > 1.0 + 1e-6:
        raise RuntimeError("OCP returned a line speed outside the lateral g-g-v envelope")

    result = FixedLineDriverResult(
        lap_time_s=lap_time,
        speed_mps=speed,
        longitudinal_accel_mps2=accel,
        lateral_accel_mps2=lateral,
        max_lateral_utilisation=float(np.max(lateral_util)),
        dynamics_residual_max_m2ps2=residual_max,
        solver_status=str(stats.get("return_status", "unknown")),
        iterations=int(stats.get("iter_count", 0)),
    )
    return result



def _solve_ellipse(
    track: TrackLine, envelope: GGVEnvelope, tolerance: float, max_iterations: int
) -> FixedLineDriverResult:
    """Fixed-line OCP for the straight-line + friction-ellipse envelope, in a smooth form.

    An auxiliary node variable ``r_i = sqrt(1 - q_i^2)`` (the share of straight-line authority left at lateral
    utilisation ``q_i``) carries the ellipse as the equality ``q_i^2 + r_i^2 = 1`` with ``r_i >= 0``; this implies
    ``q_i <= 1`` and avoids the square root's infinite slope at q = 1 and the kinks of a 2-D table, on which
    IPOPT stalls. Segment limits use the end-node average, as the QSS does.
    """
    import casadi as ca

    n = len(track.ds_m)
    qss = solve_qss(track, envelope)
    if not qss.converged:
        raise RuntimeError("QSS initialiser did not converge; OCP was not started")
    token = uuid.uuid4().hex
    knots = envelope.speed_mps.tolist()
    ay_f = ca.interpolant(f"pf_ay_{token}", "linear", [knots], envelope.lateral_max_mps2.tolist())
    d_f = ca.interpolant(f"pf_d_{token}", "linear", [knots], envelope.drive_ax_mps2[:, 0].tolist())
    b_f = ca.interpolant(f"pf_b_{token}", "linear", [knots], envelope.brake_ax_mps2[:, 0].tolist())
    w_scale = envelope.max_speed_mps**2
    a_scale = 2.0 * max(float(np.max(envelope.drive_ax_mps2)), float(np.max(envelope.brake_ax_mps2)), 1.0)
    t_scale = max(track.length_m / max(envelope.max_speed_mps, 1.0), 1.0)
    ws, as_, rs = ca.MX.sym("w", n), ca.MX.sym("a", n), ca.MX.sym("r", n)
    w, a = ws * w_scale, as_ * a_scale
    v = [ca.sqrt(w[i]) for i in range(n)]
    kappa = np.abs(track.curvature_inv_m)
    g: list = []
    lo: list[float] = []
    hi: list[float] = []
    times = []
    for i in range(n):
        q = float(kappa[i]) * w[i] / ay_f(v[i])
        g.append(q**2 + rs[i] ** 2 - 1.0)
        lo.append(0.0)
        hi.append(0.0)
    for i in range(n):
        j = (i + 1) % n
        ds = float(track.ds_m[i])
        g.append((w[j] - w[i] - 2.0 * a[i] * ds) / w_scale)
        lo.append(0.0)
        hi.append(0.0)
        drive = 0.5 * (d_f(v[i]) * rs[i] + d_f(v[j]) * rs[j])
        brake = 0.5 * (b_f(v[i]) * rs[i] + b_f(v[j]) * rs[j])
        for res in ((a[i] - drive) / a_scale, (-a[i] - brake) / a_scale):
            g.append(res)
            lo.append(-np.inf)
            hi.append(0.0)
        times.append(2.0 * ds / (v[i] + v[j]))
    nlp = {"x": ca.vertcat(ws, as_, rs), "f": ca.sum1(ca.vertcat(*times)) / t_scale, "g": ca.vertcat(*g)}
    solver = ca.nlpsol(
        f"pf_ideal_driver_ellipse_{token}",
        "ipopt",
        nlp,
        {
            "ipopt.print_level": 0,
            "ipopt.sb": "yes",
            "ipopt.max_iter": int(max_iterations),
            "ipopt.tol": float(tolerance),
            "ipopt.acceptable_tol": max(float(tolerance) * 10.0, 1e-7),
            "print_time": False,
        },
    )
    w0 = np.maximum((0.995 * qss.speed_mps) ** 2, envelope.speed_mps[0] ** 2)
    ay0 = np.array([envelope.lateral_limit(float(x)) for x in np.sqrt(w0)])
    q0 = np.minimum(kappa * w0 / ay0, 1.0)
    r0 = np.sqrt(np.maximum(1.0 - q0**2, 0.0))
    a0 = (np.roll(w0, -1) - w0) / (2.0 * track.ds_m)
    solution = solver(
        x0=np.concatenate([w0 / w_scale, a0 / a_scale, r0]),
        lbx=np.concatenate(
            [np.full(n, max(1e-4, envelope.speed_mps[0] ** 2) / w_scale), np.full(n, -1.0), np.zeros(n)]
        ),
        ubx=np.ones(3 * n),
        lbg=np.asarray(lo),
        ubg=np.asarray(hi),
    )
    stats = solver.stats()
    if not stats.get("success", False):
        raise RuntimeError(f"IPOPT did not converge: {stats.get('return_status', 'unknown')}")
    x = np.asarray(solution["x"], dtype=float).reshape(-1)
    speed = np.sqrt(np.maximum(x[:n] * w_scale, 0.0))
    accel = x[n : 2 * n] * a_scale
    next_speed = np.roll(speed, -1)
    lap_time = float(np.sum(2.0 * track.ds_m / (speed + next_speed)))
    lateral = kappa * speed**2
    util = lateral / np.array([envelope.lateral_limit(float(u)) for u in speed])
    residual = float(np.max(np.abs(np.roll(speed**2, -1) - speed**2 - 2.0 * accel * track.ds_m)))
    if residual > max(1e-5, tolerance * 1000):
        raise RuntimeError(f"OCP state-transition residual too large: {residual:g}")
    if float(np.max(util)) > 1.0 + 1e-6:
        raise RuntimeError("OCP returned a line speed outside the lateral g-g-v envelope")
    return FixedLineDriverResult(
        lap_time_s=lap_time,
        speed_mps=speed,
        longitudinal_accel_mps2=accel,
        lateral_accel_mps2=lateral,
        max_lateral_utilisation=float(np.max(util)),
        dynamics_residual_max_m2ps2=residual,
        solver_status=str(stats.get("return_status", "unknown")),
        iterations=int(stats.get("iter_count", 0)),
    )
