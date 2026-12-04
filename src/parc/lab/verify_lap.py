"""Independent verification of a Lab racing line (W5). NOT part of the optimiser.

This module imports nothing from free_trajectory, spline_line, ref_curve, qss, ideal_driver, envelope, compliance or
track_io (tests/lab/test_w5_verify_lap.py checks that). It re-does, from a plain data file, what the optimiser claims:

  1. rebuild the path in the plane: reference polyline (own periodic cubic spline) + lateral offset n(s) from the
     control points (own Cox-de Boor B-spline evaluation) along the reference's left normal;
  2. take the path's curvature by differentiating a fresh periodic cubic spline THROUGH the rebuilt path points
     (parametric curvature (x'y'' - y'x'')/|r'|^3), at the verifier's own spacing ``ds_m`` (not the optimiser's mesh);
  3. read the World's g-g-v capability export directly (arrays only: per-speed lateral limit, straight drive and brake,
     the declared friction ellipse of exponent 2) and build its own speed profile with an EXPLICIT Heun step in v^2
     (the optimiser's integrator is the implicit trapezoid), cyclic forward and backward passes from the slowest point;
  4. check: the optimiser's own speed profile on that fine path (lateral utilisation, longitudinal and braking
     feasibility, speed limits including the lowest knot), and the track limits with the FULL car envelope (a rectangle
     of half-width b and half-length l, plus clearance) against the RAW road edges, not the smoothed reference;
  5. report the lap-time gap between the optimiser and the independent profile.

Everything here is MODELLED (World g-g-v export, Lab reduced model); car size and clearance are ASSUMED inputs carried
in the line file. numpy only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

# ---------------------------------------------------------------------------------------------------------------------
# periodic cubic spline (own implementation: cyclic tridiagonal solve for the second derivatives)
# ---------------------------------------------------------------------------------------------------------------------


def _cyclic_solve(a: np.ndarray, b: np.ndarray, c: np.ndarray, r: np.ndarray) -> np.ndarray:
    """Solve a cyclic tridiagonal system (sub a, diag b, super c, corners a[0] and c[-1]); r has shape (n, m)."""
    n = len(b)
    gamma = -b[0]
    bb = b.copy()
    bb[0] -= gamma
    bb[-1] -= c[-1] * a[0] / gamma

    def thomas(rhs: np.ndarray) -> np.ndarray:
        cp = np.zeros(n)
        dp = np.zeros_like(rhs)
        cp[0] = c[0] / bb[0]
        dp[0] = rhs[0] / bb[0]
        for i in range(1, n):
            den = bb[i] - a[i] * cp[i - 1]
            cp[i] = c[i] / den if i < n - 1 else 0.0
            dp[i] = (rhs[i] - a[i] * dp[i - 1]) / den
        x = np.zeros_like(rhs)
        x[-1] = dp[-1]
        for i in range(n - 2, -1, -1):
            x[i] = dp[i] - cp[i] * x[i + 1]
        return x

    u = np.zeros(n)
    u[0], u[-1] = gamma, c[-1]
    x = thomas(r)
    z = thomas(u[:, None].repeat(1, axis=1))[:, 0]
    fact = (x[0] + a[0] * x[-1] / gamma) / (1.0 + z[0] + a[0] * z[-1] / gamma)
    return x - fact * z[:, None]


class PeriodicSpline:
    """Periodic cubic spline y(t) through rows of ``y`` (n, m) at parameters ``t`` (n+1 values, last = period)."""

    def __init__(self, t: np.ndarray, y: np.ndarray):
        self.t = np.asarray(t, dtype=float)
        self.y = np.asarray(y, dtype=float)
        n = len(self.y)
        h = np.diff(self.t)
        self.h = h
        hm = np.roll(h, 1)
        a = hm.copy()
        b = 2.0 * (hm + h)
        c = h.copy()
        yp, ym = np.roll(self.y, -1, axis=0), np.roll(self.y, 1, axis=0)
        rhs = 6.0 * ((yp - self.y) / h[:, None] - (self.y - ym) / hm[:, None])
        self.m = _cyclic_solve(a, b, c, rhs)
        self.n = n

    def eval(self, tq: np.ndarray, deriv: int = 0) -> np.ndarray:
        period = self.t[-1]
        tq = np.mod(tq, period)
        idx = np.clip(np.searchsorted(self.t, tq, side="right") - 1, 0, self.n - 1)
        h = self.h[idx][:, None]
        a = ((self.t[idx + 1] - tq)[:, None]) / h
        bq = ((tq - self.t[idx])[:, None]) / h
        y0, y1 = self.y[idx], self.y[(idx + 1) % self.n]
        m0, m1 = self.m[idx], self.m[(idx + 1) % self.n]
        if deriv == 0:
            return a * y0 + bq * y1 + ((a**3 - a) * m0 + (bq**3 - bq) * m1) * h**2 / 6.0
        if deriv == 1:
            return (y1 - y0) / h - (3 * a**2 - 1) / 6.0 * h * m0 + (3 * bq**2 - 1) / 6.0 * h * m1
        return a * m0 + bq * m1


def _arc_param(xy: np.ndarray) -> np.ndarray:
    closed = np.vstack([xy, xy[:1]])
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(closed, axis=0).T))])


# ---------------------------------------------------------------------------------------------------------------------
# uniform periodic cubic B-spline by Cox-de Boor recursion (own implementation)
# ---------------------------------------------------------------------------------------------------------------------


def _bspline_basis(x: np.ndarray, degree: int) -> np.ndarray:
    """Cardinal uniform B-spline of the given degree at x (support [0, degree + 1]), by Cox-de Boor recursion:
    N_p(x) = x/p N_{p-1}(x) + (p + 1 - x)/p N_{p-1}(x - 1)."""
    x = np.asarray(x, dtype=float)
    if degree == 0:
        return ((x >= 0) & (x < 1)).astype(float)
    return (
        x / degree * _bspline_basis(x, degree - 1)
        + (degree + 1 - x) / degree * _bspline_basis(x - 1, degree - 1)
    )


def offset_at(s_m: np.ndarray, control_points_m: np.ndarray, period_m: float) -> np.ndarray:
    """n(s) = sum_m c_m B3(s/h - m + 2) with periodic wrap, h = period / K (knot spacing)."""
    c = np.asarray(control_points_m, dtype=float)
    k = len(c)
    t = np.mod(np.asarray(s_m, dtype=float), period_m) / (period_m / k)
    out = np.zeros_like(t)
    base = np.floor(t).astype(int)
    for dm in range(-1, 3):  # control points i-1 .. i+2 are the only ones with support at t in [i, i+1)
        m = base + dm
        out += c[m % k] * _bspline_basis(t - m + 2, 3)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# envelope straight from the capability file (arrays only)
# ---------------------------------------------------------------------------------------------------------------------


class CapabilityArrays:
    def __init__(self, source: str | Path | dict[str, Any], top_knot_policy: str):
        doc = source if isinstance(source, dict) else json.loads(Path(source).read_text())
        env = doc["envelope"]
        speed = [float(v) for v in env["speed_mps"]]
        lat, drv, brk = env["lateral_max_mps2"], env["straight_drive_ax_mps2"], env["straight_brake_ax_mps2"]
        n_valid = 0
        while n_valid < len(speed) and lat[n_valid] is not None and drv[n_valid] is not None and brk[n_valid] is not None:
            n_valid += 1
        if n_valid < 2:
            raise ValueError("fewer than two measured knots")
        v = speed[:n_valid]
        ay = [float(x) for x in lat[:n_valid]]
        dr = [max(float(x), 0.0) for x in drv[:n_valid]]
        br = [float(x) for x in brk[:n_valid]]
        if top_knot_policy == "hold_last_clip_drive":
            for i in range(n_valid, len(speed)):
                if drv[i] is None or brk[i] is None:
                    break  # never invent a straight-line value
                v.append(speed[i])
                ay.append(ay[-1])
                dr.append(max(float(drv[i]), 0.0))
                br.append(float(brk[i]))
        elif top_knot_policy != "cap_at_last_valid":
            raise ValueError("unknown top-knot policy")
        self.v = np.array(v)
        self.ay = np.array(ay)
        self.drive = np.array(dr)
        self.brake = np.array(br)
        self.v_min, self.v_max = float(self.v[0]), float(self.v[-1])

    def ay_max(self, v: np.ndarray) -> np.ndarray:
        return np.interp(v, self.v, self.ay)

    def drive_limit(self, v: np.ndarray, kappa: np.ndarray) -> np.ndarray:
        q = np.minimum(np.abs(kappa) * v**2 / self.ay_max(v), 1.0)
        return np.interp(v, self.v, self.drive) * np.sqrt(1.0 - q**2)

    def brake_limit(self, v: np.ndarray, kappa: np.ndarray) -> np.ndarray:
        q = np.minimum(np.abs(kappa) * v**2 / self.ay_max(v), 1.0)
        return np.interp(v, self.v, self.brake) * np.sqrt(1.0 - q**2)


# ---------------------------------------------------------------------------------------------------------------------
# path rebuilding
# ---------------------------------------------------------------------------------------------------------------------


def rebuild_path(line: dict[str, Any], ds_m: float) -> dict[str, np.ndarray]:
    """Path points and their curvature at the verifier's own spacing along the reference."""
    ref = np.asarray(line["reference"]["xy"], dtype=float)
    spl = PeriodicSpline(_arc_param(ref), ref)
    dense_t = np.linspace(0.0, spl.t[-1], 8 * len(ref) + 1)[:-1]
    d1 = spl.eval(dense_t, 1)
    speed = np.hypot(d1[:, 0], d1[:, 1])
    ds_dense = np.diff(np.append(dense_t, spl.t[-1]))
    s_dense = np.concatenate([[0.0], np.cumsum(0.5 * (speed + np.roll(speed, -1))[:-1] * ds_dense[:-1])])
    length = float(s_dense[-1] + 0.5 * (speed[-1] + speed[0]) * ds_dense[-1])
    n = max(int(round(length / ds_m)), 16)
    s_st = np.arange(n) * (length / n)
    t_st = np.interp(s_st, s_dense, dense_t)
    p = spl.eval(t_st)
    tang = spl.eval(t_st, 1)
    tang /= np.hypot(tang[:, 0], tang[:, 1])[:, None]
    nrm = np.column_stack([-tang[:, 1], tang[:, 0]])
    period = float(line["path"]["period_m"])
    off = offset_at(s_st * (period / length), np.asarray(line["path"]["control_points_m"]), period)
    pts = p + off[:, None] * nrm
    ps = PeriodicSpline(_arc_param(pts), pts)
    tt = ps.t[:-1]
    r1, r2 = ps.eval(tt, 1), ps.eval(tt, 2)
    sp = np.hypot(r1[:, 0], r1[:, 1])
    kappa = (r1[:, 0] * r2[:, 1] - r1[:, 1] * r2[:, 0]) / sp**3
    # arc length of each path segment (Simpson on the spline between stations)
    mid = ps.eval(0.5 * (tt + np.append(tt[1:], ps.t[-1])), 1)
    nxt = np.roll(r1, -1, axis=0)
    h = np.diff(ps.t)
    seg = h / 6.0 * (sp + 4.0 * np.hypot(mid[:, 0], mid[:, 1]) + np.hypot(nxt[:, 0], nxt[:, 1]))
    heading = np.arctan2(r1[:, 1], r1[:, 0])
    return {
        "s_ref_m": s_st, "ref_length_m": np.array(length), "offset_m": off, "xy": pts, "kappa": kappa,
        "seg_m": seg, "heading": heading,
    }


