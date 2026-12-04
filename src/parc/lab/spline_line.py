"""Spline racing line: minimum-time OCP whose path is a periodic cubic B-spline with K control points (W5).

The lateral offset from the smooth reference curve (ref_curve.py) is n(s) = sum_m c_m B3(s/h - m + 2), h = L/K. The
decision variables are the K control points c plus, per mesh node, squared speed, segment-average longitudinal
acceleration and the friction-ellipse share. Offsets, n' and n'' at the nodes are LINEAR in c with closed-form basis
values, so path curvature is analytic:

    A = 1 - kappa n,   kappa_path = [kappa A^2 + A n'' + kappa' n n' + 2 kappa n'^2] / (A^2 + n'^2)^(3/2)

with kappa, kappa' from the same smooth reference (no finite differences of per-node offsets anywhere). Keep the knot
spacing at least about three mesh intervals so the line cannot exploit sub-mesh features; the independent check is
verify_lap.py (a separate module that does not import this one).

Integrator: implicit trapezoid in w = v^2 (as the Lab's QSS): w_(i+1) - w_i = 2 a_i dl_i, a_i the segment average.
Styles enter as constraints (grip cap, lateral bands, terminal energy elsewhere) and an objective term (tyre weight),
never as lap-time offsets. MODELLED, local solution; not a proven global optimum.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import numpy as np

from parc.lab.envelope import GGVEnvelope
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.ref_curve import ReferenceCurve
from parc.lab.styles import DrivingStyle


def basis_matrices(s_m: np.ndarray, period_m: float, k: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Value, first and second derivative (w.r.t. s) of the periodic uniform cubic B-spline at ``s_m``, as (len(s), K)."""
    h = period_m / k
    t = np.mod(np.asarray(s_m, dtype=float), period_m) / h
    i = np.floor(t).astype(int)
    u = t - i
    b = [
        ((1 - u) ** 3 / 6, -((1 - u) ** 2) / 2, 1 - u),
        ((3 * u**3 - 6 * u**2 + 4) / 6, (9 * u**2 - 12 * u) / 6, 3 * u - 2),
        ((-3 * u**3 + 3 * u**2 + 3 * u + 1) / 6, (-9 * u**2 + 6 * u + 3) / 6, 1 - 3 * u),
        (u**3 / 6, u**2 / 2, u),
    ]
    out = [np.zeros((len(t), k)) for _ in range(3)]
    rows = np.arange(len(t))
    for dm, (v0, v1, v2) in zip(range(-1, 3), b):
        cols = (i + dm) % k
        out[0][rows, cols] += v0
        out[1][rows, cols] += v1 / h
        out[2][rows, cols] += v2 / h**2
    return out[0], out[1], out[2]


@dataclass(frozen=True)
class SplineLineResult:
    lap_time_s: float
    control_points_m: np.ndarray
    node_s_m: np.ndarray
    offset_m: np.ndarray
    speed_mps: np.ndarray
    path_curvature_inv_m: np.ndarray
    path_segment_length_m: np.ndarray
    longitudinal_accel_mps2: np.ndarray
    max_lateral_utilisation: float
    solver_status: str
    iterations: int
    n_control_points: int
    mesh_ds_m: float
    reference_length_m: float
    style_name: str
    grip_cap: float
    car: dict
    solver_attempts: tuple = ()


def _verifier_reference_curvature(ref: ReferenceCurve):
    """Reference curvature and its arc derivative on the verifier's own 2 m stations (verify_lap.rebuild_path with a
    zero offset: the spline through the reference's points, exactly as the verifier builds its fine path). Returns
    callables k(s), dk(s) of arc length s in [0, ref.length_m), periodic linear interpolation."""
    from parc.lab import verify_lap as V

    length = float(ref.length_m)
    zero_line = {"reference": {"xy": np.asarray(ref.xy, dtype=float).tolist()},
                 "path": {"period_m": length, "control_points_m": np.zeros(8).tolist()}}
    geo = V.rebuild_path(zero_line, 2.0)
    s_v = np.asarray(geo["s_ref_m"], dtype=float) * (length / float(geo["ref_length_m"]))
    k_v = np.asarray(geo["kappa"], dtype=float)
    dk_v = (np.roll(k_v, -1) - np.roll(k_v, 1)) / (2.0 * (s_v[1] - s_v[0]))

    def k_at(sq):
        return np.interp(np.mod(sq, length), np.append(s_v, length), np.append(k_v, k_v[0]))

    def dk_at(sq):
        return np.interp(np.mod(sq, length), np.append(s_v, length), np.append(dk_v, dk_v[0]))

    return k_at, dk_at


