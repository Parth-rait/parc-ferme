"""c7: QSS lap solver convergence with step-independent geometry (MM 5).

The c3 toy circuit rounded each segment to a whole number of steps, so the track length changed with the
step (3,757 to 3,760 m) and the convergence study mixed geometry with integration error. Here the
curvature kappa(s) is defined once, analytically, and only sampled at the step. Three integrators:
  euler      explicit Euler in v^2 (the old spec)
  heun       Heun in v^2, corrector evaluated at the unclamped predictor (the c3 code)
  heun_c     Heun in v^2, predictor clamped to the cornering limit before the corrector (consistent)
Reference: Richardson-free; the finest grid of the best scheme, with the observed spread reported.
"""
import json
import math
import sys

import numpy as np
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


g, rho_air = 9.81, 1.225
car = dict(m=800.0, P_ice_kw=400.0, P_k_kw=350.0, eta=0.92, cda_z=1.216, cda_x=0.936, cla_z=5.70,
           mu=1.8, mu_x=1.8, rear_w=0.55, rear_aero=0.55, crr=0.012)          # c3 toy car (ASSUMED)
SEGS = [(800, None), (math.pi * 15, 15), (500, None), (math.pi / 2 * 60, 60), (350, None),
        (math.pi / 2 * 220, 220), (450, None), (math.pi / 2 * 35, 35), (700, None),
        (math.pi / 3 * 110, 110), (300, None)]
L_TOT = sum(L for L, _ in SEGS)


def kappa_exact(s):
    """Curvature of the toy circuit, box-smoothed over 10 m (analytic convolution of a step profile)."""
    s = np.asarray(s, float) % L_TOT
    edges = np.cumsum([0.0] + [L for L, _ in SEGS])
    kap = np.array([0.0 if R is None else 1.0 / R for _, R in SEGS])
    w = 10.0
    out = np.zeros_like(s)
    for j in range(len(SEGS)):                       # integral of the step over [s - w/2, s + w/2] / w
        for shift in (-L_TOT, 0.0, L_TOT):
            a, b = edges[j] + shift, edges[j + 1] + shift
            lo = np.maximum(s - w / 2, a); hi = np.minimum(s + w / 2, b)
            out += kap[j] * np.clip(hi - lo, 0, None) / w
    return out


def ers_cap(vk):
    if vk < 340: return min(350.0, 1800 - 5 * vk)
    if vk < 345: return 6900 - 20 * vk
    return 0.0


def P_wheel(v):
    return car["eta"] * 1e3 * (car["P_ice_kw"] + min(car["P_k_kw"], ers_cap(v * 3.6)))


def solve(N, scheme, traction=True, ellipse=True, lt_factor=1.0):
    ds = L_TOT / N
    s = np.arange(N) * ds
    k = kappa_exact(s)
    m, mu, mux = car["m"], car["mu"], car["mu_x"]
    kDz = rho_air * car["cda_z"] / (2 * m); kDx = rho_air * car["cda_x"] / (2 * m)
    kL = rho_air * car["cla_z"] / (2 * m)
    kD = np.where(k < 1 / 400, kDx, kDz)
    vmax = np.full(N, 120.0)
    den = k - mu * kL
    vmax[den > 0] = np.sqrt(mu * g / den[den > 0])

    def e_fac(v, i):
        if not ellipse: return 1.0
        r = min(1.0, v * v * k[i] / (mu * (g + kL * v * v)))
        return math.sqrt(max(0.0, 1 - r * r))

    def a_fwd(v, i):
        a = P_wheel(v) / (m * max(v, 1.0))
        if traction:
            a = min(a, lt_factor * mux * (g * car["rear_w"] + kL * car["rear_aero"] * v * v) * e_fac(v, i))
        return a - kD[i] * v * v - car["crr"] * g

    def a_brk(v, i):
        return mux * (g + kL * v * v) * e_fac(v, i) + kD[i] * v * v + car["crr"] * g

    def march(acc, order):
        v = np.empty(N); v0 = vmax[order[0]]
        for _ in range(3):
            v[order[0]] = min(v0, vmax[order[0]])
            for j in range(1, N):
                ip, i = order[j - 1], order[j]
                vp = v[ip]
                a1 = acc(vp, ip)
                if scheme == "euler":
                    v2 = vp * vp + 2 * a1 * ds
                else:
                    vt = math.sqrt(max(vp * vp + 2 * a1 * ds, 0.01))
                    if scheme == "heun_c":
                        vt = min(vt, vmax[i])
                    v2 = vp * vp + (a1 + acc(vt, i)) * ds
                v[i] = min(math.sqrt(max(v2, 0.01)), vmax[i])
            v0 = v[order[-1]]
        return v

    v = np.minimum(np.minimum(march(a_fwd, list(range(N))), march(a_brk, list(range(N - 1, -1, -1)))), vmax)
    return float(np.sum(2 * ds / (v + np.roll(v, -1))))


if __name__ == "__main__":
    fine = "--fine" in sys.argv
    Ns = [470, 940, 1880, 3760, 7520, 15040, 30080] + ([60160] if fine else [])
    res = {"track_length_m": L_TOT}
    for sch in ("euler", "heun", "heun_c"):
        ts = [solve(N, sch) for N in Ns]
        d = [ts[i] - ts[i + 1] for i in range(len(ts) - 1)]
        p = [round(math.log2(abs(d[i] / d[i + 1])), 2) if d[i + 1] != 0 else None for i in range(len(d) - 1)]
        res[sch] = {"ds_m": [round(L_TOT / N, 4) for N in Ns], "lap_s": [round(x, 4) for x in ts],
                    "change_per_halving_s": [round(x, 4) for x in d], "observed_order": p}
    print(json.dumps(res, indent=1))
    json.dump(res, open(RESULTS / "c7_solver.json", "w"), indent=1)
