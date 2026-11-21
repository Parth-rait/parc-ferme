"""Investigation 02: how fast tyre wear and fuel separate as stops accumulate.
Toy designs only. All parameter values are illustrative, not evidence about real cars.

Model: t = b_d + o_c + k_c*a + f*r + eps, r = T - lap.
Ridge = Gaussian prior: penalty sigma^2/tau_j^2 on parameter j, 0 on driver bases.
Prior influence matrix  H = (X'X + L)^-1 L ; beta_hat = (I-H) beta_ols-ish + H beta0.
d(beta_hat)/d(beta0) = H. H[k_c, f] is how much the fuel prior moves the fitted wear rate.
"""
import numpy as np

rng = np.random.default_rng(0)
COMP = ["S", "M", "H"]


def race(n_drivers, T, stop_lo, stop_hi, rng, starts=("M", "H"), second={"M": "H", "H": "M"}):
    """One-stop race. Each driver starts on M or H, stops once between stop_lo..stop_hi."""
    plan = []
    for d in range(n_drivers):
        c1 = starts[d % len(starts)]
        s = int(rng.integers(stop_lo, stop_hi + 1))
        plan.append((c1, s, second[c1]))
    return plan


def design(plan, T, cut, extra_practice=None):
    """Rows: clean laps <= cut. lap 1, in-lap (s) and out-lap (s+1) excluded.
    Columns: b_0..b_{D-1}, o_S,o_M,o_H, k_S,k_M,k_H, f."""
    D = len(plan)
    cols = D + 3 + 3 + 1
    rows = []
    for d, (c1, s, c2) in enumerate(plan):
        for lap in range(2, min(cut, T) + 1):
            if lap in (s, s + 1):
                continue
            if lap < s:
                c, a = c1, lap - 1           # new tyres at lap 1 start, age 0 on lap 1
            else:
                c, a = c2, lap - (s + 1)     # out-lap is age 0
            x = np.zeros(cols)
            x[d] = 1
            ci = COMP.index(c)
            x[D + ci] = 1
            x[D + 3 + ci] = a
            x[-1] = T - lap
            rows.append(x)
    return np.array(rows)


def influence(X, D, sigma, tau_o, tau_k, tau_f):
    cols = X.shape[1]
    lam = np.zeros(cols)
    lam[D:D + 3] = sigma**2 / tau_o**2
    lam[D + 3:D + 6] = sigma**2 / tau_k**2
    lam[-1] = sigma**2 / tau_f**2
    L = np.diag(lam)
    A = X.T @ X + L
    Ainv = np.linalg.inv(A)
    H = Ainv @ L
    post_sd = sigma * np.sqrt(np.diag(Ainv))
    return H, post_sd


def summary(plan, T, cut, sigma=0.15, tau_o=0.5, tau_k=0.03, tau_f=0.03):
    D = len(plan)
    X = design(plan, T, cut)
    H, sd = influence(X, D, sigma, tau_o, tau_k, tau_f)
    iM, iH = COMP.index("M"), COMP.index("H")
    kM, kH, f = D + 3 + iM, D + 3 + iH, X.shape[1] - 1
    oM, oH = D + iM, D + iH
    stopped = sum(1 for (_, s, _) in plan if s + 1 < cut)
    return dict(
        cut=cut, stopped=stopped, n=len(X),
        rank=np.linalg.matrix_rank(X),
        kM_from_fprior=H[kM, f], kH_from_fprior=H[kH, f],
        f_self=H[f, f], kM_self=H[kM, kM],
        dO_from_prior=H[oH, oH] - 0,  # self-influence on o_H
        sd_kM=sd[kM], sd_kH=sd[kH], sd_f=sd[f],
        sd_kM_minus_f=None,
    )


print("=== Check A: 20 drivers, 57 laps, one stop each between laps 14 and 34; sigma 0.15 s ===")
print("prior sds (illustrative): offsets 0.5 s, wear 0.03 s/lap, fuel 0.03 s/lap")
plan = race(20, 57, 14, 34, rng)
print(f"{'cut':>4} {'stopped':>7} {'rank':>5} {'dkM/df0':>8} {'dkH/df0':>8} {'f self':>7} {'sd kM':>7} {'sd kH':>7} {'sd f':>7}")
for cut in [8, 12, 15, 18, 21, 25, 30, 40, 57]:
    r = summary(plan, 57, cut)
    print(f"{r['cut']:>4} {r['stopped']:>7} {r['rank']:>5} {r['kM_from_fprior']:>8.3f} {r['kH_from_fprior']:>8.3f} "
          f"{r['f_self']:>7.3f} {r['sd_kM']:>7.4f} {r['sd_kH']:>7.4f} {r['sd_f']:>7.4f}")

print("\n=== Check A2: same, sigma 0.30 s ===")
for cut in [15, 18, 21, 25, 30, 57]:
    r = summary(plan, 57, cut, sigma=0.30)
    print(f"{r['cut']:>4} {r['stopped']:>7} dkM/df0={r['kM_from_fprior']:.3f} f_self={r['f_self']:.3f} sd_kM={r['sd_kM']:.4f} sd_f={r['sd_f']:.4f}")

print("\n=== Check B: the planned Task 8 test on a Syn GP 1-like race ===")
print("6 drivers, 30 laps, one stop each between laps 10 and 20, sigma 0.15, cut = end of race")
for seed in range(3):
    p = race(6, 30, 10, 20, np.random.default_rng(seed))
    D = 6
    X = design(p, 30, 30)
    for tau in (0.03, 1.0):
        H, sd = influence(X, D, 0.15, 0.5, tau, tau)
        f = X.shape[1] - 1
        kM = D + 3 + 1
        print(f"seed {seed} stops {[s for _, s, _ in p]} tau {tau:>4}: sd(f)={sd[f]:.4f} sd(k_M)={sd[kM]:.4f} "
              f"prior pull on k_M from f0 = {H[kM, f]:.3f}")

print("\n=== Check C: pit-window error from a fuel-prior error before stops ===")
# one-stop, linear wear, continuous approx: s* = (k2*T + o2 - o1)/(k1 + k2)
T = 57
for (k1, k2, do) in [(0.05, 0.03, 0.6), (0.08, 0.05, 0.6)]:
    s0 = (k2 * T + do) / (k1 + k2)
    for delta in (-0.02, -0.01, 0.01, 0.02):
        s1 = ((k2 + delta) * T + do) / (k1 + k2 + 2 * delta)
        # cost of stopping at s1 when truth is s0: (k1+k2)/2 * (s1-s0)^2
        cost = (k1 + k2) / 2 * (s1 - s0) ** 2
        print(f"k1={k1} k2={k2} o2-o1={do}: true s*={s0:5.1f}; fuel prior off by {delta:+.2f} -> s*={s1:5.1f} "
              f"(shift {s1 - s0:+5.1f} laps), cost {cost:5.2f} s")