def solve_spline_line(
    ref: ReferenceCurve,
    envelope: GGVEnvelope,
    *,
    n_control_points: int,
    ds_m: float,
    car_half_width_m: float = 0.95,
    clearance_m: float = 0.10,
    car_half_length_m: float = 0.0,
    extra_margin_m: float = 0.0,
    style: DrivingStyle | None = None,
    initial_control_points_m: np.ndarray | None = None,
    initial_speed_scale: float = 0.995,
    initial_speed_mps: np.ndarray | None = None,
    ipopt_options: dict | None = None,
    subsample: int | None = None,
    minimum_frenet_scale: float = 0.2,
    control_smoothing_weight: float = 1e-5,
    corridor_check_ds_m: float = 4.0,
    tolerance: float = 1e-7,
    max_iterations: int = 3000,
    extra_s_m: tuple | list | None = None,
    grip_model: str = "legacy",  # default stays legacy until the verifier-model stadium gate passes (see gripfix notes)
    grip_backoff: float = 1.0,  # ASSUMED constraint back-off: the OCP grip is style.grip_cap * grip_backoff (1.0 = none)
    station_ds_m: float = 2.0,
) -> SplineLineResult:
    """Minimise lap time over the spline control points and the speed profile on a closed reference curve."""
    import casadi as ca

    style = style or DrivingStyle(name="qualifying", energy_end="free_floor")
    if not 0 < float(grip_backoff) <= 1:
        raise ValueError("grip_backoff must be in (0, 1]")
    grip_cap = style.grip_cap * float(grip_backoff)
    k = int(n_control_points)
    length = ref.length_m
    n_nodes = int(round(length / ds_m))
    ds = length / n_nodes
    if k < 6 or length / k < 3.0 * ds - 1e-9:
        raise ValueError("knot spacing must be at least three mesh intervals and K >= 6")
    s_nodes = np.arange(n_nodes) * ds
    b0, b1, b2 = (ca.DM(m) for m in basis_matrices(s_nodes, length, k))
    kap = ref.at(s_nodes, ref.kappa)
    kapp = ref.at(s_nodes, ref.dkappa_ds)
    if grip_model == "verifier":
        k_at, dk_at = _verifier_reference_curvature(ref)
    else:
        k_at, dk_at = (lambda sq: ref.at(sq, ref.kappa)), (lambda sq: ref.at(sq, ref.dkappa_ds))
    margin = car_half_width_m + clearance_m + extra_margin_m
    s_chk = np.arange(0.0, length, corridor_check_ds_m)
    c0m, c1m, _ = basis_matrices(s_chk, length, k)
    left = ref.at(s_chk, ref.left_avail_m)
    right = ref.at(s_chk, ref.right_avail_m)
    if np.any(left - margin <= 0) or np.any(right - margin <= 0):
        raise ValueError("the car does not fit the corridor of the reference somewhere")

    token = uuid.uuid4().hex
    ay_f = ca.interpolant(f"ay{token}", "linear", [envelope.speed_mps.tolist()], envelope.lateral_max_mps2.tolist())
    drive_tab = envelope.drive_ax_mps2[:, 0]
    if grip_model == "verifier":  # verify_lap.CapabilityArrays clips the straight drive limit at zero
        drive_tab = np.maximum(drive_tab, 0.0)
    d_f = ca.interpolant(f"d{token}", "linear", [envelope.speed_mps.tolist()], drive_tab.tolist())
    b_f = ca.interpolant(f"b{token}", "linear", [envelope.speed_mps.tolist()], envelope.brake_ax_mps2[:, 0].tolist())
    ay_m, d_m, b_m = ay_f.map(n_nodes), d_f.map(n_nodes), b_f.map(n_nodes)

    width_scale = float(max(np.max(left), np.max(right), 1.0))
    speed_scale = float(envelope.max_speed_mps)
    accel_scale = float(2.0 * max(np.max(envelope.drive_ax_mps2), np.max(envelope.brake_ax_mps2), 1.0))
    time_scale = max(length / max(speed_scale, 1.0), 1.0)

    if grip_model not in ("verifier", "legacy"):
        raise ValueError("grip_model must be 'verifier' or 'legacy'")
    # verifier (default, W5 grip fix 2026-12-04): w linear in the reference arc length between nodes and an accel per
    # station interval dw/(2 path_len), exactly as verify_lap.check_profile evaluates it; stations every station_ds_m.
    # legacy: a constant a_x per mesh segment (the pre-fix model, kept for comparison).
    verifier_model = grip_model == "verifier"
    if verifier_model and extra_s_m is not None and len(extra_s_m) > 0:
        raise ValueError("adaptive constraint points are a legacy-model diagnostic; use grip_model='legacy'")
    if subsample is None:
        m_sub = max(1, int(round(ds / station_ds_m))) if verifier_model else 2
    else:
        m_sub = int(subsample)
    if m_sub < 1:
        raise ValueError("subsample must be >= 1")
    c_s = ca.MX.sym("c", k)
    w_s = ca.MX.sym("w", n_nodes)
    a_s = None if verifier_model else ca.MX.sym("a", n_nodes)
    shares = [ca.MX.sym(f"share{j}", n_nodes) for j in range(m_sub)]
    c = width_scale * c_s
    w = speed_scale**2 * w_s
    ax = None if verifier_model else accel_scale * a_s

    def nxt(x):
        return ca.vertcat(x[1:], x[0])

    # Each mesh segment [s_i, s_i+1] holds m_sub sub-points j (s_i + j ds/m_sub). Path geometry, the friction ellipse and
    # the drive/brake limits are enforced at every sub-point, so a curvature feature shorter than the mesh cannot hide
    # between nodes; the speed state stays on the nodes (a_x constant per segment: w is exact along the path).
    geo = []
    for j in range(m_sub):
        sj = s_nodes + j * ds / m_sub
        bj0, bj1, bj2 = (ca.DM(mm) for mm in basis_matrices(sj, length, k))
        kj, kpj = ca.DM(k_at(sj)), ca.DM(dk_at(sj))
        n0, n1, n2 = ca.mtimes(bj0, c), ca.mtimes(bj1, c), ca.mtimes(bj2, c)
        A = 1.0 - kj * n0
        sc2 = A**2 + n1**2
        geo.append({"A": A, "scale": ca.sqrt(sc2), "kp": (kj * A**2 + A * n2 + kpj * n0 * n1 + 2.0 * kj * n1**2) / sc2**1.5, "n0": n0})
    # sub-interval path lengths: sub-point j to j+1 (the last runs to the next node's sub-point 0)
    dl = []
    for j in range(m_sub):
        nxt_scale = geo[j + 1]["scale"] if j + 1 < m_sub else nxt(geo[0]["scale"])
        dl.append((ds / m_sub) * 0.5 * (geo[j]["scale"] + nxt_scale))
    seg_len = sum(dl[1:], dl[0])
    cum = [0.0 * seg_len]
    for j in range(1, m_sub):
        cum.append(cum[-1] + dl[j - 1])
    g_list, lbg, ubg = [], [], []
    wj, vj, drive_j, brake_j = [], [], [], []
    for j in range(m_sub):
        if verifier_model:
            w_j = w if j == 0 else (1.0 - j / m_sub) * w + (j / m_sub) * nxt(w)
        else:
            w_j = w + 2.0 * ax * cum[j]
        v_j = ca.sqrt(w_j)
        ay_j = ay_m(v_j.T).T
        q2_j = (geo[j]["kp"] * w_j) ** 2 / ay_j**2
        wj.append(w_j)
        vj.append(v_j)
        drive_j.append(d_m(v_j.T).T * shares[j])
        brake_j.append(b_m(v_j.T).T * shares[j])
        geo[j]["q2"] = q2_j
        g_list += [q2_j + shares[j] ** 2 - 1.0, minimum_frenet_scale - geo[j]["A"]]
        # verifier: share <= sqrt(1 - q^2) (an inequality; the solver raises share to loosen the accel caps, so the
        # ellipse is active at the optimum, and the lower bound sqrt(1 - grip^2) still enforces q <= grip)
        lbg += [np.full(n_nodes, -np.inf) if verifier_model else np.zeros(n_nodes), np.full(n_nodes, -np.inf)]
        ubg += [np.zeros(n_nodes), np.zeros(n_nodes)]
    if not verifier_model:
        g_list.append((nxt(w) - w - 2.0 * ax * seg_len) / speed_scale**2)
        lbg.append(np.zeros(n_nodes))
        ubg.append(np.zeros(n_nodes))
    seg_time_terms = []
    for j in range(m_sub):
        nd = drive_j[j + 1] if j + 1 < m_sub else nxt(drive_j[0])
        nb = brake_j[j + 1] if j + 1 < m_sub else nxt(brake_j[0])
        nv = vj[j + 1] if j + 1 < m_sub else nxt(vj[0])
        if verifier_model:
            acc_j = ((wj[j + 1] if j + 1 < m_sub else nxt(wj[0])) - wj[j]) / (2.0 * dl[j])
            g_list += [(acc_j - grip_cap * 0.5 * (drive_j[j] + nd)) / accel_scale, (-acc_j - grip_cap * 0.5 * (brake_j[j] + nb)) / accel_scale]
        else:
            g_list += [(ax - grip_cap * 0.5 * (drive_j[j] + nd)) / accel_scale, (-ax - grip_cap * 0.5 * (brake_j[j] + nb)) / accel_scale]
        lbg += [np.full(n_nodes, -np.inf)] * 2
        ubg += [np.zeros(n_nodes)] * 2
        seg_time_terms.append(2.0 * dl[j] / (vj[j] + nv))
    v = vj[0]
    q2 = geo[0]["q2"]
    n0 = geo[0]["n0"]
    share = shares[0]

    # corridor at a finer check set (linear in c; a car half-length adds a heading allowance l |n'|, ASSUMED geometry)
    n_chk = ca.mtimes(ca.DM(c0m), c)
    allow = 0.0
    if car_half_length_m > 0:
        n1c = ca.mtimes(ca.DM(c1m), c)
        allow = car_half_length_m * ca.sqrt(n1c**2 + 1e-6)
    g_list += [(n_chk + margin + allow - ca.DM(left)) / width_scale, (-n_chk + margin + allow - ca.DM(right)) / width_scale]
    lbg += [np.full(len(s_chk), -np.inf)] * 2
    ubg += [np.zeros(len(s_chk))] * 2
    # Adaptive constraint points (W5 diagnostic A): extra arc positions where the car rectangle, the friction ellipse
    # (q^2 + share^2 = 1, a_x against the drive/brake limit) are enforced exactly, at a point inside a mesh segment
    # (w linear in s there, a_x constant). Empty = no change to the problem.
    extra_shares: list = []
    extra_meta: dict = {"n": 0}
    if extra_s_m is not None and len(extra_s_m) > 0:
        se = np.unique(np.mod(np.asarray(extra_s_m, dtype=float), length))
        ne = len(se)
        ie = np.floor(se / ds).astype(int) % n_nodes
        ue = se - ie * ds
        sel = np.zeros((ne, n_nodes))
        sel[np.arange(ne), ie] = 1.0
        sel_d = ca.DM(sel)
        be0, be1, be2 = (ca.DM(m) for m in basis_matrices(se, length, k))
        kE = ca.DM(ref.at(se, ref.kappa))
        kpE = ca.DM(ref.at(se, ref.dkappa_ds))
        ne0, ne1, ne2 = ca.mtimes(be0, c), ca.mtimes(be1, c), ca.mtimes(be2, c)
        AE = 1.0 - kE * ne0
        scE2 = AE**2 + ne1**2
        kpath_e = (kE * AE**2 + AE * ne2 + kpE * ne0 * ne1 + 2.0 * kE * ne1**2) / scE2**1.5
        wE = ca.mtimes(sel_d, w) + 2.0 * ca.DM(ue) * ca.mtimes(sel_d, ax)
        vE = ca.sqrt(wE)
        ayE = ay_f.map(ne)(vE.T).T
        dE = d_f.map(ne)(vE.T).T
        bE = b_f.map(ne)(vE.T).T
        shE = ca.MX.sym("share_extra", ne)
        axE = ca.mtimes(sel_d, ax)
        qE2 = (kpath_e * wE) ** 2 / ayE**2
        g_list += [qE2 + shE**2 - 1.0, minimum_frenet_scale - AE]
        lbg += [np.zeros(ne), np.full(ne, -np.inf)]
        ubg += [np.zeros(ne), np.zeros(ne)]
        g_list += [(axE - grip_cap * dE * shE) / accel_scale, (-axE - grip_cap * bE * shE) / accel_scale]
        lbg += [np.full(ne, -np.inf)] * 2
        ubg += [np.zeros(ne)] * 2
        allow_e = car_half_length_m * ca.sqrt(ne1**2 + 1e-6) if car_half_length_m > 0 else 0.0
        left_e = ref.at(se, ref.left_avail_m)
        right_e = ref.at(se, ref.right_avail_m)
        g_list += [(ne0 + margin + allow_e - ca.DM(left_e)) / width_scale, (-ne0 + margin + allow_e - ca.DM(right_e)) / width_scale]
        lbg += [np.full(ne, -np.inf)] * 2
        ubg += [np.zeros(ne)] * 2
        extra_shares = [shE]
        extra_meta = {"n": ne, "se": se, "ie": ie, "ue": ue}
    for band in style.lateral_bands:
        inside = (s_nodes >= band.s_start_m) & (s_nodes <= band.s_end_m)
        if np.any(inside):
            sel = ca.DM(np.eye(n_nodes)[inside])
            g_list.append(ca.mtimes(sel, n0))
            lbg.append(np.full(int(inside.sum()), band.min_offset_m))
            ubg.append(np.full(int(inside.sum()), band.max_offset_m))

    objective = sum((ca.sum1(t) for t in seg_time_terms[1:]), ca.sum1(seg_time_terms[0])) / time_scale
    if style.tyre_weight:
        objective += style.tyre_weight * sum((ca.sum1(g["q2"]) for g in geo[1:]), ca.sum1(geo[0]["q2"])) * (ds / m_sub) / length
    if control_smoothing_weight:
        dd = ca.vertcat(c[2:], c[0:2]) - 2.0 * ca.vertcat(c[1:], c[0]) + c
        objective += control_smoothing_weight * ca.sumsqr(dd) / (k * width_scale**2)
    decision = ca.vertcat(c_s, w_s, *([] if verifier_model else [a_s]), *shares, *extra_shares)
    solver = ca.nlpsol(
        f"spl{token}", "ipopt", {"x": decision, "f": objective, "g": ca.vertcat(*g_list)},
        {
            "ipopt.print_level": 0, "ipopt.sb": "yes", "ipopt.max_iter": int(max_iterations), "ipopt.tol": float(tolerance),
            "ipopt.acceptable_tol": max(float(tolerance) * 10.0, 1e-7), "ipopt.acceptable_constr_viol_tol": 1e-6,
            "ipopt.acceptable_iter": 5, "print_time": False, **(ipopt_options or {}),
        },
    )

    # initial speed: fixed-line QSS on the reference (curvature clipped to what the lowest knot can carry; init only)
    kmax = 0.95 * float(envelope.lateral_max_mps2[0]) / float(envelope.speed_mps[0]) ** 2
    init_line = TrackLine(np.full(n_nodes, ds), np.clip(kap, -kmax, kmax))
    qss = solve_qss(init_line, envelope)
    w0 = np.maximum((qss.speed_mps * initial_speed_scale) ** 2, float(envelope.speed_mps[0]) ** 2 * 1.0001)
    if initial_speed_mps is not None:  # a warm start (e.g. the previous K of a continuation); never required
        w0 = np.maximum(np.asarray(initial_speed_mps, dtype=float) ** 2, float(envelope.speed_mps[0]) ** 2 * 1.0001)
        if w0.shape != (n_nodes,):
            raise ValueError("initial_speed_mps must have one value per mesh node")
    accel0 = (np.roll(w0, -1) - w0) / (2.0 * ds)
    ay0 = np.array([envelope.lateral_limit(float(u)) for u in np.sqrt(w0)])
    share0 = np.sqrt(np.clip(1.0 - np.minimum(np.abs(kap) * w0 / ay0, 1.0) ** 2, 0.0, 1.0))
    c_init = np.zeros(k) if initial_control_points_m is None else np.asarray(initial_control_points_m, dtype=float)
    if c_init.shape != (k,):
        raise ValueError("initial_control_points_m must have K values")
    cmax = float(max(np.max(left), np.max(right)))
    ne_x = int(extra_meta["n"])
    if ne_x:
        ie_x, ue_x = extra_meta["ie"], extra_meta["ue"]
        wi = w0[ie_x] + 2.0 * accel0[ie_x] * ue_x
        ayi = np.array([envelope.lateral_limit(float(np.sqrt(max(u, 1e-9)))) for u in wi])
        qi = np.minimum(np.abs(kap[ie_x]) * wi / ayi, 1.0)
        extra_x0 = np.sqrt(np.clip(1.0 - qi**2, 0.0, 1.0))
    else:
        extra_x0 = np.zeros(0)
    x0 = np.concatenate([c_init / width_scale, w0 / speed_scale**2, *([] if verifier_model else [accel0 / accel_scale]),
                         *([share0] * m_sub), extra_x0])
    v_floor_sq = float(envelope.speed_mps[0]) ** 2
    lbx = np.concatenate([np.full(k, -cmax / width_scale), np.full(n_nodes, v_floor_sq / speed_scale**2),
                          *([] if verifier_model else [np.full(n_nodes, -1.0)]), *([np.full(n_nodes, np.sqrt(1.0 - grip_cap**2))] * m_sub),
                          np.full(ne_x, np.sqrt(1.0 - grip_cap**2))])
    ubx = np.concatenate([np.full(k, cmax / width_scale), np.full(n_nodes, 1.0), *([] if verifier_model else [np.full(n_nodes, 1.0)]), *([np.ones(n_nodes)] * m_sub),
                          np.ones(ne_x)])
    sol = solver(x0=x0, lbx=lbx, ubx=ubx, lbg=np.concatenate(lbg), ubg=np.concatenate(ubg))
    st = solver.stats()
    status = str(st.get("return_status", "unknown"))
    if not st.get("success", False):
        it = st.get("iterations", {})
        inf_pr = it.get("inf_pr", [None])[-1] if it.get("inf_pr") else None
        inf_du = it.get("inf_du", [None])[-1] if it.get("inf_du") else None
        if status == "Restoration_Failed" and inf_pr is not None and inf_du is not None and inf_pr <= 1e-6 and inf_du <= 1e-6:
            status = "Restoration_Failed_at_KKT_point"
        else:
            raise RuntimeError(f"IPOPT did not converge: {status}; iterations={st.get('iter_count')}; inf_pr={inf_pr}; inf_du={inf_du}")
    x = np.asarray(sol["x"], dtype=float).reshape(-1)
    cp = x[:k] * width_scale
    w_o = x[k : k + n_nodes] * speed_scale**2
    ax_o = None if verifier_model else x[k + n_nodes : k + 2 * n_nodes] * accel_scale
    def geometry_at(sj):
        bj0, bj1, bj2 = basis_matrices(sj, length, k)
        kj, kpj = k_at(sj), dk_at(sj)
        o0_, o1_, o2_ = bj0 @ cp, bj1 @ cp, bj2 @ cp
        A_ = 1.0 - kj * o0_
        sc_ = np.sqrt(A_**2 + o1_**2)
        return o0_, sc_, (kj * A_**2 + A_ * o2_ + kpj * o0_ * o1_ + 2 * kj * o1_**2) / sc_**3

    o0, sc_o, kp_o = geometry_at(s_nodes)
    sub = [geometry_at(s_nodes + j * ds / m_sub) for j in range(m_sub)]
    dl_np = [(ds / m_sub) * 0.5 * (sub[j][1] + (sub[j + 1][1] if j + 1 < m_sub else np.roll(sub[0][1], -1))) for j in range(m_sub)]
    path_ds = np.sum(dl_np, axis=0)
    cum_np = np.cumsum([np.zeros(n_nodes)] + dl_np[:-1], axis=0)
    if verifier_model:
        w_sub = [w_o if j == 0 else (1.0 - j / m_sub) * w_o + (j / m_sub) * np.roll(w_o, -1) for j in range(m_sub)]
        ax_o = (np.roll(w_o, -1) - w_o) / (2.0 * path_ds)
    else:
        w_sub = [w_o + 2.0 * ax_o * cum_np[j] for j in range(m_sub)]
    v_sub = [np.sqrt(np.maximum(x, 1e-9)) for x in w_sub]
    v_o = v_sub[0]
    lap = 0.0
    util_max = 0.0
    for j in range(m_sub):
        v_next = v_sub[j + 1] if j + 1 < m_sub else np.roll(v_sub[0], -1)
        lap += float(np.sum(2.0 * dl_np[j] / (v_sub[j] + v_next)))
        ay_j = np.array([envelope.lateral_limit(float(u)) for u in v_sub[j]])
        util_max = max(util_max, float(np.max(np.abs(sub[j][2]) * w_sub[j] / ay_j)))
    for arr in (cp, s_nodes, o0, v_o, kp_o, path_ds, ax_o):
        arr.setflags(write=False)
    return SplineLineResult(
        lap_time_s=lap, control_points_m=cp, node_s_m=s_nodes, offset_m=o0, speed_mps=v_o, path_curvature_inv_m=kp_o,
        path_segment_length_m=path_ds, longitudinal_accel_mps2=ax_o, max_lateral_utilisation=util_max,
        solver_status=status, iterations=int(st.get("iter_count", 0)), n_control_points=k, mesh_ds_m=ds,
        reference_length_m=length, style_name=style.name, grip_cap=grip_cap,
        car={"half_width_m": car_half_width_m, "half_length_m": car_half_length_m, "clearance_m": clearance_m},
    )


