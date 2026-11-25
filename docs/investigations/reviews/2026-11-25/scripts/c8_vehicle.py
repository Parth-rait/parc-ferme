"""c8: vehicle layer beyond the point mass (MM 4.1, 4.4, 4.5, 5): an axle-level quasi-steady-state car.

World model ("axle car"), the standard reduced model of g-g-v lap simulation (Massaro and Limebeer 2021;
Lovato and Massaro 2022), kept to what public data cannot contradict:
  - mass explicit: m = dry mass + fuel;
  - per-tyre friction mu(Fz) from LibreCorsa's f12026 table (2, 4, 10 kN -> 2.065, 1.833, 1.505),
    linear between points and beyond them;
  - static weight split, aero balance, centre-of-gravity height, wheelbase, track, roll-stiffness split;
  - lateral load transfer per axle, longitudinal load transfer between axles;
  - rear-wheel drive with a traction limit; braking with ideal or fixed brake balance;
  - friction ellipse per axle.
Experiments
  E1 cornering line fitted to the axle car: bias of mu and kappa_L, with and without lateral load transfer,
     and with MM 4.4's fix (linear load sensitivity with a per-tyre prior) against the effective prior of P18.
  E2 lap time on the c7 toy circuit: point mass (MM today) vs axle car, effect of each mechanism.
  E3 mass: lap-time sensitivity to fuel mass, per-kg point mass (MM today: none), scaled point mass, axle car.
  E4 the per-wheel load-sensitivity multiplier (P31) over the prior ranges.
All parameters are ASSUMED unless an article is named; results show size and direction, not real lap times.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling scripts import under python -I
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)
import json
import math

import numpy as np

import c7_solver as base

g, rho = 9.81, 1.225
TAB_F = np.array([2000.0, 4000.0, 10000.0]); TAB_MU = np.array([2.065, 1.833, 1.505])


def mu_tyre(Fz):
    """LibreCorsa f12026 per-tyre friction, linear between and beyond its three points."""
    Fz = np.asarray(Fz, float)
    lo = TAB_MU[0] + (Fz - TAB_F[0]) * (TAB_MU[1] - TAB_MU[0]) / (TAB_F[1] - TAB_F[0])
    hi = TAB_MU[1] + (Fz - TAB_F[1]) * (TAB_MU[2] - TAB_MU[1]) / (TAB_F[2] - TAB_F[1])
    return np.where(Fz < TAB_F[1], lo, hi)


def cap(Fz):
    """Friction force a tyre can carry at load Fz (zero when unloaded)."""
    Fz = np.maximum(np.asarray(Fz, float), 0.0)
    return mu_tyre(Fz) * Fz


P = dict(m_dry=768.0,          # 724 kg + nominal tyre mass (C4.1); NTM ~44 kg ASSUMED (unpublished)
         fuel=70.0,            # race start, ASSUMED (F1's stated target, not a rule)
         wf=0.45,              # static front weight share, ASSUMED (MM toy uses rear 0.55)
         af=0.45,              # aero balance, front share of downforce, ASSUMED
         h=0.30,               # centre-of-gravity height, ASSUMED
         l=3.40,               # wheelbase, C2.3.3 maximum
         t=1.55,               # track width, both axles, ASSUMED
         lam_f=0.55,           # front share of roll stiffness (lateral load transfer), ASSUMED
         ClA=5.70, CdA_z=1.216, CdA_x=0.936,   # LibreCorsa F12026 config
         crr=0.012, eta=0.92, P_ice_kw=400.0, beta_brake=0.58)   # ASSUMED; beta = front brake share


def loads(m, v, ax, ay, prm, lat=True, lon=True):
    """Four wheel loads (FL, FR, RL, RR). ax is the load-transfer acceleration: tyre force minus rolling resistance,
    per unit mass (+ driving, - braking). By the pitch-moment balance (proof P27) that, not the net acceleration, sets
    the transfer when drag acts at the CG height (h_D = h, ASSUMED). ay is the lateral acceleration."""
    D = 0.5 * rho * prm["ClA"] * v * v
    Ff = m * g * prm["wf"] + D * prm["af"] - (m * ax * prm["h"] / prm["l"] if lon else 0.0)
    Fr = m * g * (1 - prm["wf"]) + D * (1 - prm["af"]) + (m * ax * prm["h"] / prm["l"] if lon else 0.0)
    roll = m * ay * prm["h"] if lat else 0.0
    dF = prm["lam_f"] * roll / prm["t"]; dR = (1 - prm["lam_f"]) * roll / prm["t"]
    return Ff / 2 - dF, Ff / 2 + dF, Fr / 2 - dR, Fr / 2 + dR


def axle_caps(m, v, ax, ay, prm, lat=True, lon=True):
    fl, fr, rl, rr = loads(m, v, ax, ay, prm, lat, lon)
    return cap(fl) + cap(fr), cap(rl) + cap(rr)


def ay_max(m, v, prm, lat=True):
    """Largest steady lateral acceleration both axles can carry (front needs m*ay*wf, rear m*ay*(1-wf))."""
    lo, hi = 0.0, 80.0
    for _ in range(60):
        ay = 0.5 * (lo + hi)
        cf, cr = axle_caps(m, v, 0.0, ay, prm, lat)
        ok = (m * ay * prm["wf"] <= cf) and (m * ay * (1 - prm["wf"]) <= cr)
        lo, hi = (ay, hi) if ok else (lo, ay)
    return lo


def ax_trac_max(m, v, ay, prm, lat=True, lon=True):
    """Largest net forward acceleration the rear axle can drive, with ellipse per axle (power not included)."""
    kD = 0.5 * rho * prm["CdA_x"] / m      # drag per mass; mode handled by the caller via prm
    lo, hi = -5.0, 40.0
    for _ in range(50):
        ax = 0.5 * (lo + hi)
        cf, cr = axle_caps(m, v, ax + kD * v * v, ay, prm, lat, lon)      # transfer from (F_x - F_rr)/m (P27)
        Fyr = m * ay * (1 - prm["wf"]); Fyf = m * ay * prm["wf"]
        if Fyr > cr or Fyf > cf:
            hi = ax; continue
        avail = cr * math.sqrt(max(0.0, 1 - (Fyr / cr) ** 2))
        need = m * (ax + kD * v * v + prm["crr"] * g)
        lo, hi = (ax, hi) if need <= avail else (lo, ax)
    return lo


def ab_max(m, v, ay, prm, kD, ideal=True, lat=True, lon=True):
    """Largest deceleration from tyres (both axles, ellipse per axle), drag and rolling resistance."""
    lo, hi = 0.0, 80.0
    for _ in range(50):
        a = 0.5 * (lo + hi)                            # inertial deceleration
        cf, cr = axle_caps(m, v, -(a - kD * v * v), ay, prm, lat, lon)   # transfer from (F_b + F_rr)/m (P27)
        Fyf = m * ay * prm["wf"]; Fyr = m * ay * (1 - prm["wf"])
        if Fyf > cf or Fyr > cr:
            hi = a; continue
        xf = cf * math.sqrt(max(0.0, 1 - (Fyf / cf) ** 2)); xr = cr * math.sqrt(max(0.0, 1 - (Fyr / cr) ** 2))
        Fb = m * (a - kD * v * v - prm["crr"] * g)     # braking force the tyres must carry
        if ideal:
            ok = Fb <= xf + xr
        else:
            ok = prm["beta_brake"] * Fb <= xf and (1 - prm["beta_brake"]) * Fb <= xr
        lo, hi = (a, hi) if ok else (lo, a)
    return lo


def wheel_ratio(m, v, prm):
    """P31: sum of squared wheel loads at the lateral limit, relative to four equal loads (the per-wheel multiplier
    on the whole-car load-sensitivity loss)."""
    out = []
    for x in np.atleast_1d(v):
        ay = ay_max(m, x, prm)
        Fz = np.array(loads(m, x, 0.0, ay, prm))
        Fz = np.maximum(Fz, 0.0)
        out.append(float(np.sum(Fz ** 2) / (np.sum(Fz) ** 2 / 4)))
    return np.array(out)


def lap_axle(N, prm, fuel, lat=True, lon=True, ideal=True):
    """QSS lap of the axle car on the c7 toy circuit (Heun in v^2), envelopes tabulated on (v, ay/ay_max)."""
    m = prm["m_dry"] + fuel
    vg = np.arange(5.0, 106.0, 1.0); rg = np.linspace(0.0, 1.0, 26)
    aymax = np.array([ay_max(m, v, prm, lat) for v in vg])
    kDx = 0.5 * rho * prm["CdA_x"] / m; kDz = 0.5 * rho * prm["CdA_z"] / m
    TR = np.array([[ax_trac_max(m, v, r * aymax[i], prm, lat, lon) for r in rg] for i, v in enumerate(vg)])
    BRz = np.array([[ab_max(m, v, r * aymax[i], prm, kDz, ideal, lat, lon) for r in rg] for i, v in enumerate(vg)])
    BRx = np.array([[ab_max(m, v, r * aymax[i], prm, kDx, ideal, lat, lon) for r in rg] for i, v in enumerate(vg)])
    ds = base.L_TOT / N
    k = base.kappa_exact(np.arange(N) * ds)
    straight = k < 1 / 400
    # cornering limit: largest v with v^2 k <= ay_max(v)
    vmax = np.full(N, 105.0)
    feas = vg * vg * 0  # placeholder
    for i in range(N):
        if k[i] <= 1e-6: continue
        okv = vg[vg * vg * k[i] <= aymax]
        if len(okv) == 0: vmax[i] = 5.0; continue
        if okv[-1] >= 105.0: continue
        # refine between okv[-1] and okv[-1] + 1
        lo, hi = okv[-1], okv[-1] + 1.0
        for _ in range(30):
            vm = 0.5 * (lo + hi)
            lo, hi = (vm, hi) if vm * vm * k[i] <= np.interp(vm, vg, aymax) else (lo, vm)
        vmax[i] = lo

    def interp2(T, v, r):
        v = min(max(v, vg[0]), vg[-1]); r = min(max(r, 0.0), 1.0)
        i = min(int(v - vg[0]), len(vg) - 2); fv = (v - vg[i]) / (vg[i + 1] - vg[i])
        j = min(int(r * (len(rg) - 1)), len(rg) - 2); fr = (r - rg[j]) / (rg[j + 1] - rg[j])
        return ((1 - fv) * ((1 - fr) * T[i, j] + fr * T[i, j + 1]) + fv * ((1 - fr) * T[i + 1, j] + fr * T[i + 1, j + 1]))

    def ratio(v, i):
        return v * v * k[i] / np.interp(v, vg, aymax)

    def a_fwd(v, i):
        kD = kDx if straight[i] else kDz
        a_pow = prm["eta"] * 1e3 * (prm["P_ice_kw"] + min(350.0, base.ers_cap(v * 3.6))) / (m * max(v, 1.0)) \
            - kD * v * v - prm["crr"] * g
        a_tr = interp2(TR, v, ratio(v, i)) - (kD - kDx) * v * v   # TR was built with straight-mode drag
        return min(a_pow, a_tr)

    def a_brk(v, i):
        return interp2(BRx if straight[i] else BRz, v, ratio(v, i))

    def march(acc, order):
        v = np.empty(N); v0 = vmax[order[0]]
        for _ in range(3):
            v[order[0]] = min(v0, vmax[order[0]])
            for j in range(1, N):
                ip, i = order[j - 1], order[j]
                vp = v[ip]; a1 = acc(vp, ip)
                vt = min(math.sqrt(max(vp * vp + 2 * a1 * ds, 0.01)), vmax[i])
                v[i] = min(math.sqrt(max(vp * vp + (a1 + acc(vt, i)) * ds, 0.01)), vmax[i])
            v0 = v[order[-1]]
        return v

    v = np.minimum(np.minimum(march(a_fwd, list(range(N))), march(a_brk, list(range(N - 1, -1, -1)))), vmax)
    return float(np.sum(2 * ds / (v + np.roll(v, -1)))), {"aymax_g_at": {str(int(x)): round(float(np.interp(x, vg, aymax)) / g, 3) for x in (20, 40, 60, 80)}}


def lap_pointmass(N, mu, kL_scale=1.0, P_scale=1.0, kD_scale=1.0):
    """MM 5 point mass via c7 (per-kg parameters), optionally rescaled for a different mass."""
    saved = dict(base.car)
    base.car["mu"] = mu; base.car["mu_x"] = mu
    base.car["cla_z"] = saved["cla_z"] * kL_scale; base.car["cda_z"] = saved["cda_z"] * kD_scale
    base.car["cda_x"] = saved["cda_x"] * kD_scale; base.car["P_ice_kw"] = saved["P_ice_kw"] * P_scale
    base.car["eta"] = saved["eta"]
    try:
        return base.solve(N, "heun")
    finally:
        base.car.clear(); base.car.update(saved)


if __name__ == "__main__":
    out = {}
    m0 = P["m_dry"] + P["fuel"]
    kL_true = 0.5 * rho * P["ClA"] / m0

    # ---------------- E1: cornering line fitted to the axle car (72 to 306 km/h)
    v = np.linspace(20, 85, 15)
    rows = {}
    for name, lat in (("equal tyre loads", False), ("with lateral load transfer", True)):
        ay = np.array([ay_max(m0, x, P, lat) for x in v])
        c1, c0 = np.polyfit(v * v, ay, 1)
        mu_hat = c0 / g; kL_hat = c1 / mu_hat
        rows[name] = {"mu_hat": round(mu_hat, 3), "kappa_L_hat_e-3": round(kL_hat * 1e3, 3),
                      "kappa_L_true_e-3": round(kL_true * 1e3, 3), "kappa_L_bias_%": round(100 * (kL_hat / kL_true - 1), 1),
                      "L/D_hat": round(kL_hat / (0.5 * rho * P["CdA_z"] / m0), 2), "L/D_true": round(P["ClA"] / P["CdA_z"], 2)}
    # MM 4.4 fix: a_y = (mu0 - mu1*Fz_tyre/Fz0)(g + kL v^2) with mu1 FIXED from the tyre table (per tyre, equal
    # loads), vs mu1 multiplied by the P18 factor 1 + (2 mu h / t)^2, fit (mu0, kL) by nonlinear least squares.
    ay_world = np.array([ay_max(m0, x, P, True) for x in v])
    Fz0 = 4000.0
    mu1_tyre = -(TAB_MU[2] - TAB_MU[1]) / (TAB_F[2] - TAB_F[1]) * Fz0   # local slope around 4-10 kN, per Fz0
    def fit_with_mu1(mu1):
        best = None
        for kL in np.linspace(2e-3, 7e-3, 1001):
            X = g + kL * v * v                       # load per unit mass
            Fz = m0 * X / 4                          # per tyre, equal split
            basis = X; corr = -mu1 * (Fz / Fz0) * X
            mu0 = float(np.sum((ay_world - corr) * basis) / np.sum(basis * basis))
            r = float(np.sum((ay_world - (mu0 * X + corr)) ** 2))
            if best is None or r < best[0]: best = (r, kL, mu0)
        return best
    mu_eff = 1.8
    fac = 1 + (2 * mu_eff * P["h"] / P["t"]) ** 2
    Rv = wheel_ratio(m0, v, P)                       # per-corner ratio from the actual wheel loads (P31)
    for label, mu1 in (("MM 4.4 fix, per-tyre mu1", mu1_tyre), ("MM 4.4 fix, mu1 x P18 factor", mu1_tyre * fac),
                       ("MM 4.4 fix, mu1 x per-wheel ratio R(v)", mu1_tyre * Rv)):
        r, kL, mu0 = fit_with_mu1(mu1)
        rows[label] = {"mu1": (round(mu1, 4) if np.isscalar(mu1) else [round(float(x), 4) for x in (mu1.min(), mu1.max())]),
                       "kappa_L_hat_e-3": round(kL * 1e3, 3), "kappa_L_bias_%": round(100 * (kL / kL_true - 1), 1),
                       "rms_fit_m/s2": round(math.sqrt(r / len(v)), 3)}
    rows["P18_factor_used"] = round(fac, 3)
    rows["per_wheel_R_range_at_these_corners"] = [round(float(Rv.min()), 3), round(float(Rv.max()), 3)]
    out["E1_cornering_line"] = rows

    # ---------------- E2: lap time, axle car vs MM point mass (both Heun, ds = 1 m)
    N = 3760
    t_full, info = lap_axle(N, P, P["fuel"])
    t_nolat, _ = lap_axle(N, P, P["fuel"], lat=False)
    t_nolon, _ = lap_axle(N, P, P["fuel"], lon=False)
    t_fixed, _ = lap_axle(N, P, P["fuel"], ideal=False)
    # point mass at the axle car's own effective grip at 4 kN-ish and the same per-kg aero/power at m0
    mu_pm = float(mu_tyre(m0 * g / 4))
    base.car.update(m=m0)
    t_pm = lap_pointmass(N, mu_pm)
    out["E2_lap_time_s"] = {"axle_car_full": round(t_full, 3), "no_lateral_load_transfer": round(t_nolat, 3),
                            "no_longitudinal_load_transfer": round(t_nolon, 3),
                            "fixed_brake_balance_0.58": round(t_fixed, 3),
                            f"point_mass_mu={mu_pm:.3f}_(static-load grip)": round(t_pm, 3),
                            "axle_car_ay_max_g": info["aymax_g_at"]}

    # ---------------- E3: mass sensitivity (race start 70 kg vs near-empty 0.7 kg)
    tA, _ = lap_axle(N, P, 70.0); tB, _ = lap_axle(N, P, 0.7)
    s_axle = (tA - tB) / 69.3
    # per-kg point mass with no mass dependence: identical lap by construction
    # scaled point mass: P/m, CdA/m, ClA/m scale with m_ref/m; mu*g unchanged
    mA, mB = P["m_dry"] + 70.0, P["m_dry"] + 0.7
    base.car.update(m=mA); tpA = lap_pointmass(N, mu_pm)
    base.car.update(m=mB); tpB = lap_pointmass(N, mu_pm)
    base.car.update(m=800.0)
    s_pm = (tpA - tpB) / 69.3
    out["E3_mass"] = {"axle_car_s_per_kg": round(s_axle, 4), "scaled_point_mass_s_per_kg": round(s_pm, 4),
                      "per_kg_point_mass_s_per_kg": 0.0,
                      "toy_lap_s": round(tA, 2),
                      "rule_of_thumb_scaled_to_this_lap_s_per_kg": round(0.03 * tA / 90.0, 4),
                      "note": "rule of thumb 0.03 s/kg on a 90 s lap, scaled by lap time; a cross-check of order only"}
    # ---------------- E4: the per-wheel multiplier over the prior ranges (fixes the P18 equal-load shortcut)
    import itertools
    Rs = []
    for h_, t_, lf_, wf_ in itertools.product((0.25, 0.30, 0.35), (1.50, 1.55, 1.60), (0.45, 0.55, 0.65), (0.42, 0.45, 0.48)):
        q = dict(P, h=h_, t=t_, lam_f=lf_, wf=wf_)
        Rs.append(wheel_ratio(m0, np.array([25.0, 50.0, 80.0]), q))
    Rs = np.array(Rs)
    out["E4_per_wheel_multiplier"] = {"prior_grid": "h 0.25-0.35 m, t 1.50-1.60 m, roll split front 0.45-0.65, weight front 0.42-0.48",
                                      "R_at_90kmh": [round(float(Rs[:, 0].min()), 3), round(float(Rs[:, 0].max()), 3)],
                                      "R_at_180kmh": [round(float(Rs[:, 1].min()), 3), round(float(Rs[:, 1].max()), 3)],
                                      "R_at_288kmh": [round(float(Rs[:, 2].min()), 3), round(float(Rs[:, 2].max()), 3)],
                                      "equal-load P18 value at mu 1.8, h 0.30, t 1.55": round(fac, 3)}
    print(json.dumps(out, indent=1))
    json.dump(out, open(RESULTS / "c8_vehicle.json", "w"), indent=1)
