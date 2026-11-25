"""Parc Ferme, comparison of MATHEMATICAL_MODEL.md (MM) with Mechanical Engineering Review Part 1 rev. 2 (Part 1),
24 Nov 2026, kept here because the third pass cites it. Section A used the c3 geometry, whose length changes with the
step; c7 supersedes it. Sections C to F back statements in MM 4.4 and in README.md (S3b split, apex scatter,
identifiability of a power-law load sensitivity, the windowed-fit noise floor). Self-contained; touches no project file.

Run:   pip install numpy scipy   then   python numeric_checks.py [--fine]   (writes ../results/numeric_checks.json)
       a few seconds; --fine adds the 0.0625 m solver run (slower).

Sections
  A  Lap solver on a toy circuit (the review's c3 solver): Euler vs Heun convergence and observed order (MM 5)
  B  Traction limit with longitudinal load transfer (MM 4.1, line 362)
  C  Part 1 S3b: sampling loss vs filter loss
  D  Averaged racing line: apex scatter flattens peak curvature (Part 1 3.2, MM 4.7)
  E  Identifiability of tyre load sensitivity from apex speeds (Part 1 5.4, MM 4.4)
  F  Speed quantisation: per-sample scatter vs a 5 s windowed fit (Part 1 S1, S10)
  G  Stop-count examples (MM 3.5), SC prior (MM 3.6), Prais-Winsten prior inflation (MM 3.1)
Every input marked ASSUMED is an assumption, not a measurement.
"""
import json
import math
import sys

import numpy as np
from scipy.signal import savgol_filter
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


g, rho_air = 9.81, 1.225
rng = np.random.default_rng(7)
out = {}

# ----------------------------------------------------------------------------- A, B: lap solver
car = dict(m=800.0,                     # ASSUMED: 724 kg + nominal tyres (~46) + ~30 kg fuel
           P_ice_kw=400.0,              # ASSUMED: ~540 hp ICE, approximate public figure
           P_k_kw=350.0,                # C5.2.7 ERS-K maximum
           eta=0.92,                    # ASSUMED driveline efficiency
           cda_z=1.216, cda_x=1.216 - 0.28,   # LibreCorsa F12026 config: cornering mode, straight-line mode
           cla_z=5.70,                  # LibreCorsa F12026 config
           mu=1.8, mu_x=1.8,            # ASSUMED, near LibreCorsa's peak mu at 4 kN
           rear_w=0.55, rear_aero=0.55, crr=0.012)  # ASSUMED


def track(ds):
    """Toy circuit: (length m, radius m or None) segments, curvature smoothed over ~10 m."""
    segs = [(800, None), (math.pi * 15, 15), (500, None), (math.pi / 2 * 60, 60), (350, None),
            (math.pi / 2 * 220, 220), (450, None), (math.pi / 2 * 35, 35), (700, None),
            (math.pi / 3 * 110, 110), (300, None)]
    k = []
    for L, R in segs:
        n = max(1, int(round(L / ds)))
        k += [0.0 if R is None else 1.0 / R] * n
    k = np.array(k)
    w = max(1, int(10 / ds))
    return np.convolve(np.r_[k[-w:], k, k[:w]], np.ones(w) / w, mode="same")[w:-w]


def ers_k_cap_kw(v_kmh):
    """FIA 2026 Technical Regulations C5.2.8(i), normal deployment."""
    if v_kmh < 340:
        return min(350.0, 1800 - 5 * v_kmh)
    if v_kmh < 345:
        return 6900 - 20 * v_kmh
    return 0.0


def P_wheel(v):
    return car["eta"] * 1e3 * (car["P_ice_kw"] + min(car["P_k_kw"], ers_k_cap_kw(v * 3.6)))


def solve(ds, traction=False, ellipse=False, scheme="euler", lt_factor=1.0):
    """Quasi-steady-state lap time. lt_factor multiplies the rear traction limit:
    1/(1 - mu_x h / l) adds longitudinal load transfer (proof P13)."""
    k = track(ds)
    m, mu, mux = car["m"], car["mu"], car["mu_x"]
    kD_z = rho_air * car["cda_z"] / (2 * m); kD_x = rho_air * car["cda_x"] / (2 * m)
    kL = rho_air * car["cla_z"] / (2 * m)
    kD = np.where(k < 1 / 400, kD_x, kD_z)
    vmax = np.full_like(k, 120.0)
    den = k - mu * kL
    lim = den > 0
    vmax[lim] = np.sqrt(mu * g / den[lim])
    ay_max = lambda v: mu * (g + kL * v * v)

    def a_fwd(v, i):
        a = P_wheel(v) / (m * max(v, 1.0))
        if traction:
            trac = lt_factor * mux * (g * car["rear_w"] + kL * car["rear_aero"] * v * v)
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
        for _ in range(3):                       # flying lap: wrap until the start speed settles
            v[order[0]] = min(v0, vmax[order[0]])
            for j in range(1, n):
                ip, i = order[j - 1], order[j]
                vp = v[ip]
                if scheme == "euler":
                    v2 = vp * vp + 2 * acc(vp, ip) * ds
                else:                            # Heun (RK2) in v^2
                    a1 = acc(vp, ip)
                    vt = math.sqrt(max(vp * vp + 2 * a1 * ds, 0.01))
                    v2 = vp * vp + (a1 + acc(vt, i)) * ds
                v[i] = min(math.sqrt(max(v2, 0.01)), vmax[i])
            v0 = v[order[-1]]
        return v

    n = len(k)
    v = np.minimum(np.minimum(march(a_fwd, list(range(n))), march(a_brk, list(range(n - 1, -1, -1)))), vmax)
    return float(np.sum(2 * ds / (v + np.roll(v, -1))))