def line_file(ref: ReferenceCurve, result: SplineLineResult, *, car_half_length_m: float | None = None) -> dict:
    """The plain-data file the independent verifier reads (verify_lap.verify_line). The verifier takes the car's
    rectangle from here: its half-length defaults to the optimiser's, override it to test a longer car."""
    car = dict(result.car)
    if car_half_length_m is not None:
        car["half_length_m"] = car_half_length_m
    r4 = lambda a: [round(float(x), 4) for x in np.asarray(a).ravel()]  # noqa: E731
    return {
        "schema": "parc.lab-line/1",
        "label": "MODELLED; frames: Lab (offset + left); car size and clearance ASSUMED",
        "reference": {
            "xy": np.round(ref.xy, 4).tolist(), "raw_xy": np.round(ref.raw_xy, 4).tolist(),
            "raw_left_w_m": r4(ref.raw_left_w_m), "raw_right_w_m": r4(ref.raw_right_w_m), "sigma_m": ref.sigma_m,
        },
        "path": {
            "kind": "periodic_cubic_bspline", "K": result.n_control_points,
            "control_points_m": [float(x) for x in result.control_points_m], "period_m": result.reference_length_m,
        },
        "ocp": {
            "node_s_m": r4(result.node_s_m), "speed_mps": [float(x) for x in result.speed_mps],
            "lap_time_s": result.lap_time_s, "style": result.style_name, "grip_cap": result.grip_cap,
            "mesh_ds_m": result.mesh_ds_m, "solver_status": result.solver_status,
        },
        "car": car,
    }


