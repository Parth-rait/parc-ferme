"""2D free-trajectory minimum-time OCP in Frenet coordinates.

The World supplies track centreline curvature, corridor widths and a g-g-v
surface. The Lab varies only the 2D reference path and longitudinal speed; it
does not create another tyre, suspension or aerodynamic model.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import numpy as np

from parc.lab.envelope import GGVEnvelope
from parc.lab.qss import solve_qss
from parc.lab.styles import DrivingStyle
from parc.lab.track import TrackCorridor


@dataclass(frozen=True)
class FreeTrajectoryResult:
    lap_time_s: float
    lateral_offset_m: np.ndarray
    speed_mps: np.ndarray
    path_curvature_inv_m: np.ndarray
    path_segment_length_m: np.ndarray
    longitudinal_accel_mps2: np.ndarray
    max_lateral_utilisation: float
    minimum_frenet_scale: float
    dynamics_residual_max_m2ps2: float
    solver_status: str
    iterations: int
    style_name: str = "qualifying"
    grip_cap: float = 1.0


def solve_free_trajectory_min_time(
    track: TrackCorridor,
    envelope: GGVEnvelope,
    *,
    boundary_margin_m: float = 0.25,
    car_half_width_m: float = 0.0,
    style: DrivingStyle | None = None,
    initial_offsets_m: np.ndarray | None = None,
    minimum_frenet_scale: float = 0.20,
    initial_speed_fraction: float = 0.995,
    line_smoothing_weight: float = 1e-4,
    curvature_rate_weight: float = 0.0,
    tolerance: float = 1e-7,
    max_iterations: int = 1500,
) -> FreeTrajectoryResult:
    """Jointly optimise lateral offset and speed for a closed 2D circuit.

    Let the centreline be arc-length parameterised by ``s`` with curvature
    ``kappa(s)``. The path is offset by ``n(s)`` along its left normal. With
    ``A = 1 - kappa*n`` and derivatives with respect to centreline distance:

        dl/ds = sqrt(A^2 + n'^2)
        kappa_path = [kappa*A^2 + A*n'' + kappa'*n*n' + 2*kappa*n'^2]
                      / (A^2 + n'^2)^(3/2)

    The optimiser enforces track-width bounds, a positive Frenet scale, the
    World's lateral and combined-slip g-g-v limits, and periodic lap closure.
    Longitudinal motion uses ``w_(i+1)-w_i=2*a_i*dl_i``. Segment time is
    ``2*dl_i/(sqrt(w_i)+sqrt(w_(i+1)))``.

    This is a local 2D solution on a supplied geometry. It does not include
    banking, elevation, wind, kerbs, runoff, obstacles or transient driver lag.
    Those belong to the World/track model and must enter its exported geometry
    and envelope before using this as an event-level ideal line.

    ``car_half_width_m`` is added to ``boundary_margin_m`` so the car's side, not only its centre, stays inside
    the corridor (ASSUMED value chosen by the caller). ``style`` adds constraints and objective terms (styles.py).
    ``initial_offsets_m`` is a starting guess for the offset (Lab frame, positive left) for multi-start studies.
    """
    try:
        import casadi as ca
    except ImportError as exc:  # pragma: no cover - optional package
        raise RuntimeError("install the 'optim' extra to use CasADi/IPOPT") from exc

    if car_half_width_m < 0 or not np.isfinite(car_half_width_m):
        raise ValueError("car_half_width_m must be finite and non-negative")
    boundary_margin_m = boundary_margin_m + car_half_width_m
    style = style or DrivingStyle(name="qualifying", energy_end="free_floor")
    grip_cap = style.grip_cap
    if boundary_margin_m < 0 or not np.isfinite(boundary_margin_m):
        raise ValueError("boundary_margin_m must be finite and non-negative")
    if not 0 < minimum_frenet_scale < 1:
        raise ValueError("minimum_frenet_scale must lie in (0, 1)")
    if not 0 < initial_speed_fraction <= 1:
        raise ValueError("initial_speed_fraction must lie in (0, 1]")
    if not np.isfinite(line_smoothing_weight) or line_smoothing_weight < 0:
        raise ValueError("line_smoothing_weight must be finite and non-negative")
    if tolerance <= 0 or max_iterations < 1:
        raise ValueError("tolerance and max_iterations must be positive")

    n_nodes = len(track.ds_m)
    left_available = track.left_width_m - boundary_margin_m
    right_available = track.right_width_m - boundary_margin_m
    if np.any(left_available <= 0) or np.any(right_available <= 0):
        raise ValueError("boundary margin leaves no usable track corridor")

    centreline = track.centreline()
    qss = solve_qss(centreline, envelope)
    if not qss.converged:
        raise RuntimeError("centreline QSS initialiser did not converge")
    # A small interior margin avoids starting IPOPT exactly on q=1 corners,
    # where a piecewise-linear g-g-v interpolation can have a sharp derivative.
    w0 = np.maximum((qss.speed_mps * initial_speed_fraction) ** 2, 1e-4)
    accel0 = (np.roll(w0, -1) - w0) / (2.0 * track.ds_m)

    token = uuid.uuid4().hex
    ellipse = envelope.combined_law == "ellipse2"
    ay_interp = ca.interpolant(
        f"pf_free_ay_{token}",
        "linear",
        [envelope.speed_mps.tolist()],
        envelope.lateral_max_mps2.tolist(),
    )
    drive_interp = ca.interpolant(
        f"pf_free_drive_{token}",
        "linear",
        [envelope.speed_mps.tolist(), envelope.lateral_fraction.tolist()],
        envelope.drive_ax_mps2.flatten(order="F").tolist(),
    )
    brake_interp = ca.interpolant(
        f"pf_free_brake_{token}",
        "linear",
        [envelope.speed_mps.tolist(), envelope.lateral_fraction.tolist()],
        envelope.brake_ax_mps2.flatten(order="F").tolist(),
    )

    if ellipse:
        # Smooth friction-ellipse form: r_i = sqrt(1 - q_i^2) is a node variable tied by q_i^2 + r_i^2 = 1 (so
        # q_i <= 1) and r_i >= sqrt(1 - cap^2) (so q_i <= cap). IPOPT stalls on the square root's slope at q = 1.
        d_interp = ca.interpolant(
            f"pf_free_d_{token}", "linear", [envelope.speed_mps.tolist()],
            envelope.drive_ax_mps2[:, 0].tolist(),
        )
        b_interp = ca.interpolant(
            f"pf_free_b_{token}", "linear", [envelope.speed_mps.tolist()],
            envelope.brake_ax_mps2[:, 0].tolist(),
        )
        share = ca.MX.sym("ellipse_share", n_nodes)

    # Normalised decision variables improve IPOPT conditioning: offsets,
    # squared speed and acceleration otherwise differ by several orders.
    width_scale = float(max(np.max(track.left_width_m), np.max(track.right_width_m), 1.0))
    speed_scale = float(envelope.max_speed_mps)
    accel_scale = float(
        2.0 * max(np.max(envelope.drive_ax_mps2), np.max(envelope.brake_ax_mps2), 1.0)
    )
    time_scale = max(float(np.sum(track.ds_m)) / max(speed_scale, 1.0), 1.0)
    offset_scaled = ca.MX.sym("normal_offset_scaled", n_nodes)
    w_scaled = ca.MX.sym("squared_speed_scaled", n_nodes)
    ax_scaled = ca.MX.sym("segment_average_ax_scaled", n_nodes)
    offset = width_scale * offset_scaled
    w = speed_scale**2 * w_scaled
    ax = accel_scale * ax_scaled
    kappa = track.curvature_inv_m
    ds = track.ds_m
    path_curvature: list[ca.MX] = []
    path_scale: list[ca.MX] = []
    constraints: list[ca.MX] = []
    lower_constraints: list[float] = []
    upper_constraints: list[float] = []
    segment_time: list[ca.MX] = []

    # Frenet geometry and local corridor constraints at each node.
    for i in range(n_nodes):
        prev_i = (i - 1) % n_nodes
        next_i = (i + 1) % n_nodes
        h_prev = float(ds[prev_i])
        h_next = float(ds[i])
        n_prev, n_i, n_next = offset[prev_i], offset[i], offset[next_i]
        k_i = float(kappa[i])
        k_prev = float(kappa[prev_i])
        k_next = float(kappa[next_i])
        k_prime = (k_next - k_prev) / (h_prev + h_next)
        n_prime = (n_next - n_prev) / (h_prev + h_next)
        n_second = 2.0 * ((n_next - n_i) / h_next - (n_i - n_prev) / h_prev) / (h_prev + h_next)
        A = 1.0 - k_i * n_i
        scale_sq = A**2 + n_prime**2
        scale = ca.sqrt(scale_sq)
        k_path = (
            k_i * A**2 + A * n_second + k_prime * n_i * n_prime + 2.0 * k_i * n_prime**2
        ) / scale_sq**1.5
        path_scale.append(scale)
        path_curvature.append(k_path)

        # The path must stay inside the usable corridor and away from Frenet
        # coordinate singularity (1 - kappa*n -> 0).
        for residual in (
            (n_i - float(left_available[i])) / width_scale,
            (-n_i - float(right_available[i])) / width_scale,
            float(minimum_frenet_scale) - A,
        ):
            constraints.append(residual)
            lower_constraints.append(-np.inf)
            upper_constraints.append(0.0)

        speed = ca.sqrt(w[i])
        lateral_demand = ca.fabs(k_path) * w[i]
        q = lateral_demand / ay_interp(speed)
        if ellipse:
            constraints.append(q**2 + share[i] ** 2 - 1.0)
            lower_constraints.append(0.0)
        else:
            constraints.append(q - grip_cap)
            lower_constraints.append(-np.inf)
        upper_constraints.append(0.0)

    for i in range(n_nodes):
        j = (i + 1) % n_nodes
        ds_path = float(ds[i]) * 0.5 * (path_scale[i] + path_scale[j])
        v_i, v_j = ca.sqrt(w[i]), ca.sqrt(w[j])
        k_i, k_j = path_curvature[i], path_curvature[j]
        if ellipse:
            drive_i, drive_j = d_interp(v_i) * share[i], d_interp(v_j) * share[j]
            brake_i, brake_j = b_interp(v_i) * share[i], b_interp(v_j) * share[j]
        else:
            q_i = ca.fabs(k_i) * w[i] / ay_interp(v_i)
            q_j = ca.fabs(k_j) * w[j] / ay_interp(v_j)
            drive_i = drive_interp(ca.vertcat(v_i, q_i))
            drive_j = drive_interp(ca.vertcat(v_j, q_j))
            brake_i = brake_interp(ca.vertcat(v_i, q_i))
            brake_j = brake_interp(ca.vertcat(v_j, q_j))

        # Trapezoidal average matches the fixed-line Heun/QSS discretisation.
        constraints.append((w[j] - w[i] - 2.0 * ax[i] * ds_path) / speed_scale**2)
        lower_constraints.append(0.0)
        upper_constraints.append(0.0)
        drive_average = 0.5 * (drive_i + drive_j)
        brake_average = 0.5 * (brake_i + brake_j)
        for residual in (
            (ax[i] - grip_cap * drive_average) / accel_scale,
            (-ax[i] - grip_cap * brake_average) / accel_scale,
        ):
            constraints.append(residual)
            lower_constraints.append(-np.inf)
            upper_constraints.append(0.0)
        segment_time.append(2.0 * ds_path / (v_i + v_j))

    curvature_smoothing = (
        ca.sumsqr(
            ca.vertcat(
                *[
                    (
                        path_curvature[i]
                        - 0.5 * (float(kappa[(i - 1) % n_nodes]) + float(kappa[(i + 1) % n_nodes]))
                    )
                    * (float(np.mean(ds)) ** 2)
                    for i in range(n_nodes)
                ]
            )
        )
        / n_nodes
    )
    objective = ca.sum1(ca.vertcat(*segment_time)) / time_scale
    if style.tyre_weight:
        total_len = float(np.sum(ds))
        utilisation_sq = [
            (path_curvature[i] ** 2) * w[i] ** 2 / ay_interp(ca.sqrt(w[i])) ** 2 * float(ds[i])
            for i in range(n_nodes)
        ]
        objective += style.tyre_weight * ca.sum1(ca.vertcat(*utilisation_sq)) / total_len
    if line_smoothing_weight:
        objective += line_smoothing_weight * curvature_smoothing
    if curvature_rate_weight:
        # Penalise node-to-node jumps of the path's own curvature (in units of 0.01 1/m). A line whose curvature
        # changes faster than the mesh can represent looks fast on the mesh and slow on a finer re-evaluation.
        rate = [
            (path_curvature[(i + 1) % n_nodes] - path_curvature[i]) / 0.01 for i in range(n_nodes)
        ]
        objective += curvature_rate_weight * ca.sumsqr(ca.vertcat(*rate)) / n_nodes
    decision = ca.vertcat(offset_scaled, w_scaled, ax_scaled, *([share] if ellipse else []))
    nlp = {"x": decision, "f": objective, "g": ca.vertcat(*constraints)}
    solver = ca.nlpsol(
        f"pf_free_line_{token}",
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

    speed_upper = np.full(n_nodes, envelope.max_speed_mps)
    if track.speed_limit_mps is not None:
        speed_upper = np.minimum(speed_upper, track.speed_limit_mps)
    v_floor_sq = max(1e-4, float(envelope.speed_mps[0]) ** 2)
    offset_lo = -right_available.copy()
    offset_hi = left_available.copy()
    s_nodes = np.concatenate([[0.0], np.cumsum(ds)[:-1]])
    for band in style.lateral_bands:
        inside = (s_nodes >= band.s_start_m) & (s_nodes <= band.s_end_m)
        offset_lo[inside] = np.maximum(offset_lo[inside], band.min_offset_m)
        offset_hi[inside] = np.minimum(offset_hi[inside], band.max_offset_m)
    if np.any(offset_lo > offset_hi):
        raise ValueError("a lateral band leaves no feasible offset inside the corridor")
    if initial_offsets_m is None:
        offset0 = np.clip(np.zeros(n_nodes), offset_lo, offset_hi)
    else:
        offset0 = np.clip(np.asarray(initial_offsets_m, dtype=float), offset_lo, offset_hi)
        if offset0.shape != (n_nodes,):
            raise ValueError("initial_offsets_m must have one value per node")
    x0 = np.concatenate(
        [
            offset0 / width_scale,
            w0 / speed_scale**2,
            accel0 / accel_scale,
            *(
                [
                    np.sqrt(
                        np.maximum(
                            1.0
                            - np.minimum(
                                np.abs(kappa)
                                * w0
                                / np.array([envelope.lateral_limit(float(u)) for u in np.sqrt(w0)]),
                                1.0,
                            )
                            ** 2,
                            0.0,
                        )
                    )
                ]
                if ellipse
                else []
            ),
        ]
    )
    lbx = np.concatenate(
        [
            offset_lo / width_scale,
            np.full(n_nodes, v_floor_sq / speed_scale**2),
            np.full(n_nodes, -1.0),
            *([np.full(n_nodes, np.sqrt(1.0 - grip_cap**2))] if ellipse else []),
        ]
    )
    ubx = np.concatenate(
        [
            offset_hi / width_scale,
            speed_upper**2 / speed_scale**2,
            np.full(n_nodes, 1.0),
            *([np.ones(n_nodes)] if ellipse else []),
        ]
    )
    solution = solver(
        x0=x0,
        lbx=lbx,
        ubx=ubx,
        lbg=np.asarray(lower_constraints),
        ubg=np.asarray(upper_constraints),
    )
    stats = solver.stats()
    status = str(stats.get("return_status", "unknown"))
    if not stats.get("success", False):
        iters = stats.get("iterations", {})

        def last(key: str):
            return iters.get(key, [None])[-1] if iters.get(key) else None

        # IPOPT sometimes reports Restoration_Failed at a point that already satisfies its own KKT tolerances.
        # Accept that only when primal and dual infeasibility are both tiny, and say so in the status string.
        inf_pr, inf_du = last("inf_pr"), last("inf_du")
        if (
            status == "Restoration_Failed"
            and inf_pr is not None
            and inf_du is not None
            and inf_pr <= 1e-8
            and inf_du <= 1e-6
        ):
            status = "Restoration_Failed_at_KKT_point"
        else:
            raise RuntimeError(
                f"IPOPT did not converge: {status}; "
                f"iterations={stats.get('iter_count', 'n/a')}; "
                f"final_inf_pr={inf_pr}; final_inf_du={inf_du}"
            )

    solved = np.asarray(solution["x"], dtype=float).reshape(-1)
    offset_out = solved[:n_nodes] * width_scale
    w_out = solved[n_nodes : 2 * n_nodes] * speed_scale**2
    ax_out = solved[2 * n_nodes : 3 * n_nodes] * accel_scale
    speed_out = np.sqrt(np.maximum(w_out, 0.0))
    scale_out = np.sqrt(
        (1.0 - track.curvature_inv_m * offset_out) ** 2
        + np.asarray(
            [
                (offset_out[(i + 1) % n_nodes] - offset_out[(i - 1) % n_nodes])
                / (track.ds_m[(i - 1) % n_nodes] + track.ds_m[i])
                for i in range(n_nodes)
            ]
        )
        ** 2
    )
    first_derivative = np.asarray(
        [
            (offset_out[(i + 1) % n_nodes] - offset_out[(i - 1) % n_nodes])
            / (track.ds_m[(i - 1) % n_nodes] + track.ds_m[i])
            for i in range(n_nodes)
        ]
    )
    second_derivative = np.asarray(
        [
            2.0
            * (
                (offset_out[(i + 1) % n_nodes] - offset_out[i]) / track.ds_m[i]
                - (offset_out[i] - offset_out[(i - 1) % n_nodes]) / track.ds_m[(i - 1) % n_nodes]
            )
            / (track.ds_m[(i - 1) % n_nodes] + track.ds_m[i])
            for i in range(n_nodes)
        ]
    )
    curvature_prime = np.asarray(
        [
            (track.curvature_inv_m[(i + 1) % n_nodes] - track.curvature_inv_m[(i - 1) % n_nodes])
            / (track.ds_m[(i - 1) % n_nodes] + track.ds_m[i])
            for i in range(n_nodes)
        ]
    )
    A_out = 1.0 - track.curvature_inv_m * offset_out
    denominator = A_out**2 + first_derivative**2
    curvature_out = (
        track.curvature_inv_m * A_out**2
        + A_out * second_derivative
        + curvature_prime * offset_out * first_derivative
        + 2.0 * track.curvature_inv_m * first_derivative**2
    ) / denominator**1.5
    path_ds = track.ds_m * 0.5 * (scale_out + np.roll(scale_out, -1))
    lateral = np.abs(curvature_out) * w_out
    lateral_limit = np.asarray([envelope.lateral_limit(float(v)) for v in speed_out])
    utilisation = lateral / lateral_limit
    dynamics_residual = np.roll(w_out, -1) - w_out - 2.0 * ax_out * path_ds
    residual_max = float(np.max(np.abs(dynamics_residual)))
    lap_time = float(np.sum(2.0 * path_ds / (speed_out + np.roll(speed_out, -1))))

    if residual_max > 1e-5:
        raise RuntimeError(f"free-line state-transition residual too large: {residual_max:g}")
    if float(np.max(utilisation)) > grip_cap + 1e-6:
        raise RuntimeError("free-line solution exceeds the World lateral envelope")
    if np.any(offset_out > left_available + 1e-5) or np.any(offset_out < -right_available - 1e-5):
        raise RuntimeError("free-line solution leaves the track corridor")
    if float(np.min(A_out)) < minimum_frenet_scale - 1e-5:
        raise RuntimeError("free-line solution approaches a Frenet coordinate singularity")

    # Independent post-solve check of the segment-average combined-slip limits.
    for i in range(n_nodes):
        j = (i + 1) % n_nodes
        lim_i = envelope.longitudinal_limits(float(speed_out[i]), float(lateral[i]))
        lim_j = envelope.longitudinal_limits(float(speed_out[j]), float(lateral[j]))
        drive_avg = 0.5 * (lim_i.drive_mps2 + lim_j.drive_mps2)
        brake_avg = 0.5 * (lim_i.brake_mps2 + lim_j.brake_mps2)
        if ax_out[i] > grip_cap * drive_avg + 1e-4 or -ax_out[i] > grip_cap * brake_avg + 1e-4:
            raise RuntimeError("free-line solution exceeds the combined-slip longitudinal envelope")

    path_ds.setflags(write=False)
    for array in (offset_out, speed_out, curvature_out, ax_out):
        array.setflags(write=False)
    return FreeTrajectoryResult(
        lap_time_s=lap_time,
        lateral_offset_m=offset_out,
        speed_mps=speed_out,
        path_curvature_inv_m=curvature_out,
        path_segment_length_m=path_ds,
        longitudinal_accel_mps2=ax_out,
        max_lateral_utilisation=float(np.max(utilisation)),
        minimum_frenet_scale=float(np.min(A_out)),
        dynamics_residual_max_m2ps2=residual_max,
        solver_status=status,
        iterations=int(stats.get("iter_count", 0)),
        style_name=style.name,
        grip_cap=grip_cap,
    )