steps = [8, 4, 2, 1, 0.5, 0.25, 0.125] + ([0.0625] if "--fine" in sys.argv else [])
conv = {}
for scheme in ("euler", "heun"):
    ts = [solve(h, traction=True, ellipse=True, scheme=scheme) for h in steps]
    d = [ts[i] - ts[i + 1] for i in range(len(ts) - 1)]
    p = [round(math.log2(abs(d[i] / d[i + 1])), 2) for i in range(len(d) - 1)]
    conv[scheme] = {"lap_s": dict(zip(map(str, steps), [round(x, 4) for x in ts])),
                    "change_per_halving_s": [round(x, 4) for x in d], "observed_order": p}
conv["track_length_m"] = {str(h): round(len(track(h)) * h, 2) for h in (8, 1, 0.125)}
conv["note"] = ("Order 2 would show as 2.0 throughout. The min() clamps and the ellipse square root make the "
                "equations non-smooth, so the order collapses below about 0.5 m and the two schemes settle "
                "about 0.005 s apart. Track length also changes with step size.")
out["A_solver_convergence"] = conv

s0 = solve(0.5, scheme="heun")
s2 = solve(0.5, traction=True, ellipse=True, scheme="heun")
lt = {"S0_no_traction_limit_s": round(s0, 3), "MM_traction_and_ellipse_s": round(s2, 3)}
for h_cg in (0.25, 0.30, 0.35):                 # ASSUMED centre-of-gravity heights
    fac = 1 / (1 - car["mu_x"] * h_cg / 3.4)    # l = 3.4 m, C2.3.3 maximum wheelbase
    t = solve(0.5, traction=True, ellipse=True, scheme="heun", lt_factor=fac)
    lt[f"h={h_cg} m"] = {"traction_factor": round(fac, 3), "lap_s": round(t, 3), "change_s": round(t - s2, 3)}
out["B_longitudinal_load_transfer"] = lt

# ----------------------------------------------------------------------------- C: Part 1 S3b
fs = 3.7                                         # OpenF1 car_data rate, about 3.7 Hz
tq = np.arange(0, 10, 1 / fs)
pulse = np.where((tq > 4) & (tq < 5.4), np.sin(np.pi * (tq - 4) / 1.4), 0.0)
rows = []
for win, order in ((5, 2), (7, 2), (9, 2), (7, 3)):
    sm = savgol_filter(pulse, win, order)
    rows.append({"window": win, "order": order, "Part1_reported_%": round(100 * (1 - sm.max()), 1),
                 "filter_only_%": round(100 * (1 - sm.max() / pulse.max()), 1)})
phase = []
for off in np.linspace(0, 1 / fs, 50, endpoint=False):
    tp = tq + off
    phase.append(1 - np.where((tp > 4) & (tp < 5.4), np.sin(np.pi * (tp - 4) / 1.4), 0.0).max())
out["C_S3b_split"] = {"sampling_loss_in_Part1_script_%": round(100 * (1 - pulse.max()), 1),
                      "sampling_loss_over_sample_phase_%": [round(100 * min(phase), 1), round(100 * max(phase), 1)],
                      "rows": rows}

# ----------------------------------------------------------------------------- D: averaged line, apex scatter
def line(kappa, ds):
    th = np.cumsum(kappa) * ds
    return np.cumsum(np.cos(th)) * ds, np.cumsum(np.sin(th)) * ds


def curvature(x, y, ds):
    dx, dy = np.gradient(x, ds), np.gradient(y, ds)
    ddx, ddy = np.gradient(dx, ds), np.gradient(dy, ds)
    return (dx * ddy - dy * ddx) / (dx * dx + dy * dy) ** 1.5


dsl = 0.25
s = np.arange(-200, 200, dsl)
jit = {}
for w in (8.0, 15.0, 30.0):                      # curvature bump sd along the track: hairpin .. fast corner
    k0 = (math.pi / 2) / (w * math.sqrt(2 * math.pi))   # 90 degree corner
    for sig in (2.0, 4.0):                       # ASSUMED apex scatter along the track, m
        X = np.zeros_like(s); Y = np.zeros_like(s)
        for _ in range(20):                      # 20 laps, each with its apex shifted
            x, y = line(k0 * np.exp(-(s - rng.normal(0, sig)) ** 2 / (2 * w * w)), dsl)
            X += x / 20; Y += y / 20
        kav = curvature(X, Y, dsl)[200:-200].max()
        jit[f"bump_sd={w:g} m, apex_sd={sig:g} m"] = {
            "peak_curvature_ratio": round(kav / k0, 3),
            "apex_speed_overprediction_%": round(100 * ((k0 / kav) ** 0.5 - 1), 1)}