def resample_control_points(result: SplineLineResult, n_control_points: int) -> np.ndarray:
    """Least-squares control points of a new K reproducing a solved offset curve n(s) (a warm start for continuation in K)."""
    length = result.reference_length_m
    s = np.arange(0.0, length, 2.0)
    old, _, _ = basis_matrices(s, length, result.n_control_points)
    target = old @ result.control_points_m
    new, _, _ = basis_matrices(s, length, int(n_control_points))
    return np.linalg.lstsq(new, target, rcond=None)[0]


_ATTEMPTS = (
    ("adaptive_mu", {"ipopt.mu_strategy": "adaptive"}),
    ("default", {}),
    ("adaptive_mu_bound_relax", {"ipopt.mu_strategy": "adaptive", "ipopt.bound_relax_factor": 1e-6, "ipopt.constr_viol_tol": 1e-6}),
)


def solve_spline_line_robust(ref: ReferenceCurve, envelope: GGVEnvelope, **kwargs) -> SplineLineResult:
    """Run solve_spline_line with IPOPT option sets in turn (the piecewise-linear g-g-v table makes IPOPT's path sensitive).

    Returns the first run that ends Solve_Succeeded; otherwise the first run that ends at a verified-feasible KKT point
    (Solved_To_Acceptable_Level or Restoration_Failed_at_KKT_point); raises if none does. The attempts are recorded.
    """
    from dataclasses import replace

    log: list[dict] = []
    fallback: SplineLineResult | None = None
    for name, opts in _ATTEMPTS:
        try:
            r = solve_spline_line(ref, envelope, ipopt_options=opts, **kwargs)
        except RuntimeError as exc:
            log.append({"options": name, "failed": str(exc)[:120]})
            continue
        log.append({"options": name, "status": r.solver_status, "lap_time_s": r.lap_time_s, "iterations": r.iterations})
        if r.solver_status == "Solve_Succeeded":
            return replace(r, solver_attempts=tuple(log))
        fallback = fallback or r
    if fallback is None:
        raise RuntimeError(f"IPOPT did not converge with any option set: {log}")
    return replace(fallback, solver_attempts=tuple(log))
