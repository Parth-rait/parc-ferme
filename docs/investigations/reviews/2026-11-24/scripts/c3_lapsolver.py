"""Check 3: the quasi-steady-state lap solver (MATHEMATICAL_MODEL 5, LLD 3.1).

Compares on a toy circuit with LibreCorsa-like 2026 parameters:
  S0  the spec as written: pure lateral limit, a_x = P/(m v) - drag - rolling, pure braking envelope
  S1  S0 + traction limit on the driven (rear) axle
  S2  S1 + friction ellipse (combined slip) on traction and braking
and the discretisation order of explicit Euler in v^2 (spec) against Heun (RK2).
Also: 2026 top speed with the C5.2.8 ERS-K speed taper vs a constant-power car vs LibreCorsa's LC26 taper.
"""
import json
import math

import numpy as np
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


g, rho = 9.81, 1.225
car = dict(m=800.0,               # 724 kg + nominal tyres (~46) + ~30 kg fuel: assumption
           P_ice_kw=400.0,        # ~540 hp ICE: public figure, approximate
           P_k_kw=350.0,          # C5.2.7
           eta=0.92,              # driveline efficiency: assumption
           cda_z=1.216, cda_x=1.216 - 0.28,   # LibreCorsa F12026 config (Z-mode, X-mode delta)
           cla_z=5.70,            # LibreCorsa F12026 config
           mu=1.8, mu_x=1.8,      # LibreCorsa peak mu ~1.83 at 4 kN
           rear_w=0.55, rear_aero=0.55, crr=0.012)


def track(ds):
    # (length m, radius m or None) segments; corners joined by straights
    segs = [(800, None), (math.pi * 15, 15), (500, None), (math.pi / 2 * 60, 60), (350, None),
            (math.pi / 2 * 220, 220), (450, None), (math.pi / 2 * 35, 35), (700, None),
            (math.pi / 3 * 110, 110), (300, None)]
    k = []
    for L, R in segs:
        n = max(1, int(round(L / ds)))
        k += [0.0 if R is None else 1.0 / R] * n
    k = np.array(k)
    # light smoothing so curvature ramps over ~10 m (a real line has transitions)
    w = max(1, int(10 / ds))
    k = np.convolve(np.r_[k[-w:], k, k[:w]], np.ones(w) / w, mode="same")[w:-w]
    return k


def ers_k_cap_kw(v_kmh, overtake=False):
    # FIA 2026 Technical Regulations C5.2.8 (Issue 17): (i) normal, (ii) overtake
    if overtake:
        return max(0.0, min(350.0, 7100 - 20 * v_kmh)) if v_kmh < 355 else 0.0
    if v_kmh < 340:
        return min(350.0, 1800 - 5 * v_kmh)
    if v_kmh < 345:
        return 6900 - 20 * v_kmh
    return 0.0


def librecorsa_lc26_cap_kw(v_kmh, overtake=False):
    start = 337 if overtake else 290
    if v_kmh <= start: return 350.0
    if v_kmh >= 355: return 0.0
    return 350.0 * (355 - v_kmh) / (355 - start)


def P_wheel(v, taper=ers_k_cap_kw):
    vk = v * 3.6
    return car["eta"] * 1e3 * (car["P_ice_kw"] + min(car["P_k_kw"], taper(vk)))


def solve(ds, traction=False, ellipse=False, scheme="euler", taper=ers_k_cap_kw):
    k = track(ds)
    m, mu, mux = car["m"], car["mu"], car["mu_x"]
    kD_z = rho * car["cda_z"] / (2 * m); kD_x = rho * car["cda_x"] / (2 * m)
    kL = rho * car["cla_z"] / (2 * m)
    kD = np.where(k < 1 / 400, kD_x, kD_z)          # straight mode where curvature is low
    vmax = np.full_like(k, 120.0)
    den = k - mu * kL
    lim = den > 0
    vmax[lim] = np.sqrt(mu * g / den[lim])
    ay_max = lambda v: mu * (g + kL * v * v)

    def a_fwd(v, i):
        a = P_wheel(v, taper) / (m * max(v, 1.0))
        if traction:
            trac = mux * (g * car["rear_w"] + kL * car["rear_aero"] * v * v)
            if ellipse:
                r = min(1.0, (v * v * k[i]) / ay_max(v))
                trac *= math.sqrt(max(0.0, 1 - r * r))
            a = min(a, trac)
        return a - kD[i] * v * v - car["crr"] * g

    def a_brk(v, i):
        a = mux * (g + kL * v * v)
        if ellipse:
            r = min(1.0, (v * v * k[i]) / ay_max(v))
            a *= math.sqrt(max(0.0, 1 - r * r))
        return a + kD[i] * v * v + car["crr"] * g

    def march(acc, order):
        n = len(k); v = np.empty(n)
        v0 = vmax[order[0]]
        for _ in range(3):                      # flying lap: wrap around until start speed settles
            v[order[0]] = min(v0, vmax[order[0]])
            for j in range(1, n):
                i_prev, i = order[j - 1], order[j]
                vp = v[i_prev]
                if scheme == "euler":
                    v2 = vp * vp + 2 * acc(vp, i_prev) * ds
                else:                           # Heun in v^2
                    a1 = acc(vp, i_prev)
                    vt = math.sqrt(max(vp * vp + 2 * a1 * ds, 0.01))
                    a2 = acc(vt, i)
                    v2 = vp * vp + (a1 + a2) * ds
                v[i] = min(math.sqrt(max(v2, 0.01)), vmax[i])
            v0 = v[order[-1]]
        return v

    n = len(k)
    vf = march(a_fwd, list(range(n)))
    vb = march(a_brk, list(range(n - 1, -1, -1)))
    v = np.minimum(np.minimum(vf, vb), vmax)
    t = float(np.sum(2 * ds / (v + np.roll(v, -1))))
    return t, v, k


