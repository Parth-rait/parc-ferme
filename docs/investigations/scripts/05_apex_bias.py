"""Investigation 05: apex sampling bias at ~3.7 Hz with integer km/h.
Toy quasi-steady-state corner; parameter values are game priors (apex-f1 vehicle.js:26-36), illustrative only.
Sampling pattern: real inter-sample gaps from one OpenF1 car_data minute (2026 Interlagos, driver 12)."""
import json, datetime as dt, sys
import numpy as np

g, rho = 9.81, 1.225
m, ClA, CdA, P = 798.0, 4.60, 1.30, 620e3
mu = float(sys.argv[1]) if len(sys.argv) > 1 else 1.6
kL, kD = rho * ClA / (2 * m), rho * CdA / (2 * m)

cd = json.load(open(sys.argv[2] if len(sys.argv) > 2 else "data/probe/2026-11-21/car_data.json"))
t = [dt.datetime.fromisoformat(r["date"]) for r in cd]
gaps = np.array([(b - a).total_seconds() for a, b in zip(t, t[1:])])
print(f"real gaps: n={len(gaps)} median {np.median(gaps):.3f}s mean {gaps.mean():.3f}s p90 {np.percentile(gaps, 90):.3f}s")


def vlim(kappa):
    den = kappa - mu * kL
    with np.errstate(divide="ignore", invalid="ignore"):
        v = np.sqrt(np.where(den > 0, mu * g / np.where(den > 0, den, 1), np.inf))
    return np.minimum(v, 120.0)


def qss(kappa, ds):
    lim = vlim(kappa)
    n = len(kappa)
    f = np.empty(n); f[0] = lim[0]
    for i in range(n - 1):
        v = f[i]
        ax = min(P / m / max(v, 1) - kD * v * v, mu * (g + kL * v * v))
        f[i + 1] = min(np.sqrt(max(v * v + 2 * ax * ds, 0)), lim[i + 1])
    b = np.empty(n); b[-1] = f[-1]
    for i in range(n - 1, 0, -1):
        v = b[i]
        ab = mu * (g + kL * v * v) + kD * v * v
        b[i - 1] = min(np.sqrt(v * v + 2 * ab * ds), lim[i - 1], f[i - 1])
    return np.minimum(f, b)


def corner(R, angle_deg, shape, ds=0.1):
    """Straight 600 m, corner, straight 600 m. shape 'arc' = constant radius; 'apex' = curvature rising
    linearly to 1/R at the apex and back (same total turning angle)."""
    th = np.radians(angle_deg)
    if shape == "arc":
        Lc = R * th
        k_c = np.full(int(Lc / ds), 1 / R)
    else:
        Lc = 2 * R * th            # triangular profile, peak 1/R, integral = th
        s = np.arange(0, Lc, ds)
        k_c = (1 / R) * (1 - np.abs(s - Lc / 2) / (Lc / 2))
    kappa = np.r_[np.zeros(int(600 / ds)), k_c, np.zeros(int(600 / ds))]
    v = qss(kappa, ds)
    tt = np.r_[0, np.cumsum(2 * ds / (v[1:] + v[:-1]))]
    return tt, v, kappa


def sample_min(tt, v, rng, n_phase=400, rounding=True):
    i0 = int(np.argmin(v)); t_apex = tt[i0]
    out = []
    for _ in range(n_phase):
        # take a random window of real gaps, random start phase
        j = rng.integers(0, len(gaps) - 30)
        g_seq = gaps[j:j + 30]
        start = t_apex - rng.uniform(0, g_seq[0]) - g_seq[1:15].sum()
        ts = start + np.r_[0, np.cumsum(g_seq)]
        vs = np.interp(ts, tt, v)
        if rounding:
            vs = np.round(vs * 3.6) / 3.6
        out.append(vs.min())
    return np.array(out)


rng = np.random.default_rng(0)
print(f"mu={mu} kL={kL:.5f} 1/m kD={kD:.5f} 1/m")
print(f"{'shape':6} {'R m':>5} {'ang':>4} {'vmin m/s':>9} {'mean bias':>10} {'p95 bias':>9} {'rel ay bias %':>13}")
rows = {}
for shape in ("arc", "apex"):
    for R, ang in [(15, 150), (25, 120), (40, 90), (60, 90), (90, 70), (130, 60), (180, 45), (250, 35)]:
        tt, v, k = corner(R, ang, shape)
        vmin = v.min()
        sm = sample_min(tt, v, rng)
        bias = sm - vmin
        rel = (sm**2 / vmin**2 - 1).mean() * 100
        rows[(shape, R)] = (vmin, sm)
        print(f"{shape:6} {R:>5} {ang:>4} {vmin:9.2f} {bias.mean():+10.3f} {np.percentile(bias, 95):+9.3f} {rel:+13.2f}")

print("\nCornering line a_y = mu*g + mu*kL*v^2 fitted across the 8 corners (apex shape), using the corner's peak curvature")
for shape in ("arc", "apex"):
    Rs = np.array([15, 25, 40, 60, 90, 130, 180, 250], float)
    vt = np.array([rows[(shape, R)][0] for R in Rs])
    vs = np.array([rows[(shape, R)][1].mean() for R in Rs])
    for name, vv in (("true", vt), ("sampled", vs)):
        A = np.c_[np.ones_like(vv), vv**2]
        ay = vv**2 / Rs
        (c0, c1), *_ = np.linalg.lstsq(A, ay, rcond=None)
        print(f"  {shape:5} {name:8}: intercept/g = mu_hat {c0 / g:.3f} (true {mu}), slope/mu_hat = kL_hat {c1 / (c0 / g):.5f} (true {kL:.5f})")

print("\nSame fit, grip-limited corners only (1/R > mu*kL, i.e. not flat out); 400 phases each, bootstrap of phase draws")
Rs_all = np.array([15, 25, 40, 60, 90, 130, 180, 250], float)
keep = 1 / Rs_all > mu * kL
Rs = Rs_all[keep]
print("  kept radii:", Rs.astype(int).tolist())
for shape in ("arc", "apex"):
    vt = np.array([rows[(shape, R)][0] for R in Rs])
    for name in ("true", "sampled"):
        ests = []
        for b in range(200 if name == "sampled" else 1):
            vv = vt if name == "true" else np.array([rng.choice(rows[(shape, R)][1]) for R in Rs])
            A = np.c_[np.ones_like(vv), vv**2]
            (c0, c1), *_ = np.linalg.lstsq(A, vv**2 / Rs, rcond=None)
            ests.append((c0 / g, c1 / (c0 / g)))
        e = np.array(ests)
        print(f"  {shape:5} {name:8}: mu_hat {e[:,0].mean():.3f} (sd {e[:,0].std():.3f}; true {mu})  "
              f"kL_hat {e[:,1].mean():.5f} (sd {e[:,1].std():.5f}; true {kL:.5f})  "
              f"bias mu {100*(e[:,0].mean()/mu-1):+.1f}%  bias kL {100*(e[:,1].mean()/kL-1):+.1f}%")
