"""W7 reduced point-mass lap model: a closed-form test oracle, not the Lab's solver and not a car model.

Used by tests/lab/test_w7_metamorphic.py so that the metamorphic suite runs before the W5 ideal-driver
solver is accepted and before any World-fitted tyre or thermal model exists (W6). Every parameter default
is ASSUMED and is a property of this oracle only; no number here is a World output or a Pirelli value.

Model (all SI):
  * lateral limit      G(v)     = mu * grip * (g + F * v^2 / m)      (F: downforce coefficient, N per (m/s)^2)
  * lateral demand     a_y      = v^2 * |kappa|                      (kappa: curvature, 1/m)
  * traction limit     a_x,tr   = sqrt(G^2 - a_y^2)                  (friction circle)
  * power limit        a_x,pw   = P / (m v) - 0.5 rho CdA v^2 / m    (wheel power P)
  * drive accel        a_x      = min(a_x,tr, a_x,pw)
  * brake decel        a_b      = sqrt(max(G^2 - a_y^2, 0))          (drag ignored: conservative)

A closed lap is solved by forward (drive) and backward (brake) sweeps on the node grid until the speed
profile stops changing: the maximal feasible profile, the same construction as the Lab's QSS (D09).
Segment updates are end-point (implicit in the unknown speed), solved by bisection. The sweep is then
monotone in every parameter (greatest fixed point), so lap time and wear are monotone in grip and mass.
The discretisation error is O(ds) and is tested against closed forms.

The style grip cap of styles.py enters as `grip` (0 < grip <= 1): it scales the lateral and the
longitudinal limits, i.e. a constraint on the share of grip used, never a lap-time offset (D14).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

GRAVITY_MPS2 = 9.81
AIR_DENSITY_KG_M3 = 1.225
# Numerical ceiling on the lateral speed cap (ASSUMED). It does not bind on the test tracks.
V_CEILING_MPS = 150.0


@dataclass(frozen=True)
class PointMassCar:
    mass_kg: float = 769.0  # ASSUMED: owner value ASSUMED_VEHICLE_MASS, not a World export
    mu: float = 1.6  # ASSUMED peak friction of this oracle; not a World or tyre value
    power_w: float = 800e3  # ASSUMED wheel power of this oracle
    downforce_coeff: float = 3.675  # ASSUMED: N per (m/s)^2, 0.5 * rho * S * CL with S 1.5 m2, CL 4
    drag_area_m2: float = 0.9  # ASSUMED CdA

    def __post_init__(self) -> None:
        if self.mass_kg <= 0 or self.mu <= 0 or self.power_w <= 0:
            raise ValueError("mass, mu and power must be positive")
        if self.downforce_coeff < 0 or self.drag_area_m2 < 0:
            raise ValueError("downforce and drag area must be non-negative")

    def with_(self, **changes) -> PointMassCar:
        return replace(self, **changes)


@dataclass(frozen=True)
class PointMassLap:
    time_s: float
    speed_mps: np.ndarray
    accel_mps2: np.ndarray  # longitudinal, per node (from the speed profile)
    utilisation: np.ndarray  # a_y over the full (uncapped) lateral limit, per node
    wear_proxy: float  # mean over the lap of utilisation^2: ASSUMED stand-in for sliding work
    converged: bool


def lateral_limit(car: PointMassCar, v: np.ndarray | float, grip: float = 1.0) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return car.mu * grip * (GRAVITY_MPS2 + car.downforce_coeff * v**2 / car.mass_kg)


def lateral_speed_cap(car: PointMassCar, kappa_abs: np.ndarray, grip: float = 1.0) -> np.ndarray:
    """Closed-form largest v with v^2 |kappa| <= mu grip (g + F v^2 / m), capped at V_CEILING_MPS."""
    kappa = np.abs(np.asarray(kappa_abs, dtype=float))
    denom = kappa - car.mu * grip * car.downforce_coeff / car.mass_kg
    out = np.full(kappa.shape, V_CEILING_MPS)
    bounded = denom > 0
    out[bounded] = np.minimum(np.sqrt(car.mu * grip * GRAVITY_MPS2 / denom[bounded]), V_CEILING_MPS)
    return out


def drive_accel(car: PointMassCar, v: float, kappa_abs: float, grip: float = 1.0) -> float:
    v = max(float(v), 1.0)
    ay = v * v * abs(kappa_abs)
    g_cap = float(lateral_limit(car, v, grip))
    traction = np.sqrt(max(g_cap * g_cap - ay * ay, 0.0))
    power = (
        car.power_w / (car.mass_kg * v)
        - 0.5 * AIR_DENSITY_KG_M3 * car.drag_area_m2 * v * v / car.mass_kg
    )
    return float(min(traction, power))


def brake_accel(car: PointMassCar, v: float, kappa_abs: float, grip: float = 1.0) -> float:
    v = max(float(v), 1.0)
    ay = v * v * abs(kappa_abs)
    g_cap = float(lateral_limit(car, v, grip))
    return float(np.sqrt(max(g_cap * g_cap - ay * ay, 0.0)))


def _reach_forward(car, v_i, v_j, ds_ij, kappa_j, grip):
    """Largest u <= v_j with u^2 - v_i^2 <= 2 ds a_drive(u) (end-point drive step, solved for u).

    h(u) = u^2 - 2 ds a(u) is increasing on the speeds used here (a falls faster than u^2 grows, since
    ds * |a'| stays well below u on the test grids), so the feasible set is [0, c] and c = h^-1(v_i^2).
    Evaluating the drive limit at the unknown end speed, not at the start speed, is what makes the
    reach non-decreasing in v_i and in grip, so the sweep stays monotone (no sqrt-slope reversal at the cap).
    """
    target = v_i * v_i

    def h(u: float) -> float:
        return u * u - 2.0 * ds_ij * drive_accel(car, u, kappa_j, grip)

    if h(v_j) <= target:
        return v_j
    lo, hi = 0.0, v_j
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if h(mid) <= target:
            lo = mid
        else:
            hi = mid
    return lo


def _reach_backward(car, v_j, v_i, ds_ij, kappa_i, grip):
    """Largest u <= v_i with u^2 - 2 ds b(u) <= v_j^2 (end-point braking step, solved for u); same monotonicity."""
    target = v_j * v_j

    def k(u: float) -> float:
        return u * u - 2.0 * ds_ij * brake_accel(car, u, kappa_i, grip)

    if k(v_i) <= target:
        return v_i
    lo, hi = 0.0, v_i
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if k(mid) <= target:
            lo = mid
        else:
            hi = mid
    return lo


def _forward(car, v, ds, kappa_abs, grip):
    """One pass around the loop (two laps, so the wrap-around is seen): v_j <- reach from v_i."""
    n = len(v)
    for k in range(2 * n):
        i = k % n
        j = (i + 1) % n
        v[j] = _reach_forward(car, v[i], v[j], ds[i], kappa_abs[j], grip)


def _backward(car, v, ds, kappa_abs, grip):
    """One pass against the direction of travel (two laps): v_i <- braking reach from v_j."""
    n = len(v)
    for k in range(2 * n):
        j = (-k) % n
        i = (j - 1) % n
        v[i] = _reach_backward(car, v[j], v[i], ds[i], kappa_abs[i], grip)


def lap(
    car: PointMassCar,
    ds_m: np.ndarray,
    kappa_per_m: np.ndarray,
    *,
    grip: float = 1.0,
    sweeps: int = 400,
    tol_mps: float = 1e-9,
) -> PointMassLap:
    """Lap time and the maximal feasible speed profile on a closed loop of nodes."""
    if not 0 < grip <= 1:
        raise ValueError("grip must be in (0, 1]")
    ds = np.asarray(ds_m, dtype=float)
    kappa_abs = np.abs(np.asarray(kappa_per_m, dtype=float))
    if ds.ndim != 1 or ds.shape != kappa_abs.shape or len(ds) < 3 or np.any(ds <= 0):
        raise ValueError("ds_m and kappa_per_m must be matching 1D arrays, length >= 3, ds > 0")
    # Greatest fixed point from the lateral cap: every update only lowers a speed, so the iteration is
    # monotone and its limit is feasible for drive, brake and lateral limits at every node.
    vcap = lateral_speed_cap(car, kappa_abs, grip)
    v = vcap.copy()
    converged = False
    for _ in range(sweeps):
        before = v.copy()
        _forward(car, v, ds, kappa_abs, grip)
        _backward(car, v, ds, kappa_abs, grip)
        if np.max(np.abs(v - before)) <= tol_mps:
            converged = True
            break
    nxt = np.roll(v, -1)
    dt = 2.0 * ds / np.maximum(v + nxt, 1e-9)
    accel = (nxt**2 - v**2) / (2.0 * ds)
    util = v**2 * kappa_abs / lateral_limit(car, v, 1.0)
    wear = float(np.sum(util**2 * ds) / np.sum(ds))
    return PointMassLap(
        time_s=float(np.sum(dt)),
        speed_mps=v,
        accel_mps2=accel,
        utilisation=util,
        wear_proxy=wear,
        converged=converged,
    )


def oval(straight_m: float = 300.0, radius_m: float = 60.0, nodes: int = 1200):
    """A closed oval: two straights and two semicircles of equal radius, equal node spacing.

    Returns (ds_m, kappa_per_m). The node count is fixed, so every car sees the same grid.
    """
    if straight_m < 0 or radius_m <= 0 or nodes < 8:
        raise ValueError("straight_m >= 0, radius_m > 0, nodes >= 8")
    length = 2.0 * straight_m + 2.0 * np.pi * radius_m
    ds = length / nodes
    s = (np.arange(nodes) + 0.5) * ds
    arc_start = straight_m
    arc_mid = straight_m + np.pi * radius_m
    arc_end = 2.0 * straight_m + np.pi * radius_m
    kappa = np.zeros(nodes)
    in_arc = ((s >= arc_start) & (s < arc_mid)) | ((s >= arc_end) & (s < length))
    kappa[in_arc] = 1.0 / radius_m
    return np.full(nodes, ds), kappa


def circle(radius_m: float = 60.0, nodes: int = 600):
    """A constant-curvature closed loop (skidpad)."""
    length = 2.0 * np.pi * radius_m
    return np.full(nodes, length / nodes), np.full(nodes, 1.0 / radius_m)


def skidpad_lap_closed_form(car: PointMassCar, radius_m: float, grip: float = 1.0) -> float:
    """Exact lap time on a circle of radius R: 2 pi R / v with v^2 / R = mu grip (g + F v^2 / m)."""
    v = float(lateral_speed_cap(car, np.array([1.0 / radius_m]), grip)[0])
    return 2.0 * np.pi * radius_m / v


def straight_forward(car: PointMassCar, v0: float, ds_m: float, n: int) -> np.ndarray:
    """Forward-only, power-limited straight with no drag: returns the speed at each of n+1 nodes."""
    v = np.empty(n + 1)
    v[0] = v0
    for i in range(n):
        a = drive_accel(car, v[i], 0.0, 1.0)
        v[i + 1] = np.sqrt(max(v[i] ** 2 + 2.0 * a * ds_m, 0.0))
    return v


def straight_closed_form_speed(car: PointMassCar, v0: float, x_m: float) -> float:
    """Power-limited, drag-free straight with the lateral limit slack: v^3 = v0^3 + 3 P x / m."""
    return float((v0**3 + 3.0 * car.power_w * x_m / car.mass_kg) ** (1.0 / 3.0))