out = {}
t0, v0_, k0 = solve(1.0)
t1, v1_, _ = solve(1.0, traction=True)
t2, v2_, _ = solve(1.0, traction=True, ellipse=True)
out["lap_time_s"] = {"S0_spec": round(t0, 3), "S1_traction": round(t1, 3), "S2_traction_ellipse": round(t2, 3)}
out["S0_minus_S2_s"] = round(t0 - t2, 3)
i_hp = int(np.argmin(v0_))
out["exit_of_slowest_corner"] = {"vmin_kmh": round(v0_[i_hp] * 3.6, 1),
                                 "speed_100m_after_kmh": {"S0": round(v0_[i_hp + 100] * 3.6, 1), "S1": round(v1_[i_hp + 100] * 3.6, 1),
                                                          "S2": round(v2_[i_hp + 100] * 3.6, 1)}}
# implied longitudinal g just after the apex in S0
vv = v0_[i_hp + 5]
out["S0_accel_5m_after_apex_g"] = round(P_wheel(vv) / (car["m"] * vv) / g, 2)
out["traction_limit_there_g"] = round(car["mu_x"] * (g * car["rear_w"] + rho * car["cla_z"] / (2 * car["m"]) * car["rear_aero"] * vv * vv) / g, 2)

# convergence: explicit Euler (spec) vs Heun, reference Heun at ds = 0.125 m
ref, _, _ = solve(0.125, traction=True, ellipse=True, scheme="heun")
conv = []
for ds in (8, 4, 2, 1, 0.5):
    te, _, _ = solve(ds, traction=True, ellipse=True, scheme="euler")
    th, _, _ = solve(ds, traction=True, ellipse=True, scheme="heun")
    conv.append({"ds_m": ds, "euler_err_s": round(te - ref, 4), "heun_err_s": round(th - ref, 4)})
out["convergence_vs_ref"] = conv

# top speed: P_wheel(v) = m kD_x v^3 + crr m g v on a long straight
def vtop(taper, overtake=False):
    m = car["m"]; kDx = rho * car["cda_x"] / (2 * m)
    f = lambda v: car["eta"] * 1e3 * (car["P_ice_kw"] + min(350.0, taper(v * 3.6, overtake))) - m * (kDx * v ** 3 + car["crr"] * g * v)
    lo, hi = 30.0, 150.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return lo * 3.6
const = lambda v, o=False: 350.0
out["top_speed_kmh_x_mode"] = {"constant_750kW": round(vtop(const), 1), "FIA_C5.2.8_normal": round(vtop(ers_k_cap_kw), 1),
                               "FIA_C5.2.8_overtake": round(vtop(ers_k_cap_kw, True), 1),
                               "LibreCorsa_LC26_normal": round(vtop(librecorsa_lc26_cap_kw), 1),
                               "LibreCorsa_LC26_overtake": round(vtop(librecorsa_lc26_cap_kw, True), 1)}
out["ers_cap_kw_at"] = {f"{v}": {"FIA": ers_k_cap_kw(v), "LibreCorsa_LC26": round(librecorsa_lc26_cap_kw(v), 1)} for v in (300, 320, 340, 345, 350)}
tl, _, _ = solve(1.0, traction=True, ellipse=True, taper=librecorsa_lc26_cap_kw)
out["lap_time_FIA_vs_LibreCorsa_taper_s"] = round(tl - t2, 3)
print(json.dumps(out, indent=1))
json.dump(out, open(RESULTS / "c3.json", "w"), indent=1)