out["D_averaged_line_apex_scatter"] = jit

# ----------------------------------------------------------------------------- E: identifiability
v = np.linspace(20, 85, 15)                      # 15 apex speeds, 72..306 km/h
sig_a = 0.05 * g                                 # ASSUMED lateral-acceleration error per corner
kL0 = 4.36e-3                                    # LibreCorsa-derived kappa_L, 1/m


def jac(fun, th):
    th = np.array(th, float); J = []
    for i in range(len(th)):
        e = np.zeros_like(th); e[i] = max(abs(th[i]), 1e-3) * 1e-6
        J.append((fun(th + e) - fun(th - e)) / (2 * e[i]))
    return np.array(J).T


def cov(J):
    C = np.linalg.pinv(J.T @ J / sig_a ** 2)
    sd = np.sqrt(np.abs(np.diag(C)))
    return C / np.outer(sd, sd), sd


X0 = lambda kL, beta=0.0: g + kL * (1 + beta * v * v) * v * v
_, sd_c = cov(jac(lambda th: th[0] * X0(th[1]), [2.07, kL0]))
C_l, sd_l = cov(jac(lambda th: (th[0] - th[1] * X0(th[2]) / g) * X0(th[2]), [2.3, 0.12, kL0]))
C_p, sd_p = cov(jac(lambda th: th[0] * X0(th[2]) ** th[1], [2.3 * g ** 0.15, 0.85, kL0]))
C_b, sd_b = cov(jac(lambda th: (th[0] - th[1] * X0(th[2], th[3]) / g) * X0(th[2], th[3]), [2.3, 0.12, kL0, 1e-5]))
out["E_load_sensitivity_identifiability"] = {
    "constant_mu: sd(kappa_L)/kappa_L": round(sd_c[1] / kL0, 3),
    "linear mu(Fz): corr(mu1, kappa_L)": round(C_l[1, 2], 3), "linear: sd(kappa_L)/kappa_L": round(sd_l[2] / kL0, 3),
    "power law: corr(n, kappa_L)": round(C_p[1, 2], 3), "power law: sd(kappa_L)/kappa_L": round(sd_p[2] / kL0, 3),
    "linear + downforce faster than v^2: corr(mu1, beta)": round(C_b[1, 3], 3),
    "linear + downforce faster than v^2: sd(mu1) on true 0.12": round(sd_b[1], 3)}

# ----------------------------------------------------------------------------- F: speed quantisation
q = {}
for acc_g in (1.5, 0.05):
    fd, fit = [], []
    for _ in range(400):
        tq2 = np.cumsum(np.full(60, 1 / fs) * (1 + 0.2 * (rng.random(60) - 0.5)))   # +-10 % jitter
        vt = 60 + rng.random() * 20 - acc_g * g * (tq2 - tq2[0])
        vm = np.round(vt * 3.6) / 3.6                                                  # whole km/h
        fd += list(np.diff(vm) / np.diff(tq2) + acc_g * g)
        fit.append(np.polyfit(tq2[:19], vm[:19], 1)[0] + acc_g * g)                    # ~5 s window
    q[f"{acc_g} g"] = {"per_sample_sd_g": round(np.std(fd) / g, 4), "5s_fit_sd_g": round(np.std(fit) / g, 4)}
q["white_noise_formula_g"] = round(math.sqrt(2) * (1 / 3.6) / math.sqrt(12) * fs / g, 4)
q["1%_grade_g"] = 0.01
out["F_quantisation"] = q


# ----------------------------------------------------------------------------- G: race-layer arithmetic
def best_stops(T, k, L):
    cost = {}
    for n in range(5):
        base, rem = divmod(T, n + 1)
        S = [base + 1] * rem + [base] * (n + 1 - rem)
        cost[n] = round(sum(k * x * (x - 1) / 2 for x in S) + n * L, 3)
    return {"n_star_continuous": round(T * math.sqrt(k / (2 * L)) - 1, 3), "best_integer_stints": min(cost, key=cost.get),
            "cost_by_stops_s": cost}


out["G_race_layer"] = {"T=57,k=0.15,L=20": best_stops(57, 0.15, 20), "T=70,k=0.08,L=18": best_stops(70, 0.08, 18),
                       "P(at least one SC in 57 laps), p=0.025": round(1 - 0.975 ** 57, 4),
                       "Prais-Winsten prior inflation 1/(1-rho^2) at rho 0.5, 0.7": [round(1 / (1 - r * r), 3) for r in (0.5, 0.7)]}

print(json.dumps(out, indent=1))
json.dump(out, open(RESULTS / "numeric_checks.json", "w"), indent=1)