# ---------------------------------------------------------------------------------------------------------------------
# independent speed profile
# ---------------------------------------------------------------------------------------------------------------------


def _speed_cap(cap: CapabilityArrays, kappa: np.ndarray, grip: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Highest speed <= v_max with |k| v^2 <= ay_max(v); also flags nodes whose bend needs v below the lowest knot."""
    grid = np.arange(cap.v_min, cap.v_max + 1e-9, 0.02)
    ay = grip * cap.ay_max(grid)  # a style grip cap lowers the lateral limit
    out = np.empty(len(kappa))
    infeasible = np.zeros(len(kappa), dtype=bool)
    for i, k in enumerate(np.abs(kappa)):
        ok = k * grid**2 <= ay + 1e-12
        if not ok[0]:
            infeasible[i] = True
            out[i] = cap.v_min
        else:
            # the lateral condition may fail then recover as ay_max rises; the largest speed below the FIRST failure
            bad = np.nonzero(~ok)[0]
            out[i] = grid[(bad[0] - 1) if len(bad) else -1]
    return out, infeasible


def speed_profile(cap: CapabilityArrays, kappa: np.ndarray, seg_m: np.ndarray, grip: float = 1.0) -> dict[str, Any]:
    """Cyclic forward/backward profile. ``grip`` is a style's grip cap: lateral limit and drive/brake limits scaled by it."""
    n = len(kappa)
    vcap, infeasible = _speed_cap(cap, kappa, grip)
    start = int(np.argmin(vcap))
    order = (np.arange(n) + start) % n
    w = vcap**2
    # forward (drive): explicit Heun in w = v^2, starting at the slowest point where v = cap
    vf = vcap.copy()
    for k in range(n):
        i, j = order[k], order[(k + 1) % n]
        ds = seg_m[i]
        a1 = grip * cap.drive_limit(np.array([vf[i]]), kappa[[i]])[0]
        wp = vf[i] ** 2 + 2.0 * a1 * ds
        a2 = grip * cap.drive_limit(np.array([np.sqrt(wp)]), kappa[[j]])[0]
        wn = vf[i] ** 2 + ds * (a1 + a2)
        vf[j] = min(vcap[j], np.sqrt(max(wn, 0.0))) if k < n - 1 else vf[j]
    # backward (brake)
    vb = vcap.copy()
    for k in range(n):
        j = order[(-k) % n]
        i = order[(-k - 1) % n]
        ds = seg_m[i]
        b1 = grip * cap.brake_limit(np.array([vb[j]]), kappa[[j]])[0]
        wp = vb[j] ** 2 + 2.0 * b1 * ds
        b2 = grip * cap.brake_limit(np.array([np.sqrt(wp)]), kappa[[i]])[0]
        wn = vb[j] ** 2 + ds * (b1 + b2)
        vb[i] = min(vcap[i], np.sqrt(max(wn, 0.0))) if k < n - 1 else vb[i]
    v = np.minimum(vf, vb)
    t = float(np.sum(2.0 * seg_m / (v + np.roll(v, -1))))
    return {"speed_mps": v, "lap_time_s": t, "speed_cap_mps": vcap, "needs_below_lowest_knot": infeasible}


def check_profile(cap: CapabilityArrays, kappa: np.ndarray, seg_m: np.ndarray, v: np.ndarray, grip_cap: float) -> dict[str, float]:
    """Utilisation and feasibility of a given speed profile v at the verifier's nodes."""
    w = v**2
    ay = cap.ay_max(v)
    q = np.abs(kappa) * w / ay
    accel = (np.roll(w, -1) - w) / (2.0 * seg_m)
    dr = 0.5 * (cap.drive_limit(v, kappa) + np.roll(cap.drive_limit(v, kappa), -1)) * grip_cap
    br = 0.5 * (cap.brake_limit(v, kappa) + np.roll(cap.brake_limit(v, kappa), -1)) * grip_cap
    drive_excess = np.maximum(accel - dr, 0.0)
    brake_excess = np.maximum(-accel - br, 0.0)
    return {
        "lateral_utilisation_max": float(np.max(q / grip_cap)),
        "lateral_utilisation_p99": float(np.percentile(q / grip_cap, 99)),
        "drive_excess_max_mps2": float(np.max(drive_excess)),
        "brake_excess_max_mps2": float(np.max(brake_excess)),
        "speed_min_mps": float(np.min(v)),
        "speed_max_mps": float(np.max(v)),
        "below_lowest_knot_nodes": int(np.sum(v < cap.v_min - 1e-6)),
        "above_top_knot_nodes": int(np.sum(v > cap.v_max + 1e-6)),
    }


# ---------------------------------------------------------------------------------------------------------------------
# track limits with the full car envelope
# ---------------------------------------------------------------------------------------------------------------------


def boundary_margins(line: dict[str, Any], path: dict[str, np.ndarray], *, half_length_m: float | None = None) -> dict[str, float]:
    """Margin (m, positive = inside) of the car rectangle's corners to the RAW road edges.

    Margin = edge half-width at the corner's nearest raw point, minus the clearance, minus the corner's signed lateral
    distance from the raw centre line (left and right edges handled separately). ``half_length_m = 0`` checks the car's
    width only.
    """
    car = line["car"]
    hw = float(car["half_width_m"])
    hl = float(car["half_length_m"] if half_length_m is None else half_length_m)
    clearance = float(car["clearance_m"])
    raw = np.asarray(line["reference"]["raw_xy"], dtype=float)
    lw = np.asarray(line["reference"]["raw_left_w_m"], dtype=float)
    rw = np.asarray(line["reference"]["raw_right_w_m"], dtype=float)
    nraw = len(raw)
    seg_vec = np.roll(raw, -1, axis=0) - raw
    seg_len2 = np.sum(seg_vec**2, axis=1)
    xy, hd = path["xy"], path["heading"]
    n = len(xy)
    fwd = np.column_stack([np.cos(hd), np.sin(hd)])
    left = np.column_stack([-fwd[:, 1], fwd[:, 0]])
    worst_left, worst_right = np.inf, np.inf
    where_left = where_right = -1
    # corners: (forward sign, left sign); only the two outermost points per side matter but all four are checked
    # a raw-polyline search window about the station's own position (stations and raw points run the same direction)
    guess = (np.arange(n) / n * nraw).astype(int)
    win = 80
    for fs, ls in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        pts = xy + fs * hl * fwd + ls * hw * left
        for i in range(n):
            idx = (guess[i] + np.arange(-win, win + 1)) % nraw
            rel = pts[i] - raw[idx]
            tpar = np.clip(np.sum(rel * seg_vec[idx], axis=1) / seg_len2[idx], 0.0, 1.0)
            foot = raw[idx] + tpar[:, None] * seg_vec[idx]
            dist2 = np.sum((pts[i] - foot) ** 2, axis=1)
            k = int(np.argmin(dist2))
            j = idx[k]
            cross = seg_vec[j, 0] * (pts[i, 1] - foot[k, 1]) - seg_vec[j, 1] * (pts[i, 0] - foot[k, 0])
            side = float(np.sqrt(dist2[k])) * (1.0 if cross >= 0 else -1.0)  # + left of the raw centre line
            w_l = lw[j] * (1 - tpar[k]) + lw[(j + 1) % nraw] * tpar[k]
            w_r = rw[j] * (1 - tpar[k]) + rw[(j + 1) % nraw] * tpar[k]
            m_l = w_l - clearance - side
            m_r = w_r - clearance + side
            if m_l < worst_left:
                worst_left, where_left = m_l, i
            if m_r < worst_right:
                worst_right, where_right = m_r, i
    return {
        "margin_left_min_m": float(worst_left), "margin_right_min_m": float(worst_right),
        "margin_min_m": float(min(worst_left, worst_right)),
        "worst_station_left": int(where_left), "worst_station_right": int(where_right),
        "worst_s_ref_left_m": float(path["s_ref_m"][where_left]), "worst_s_ref_right_m": float(path["s_ref_m"][where_right]),
        "half_width_m": hw, "half_length_m": hl, "clearance_m": clearance,
    }


# ---------------------------------------------------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------------------------------------------------


def verify_line(
    line: dict[str, Any],
    capability: str | Path | dict[str, Any],
    *,
    top_knot_policy: str = "cap_at_last_valid",
    ds_m: float = 2.0,
    check_boundary: bool = True,
) -> dict[str, Any]:
    """Verify a line file (see spline_line.line_file). Returns numbers only; the caller applies tolerances."""
    cap = CapabilityArrays(capability, top_knot_policy)
    path = rebuild_path(line, ds_m)
    kappa, seg = path["kappa"], path["seg_m"]
    ocp = line["ocp"]
    grip_cap = float(ocp.get("grip_cap", 1.0))
    prof = speed_profile(cap, kappa, seg, grip_cap)
    # the optimiser's own profile on this fine path: w interpolated linearly in the reference arc length (its own
    # segments assume constant a_x, i.e. w linear in s along a segment)
    s_nodes = np.asarray(ocp["node_s_m"], dtype=float)
    w_nodes = np.asarray(ocp["speed_mps"], dtype=float) ** 2
    period = float(line["path"]["period_m"])
    s_q = path["s_ref_m"] * (period / float(path["ref_length_m"]))
    w_q = np.interp(s_q, np.append(s_nodes, period), np.append(w_nodes, w_nodes[0]))
    v_ocp = np.sqrt(w_q)
    out: dict[str, Any] = {
        "label": "MODELLED (independent re-evaluation on the World g-g-v export); car size and clearance ASSUMED",
        "verifier_ds_m": ds_m,
        "ocp_lap_time_s": float(ocp["lap_time_s"]),
        "verifier_lap_time_s": prof["lap_time_s"],
        "reevaluation_gap_fraction": (float(ocp["lap_time_s"]) - prof["lap_time_s"]) / float(ocp["lap_time_s"]),
        "reevaluation_gap_s": float(ocp["lap_time_s"]) - prof["lap_time_s"],
        "path_length_m": float(np.sum(seg)),
        "reference_length_verifier_m": float(path["ref_length_m"]),
        "reference_length_ocp_m": period,
        "path_curvature_abs_max": float(np.max(np.abs(kappa))),
        "needs_speed_below_lowest_knot_nodes": int(np.sum(prof["needs_below_lowest_knot"])),
        "verifier_profile_check": check_profile(cap, kappa, seg, prof["speed_mps"], grip_cap),
        "ocp_profile_on_fine_path": check_profile(cap, kappa, seg, np.maximum(v_ocp, 1e-3), grip_cap),
        "ocp_speed_profile_time_on_fine_path_s": float(np.sum(2.0 * seg / (v_ocp + np.roll(v_ocp, -1)))),
        "top_knot_policy": top_knot_policy,
    }
    if check_boundary:
        out["boundary_full_car"] = boundary_margins(line, path)
        out["boundary_width_only"] = boundary_margins(line, path, half_length_m=0.0)
    return out
