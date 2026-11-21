"""Investigation 02, part 2. Illustrative values only."""
import numpy as np
import importlib.util, sys, os
spec = importlib.util.spec_from_file_location("inv02", os.path.join(os.path.dirname(__file__), "inv02.py"))

COMP = ["S", "M", "H"]

# ---------- Check D: fuel-prior error vs number of stops ----------
print("=== Check D: a uniform wear error delta changes 1-stop vs 2-stop by delta/2 * (sum L1^2 - sum L2^2) ===")
T = 57
for T in (57, 70, 44):
    one = [T / 2, T / 2]
    two = [T / 3] * 3
    S1, S2 = sum(l * l for l in one), sum(l * l for l in two)
    for delta in (0.01, 0.02):
        print(f"T={T}: sum L^2 one-stop {S1:.0f}, two-stop {S2:.0f}; delta {delta}: "
              f"1-stop vs 2-stop gap moves by {delta / 2 * (S1 - S2):.2f} s")

# ---------- Check E: compound offset before any stop ----------
print("\n=== Check E: o_H - o_M before stops (half the field starts on each) ===")
def design(plan, T, cut, practice=None):
    D = len(plan)
    cols = D + 3 + 3 + 1
    rows, ys = [], []
    for d, (c1, s, c2) in enumerate(plan):
        for lap in range(2, min(cut, T) + 1):
            if lap in (s, s + 1):
                continue
            c, a = (c1, lap - 1) if lap < s else (c2, lap - (s + 1))
            x = np.zeros(cols); x[d] = 1; ci = COMP.index(c)
            x[D + ci] = 1; x[D + 3 + ci] = a; x[-1] = T - lap
            rows.append(x)
    return np.array(rows)

rng = np.random.default_rng(0)
plan = []
for d in range(20):
    c1 = "M" if d % 2 == 0 else "H"
    plan.append((c1, int(rng.integers(14, 35)), "H" if c1 == "M" else "M"))
D = 20
sigma = 0.15
for cut in (12, 15, 18, 21, 30):
    X = design(plan, 57, cut)
    lam = np.zeros(X.shape[1]); lam[D:D+3] = sigma**2/0.5**2; lam[D+3:D+6] = sigma**2/0.03**2; lam[-1] = sigma**2/0.03**2
    Ainv = np.linalg.inv(X.T @ X + np.diag(lam)); H = Ainv @ np.diag(lam)
    c = np.zeros(X.shape[1]); c[D+2] = 1; c[D+1] = -1          # o_H - o_M
    sd = sigma*np.sqrt(c @ Ainv @ c)
    pull = c @ H @ c / (c @ c)   # fraction of a prior shift along this contrast that survives
    stopped = sum(1 for (_, s, _) in plan if s + 1 < cut)
    print(f"cut {cut:2d} stopped {stopped:2d}: sd(o_H-o_M) = {sd:.3f} s, prior share = {pull:.3f}")
print("one-stop window shift per 0.1 s of offset error with k1+k2 = 0.08 s/lap:", 0.1/0.08, "laps")

# ---------- Check F: practice laps ----------
print("\n=== Check F: adding FP2 long runs; noise-free data, bias = fitted - true ===")
truth = dict(kM=0.05, kH=0.03, f=0.06, oM=0.0, oH=0.6)
base = np.linspace(90.0, 91.5, 20)
def y_of(x, practice_level=0.0):
    b = x[:D] @ base
    o = x[D+1]*truth["oM"] + x[D+2]*truth["oH"]
    k = x[D+4]*truth["kM"] + x[D+5]*truth["kH"]
    return b + o + k + truth["f"]*x[-1] + practice_level

def fit(X, y, D, extra_free=0):
    lam = np.zeros(X.shape[1]); lam[D:D+3] = sigma**2/0.5**2; lam[D+3:D+6] = sigma**2/0.03**2; lam[-1] = sigma**2/0.03**2
    lam[X.shape[1]-1-extra_free:X.shape[1]-1] = 0 if extra_free else lam[X.shape[1]-1-extra_free:X.shape[1]-1]
    beta0 = np.zeros(X.shape[1]); beta0[D+1] = 0.0; beta0[D+2] = 0.6; beta0[D+4] = 0.05; beta0[D+5] = 0.03
    beta0[-1] = 0.03   # fuel prior deliberately wrong by -0.03 to expose prior dependence
    L = np.diag(lam)
    return np.linalg.solve(X.T @ X + L, X.T @ y + L @ beta0)

for cut in (15, 57):
    Xr = design(plan, 57, cut)
    yr = np.array([y_of(x) for x in Xr])
    # practice: each driver one 12-lap run on M, session laps 20..31, true fuel-equivalent r0 = 25 laps at run start,
    # practice session level offset +1.0 s relative to race (track evolution, engine mode): unknown to the fitter.
    prow, py, pstint = [], [], []
    for d in range(D):
        for j in range(12):
            x = np.zeros(Xr.shape[1]); x[d] = 1; x[D+1] = 1; x[D+4] = j + 1
            r_true = 25 - j
            y = base[d] + truth["oM"] + truth["kM"]*(j+1) + truth["f"]*r_true + 1.0
            prow.append((x, 57 - (20 + j)))   # option (i): r = T - session lap
            py.append(y); pstint.append(d)
    py = np.array(py)
    # (iii) race only
    b3 = fit(Xr, yr, D)
    # (i) pooled, r = T - session lap
    Xp = np.array([np.r_[x[:-1], r] for x, r in prow])
    b1 = fit(np.vstack([Xr, Xp]), np.r_[yr, py], D)
    # (ii) own intercept per practice stint, fuel column = laps left in that stint (offset absorbed)
    n = Xr.shape[1]
    Xr2 = np.hstack([Xr[:, :-1], np.zeros((len(Xr), D)), Xr[:, -1:]])
    Xp2 = []
    for (x, _), d, j in zip(prow, pstint, [j for d in range(D) for j in range(12)]):
        z = np.zeros(D); z[d] = 1
        row = np.r_[x[:-1], z, 12 - j]; row[d] = 0   # practice stint intercept replaces the driver base
        Xp2.append(row)
    Xp2 = np.array(Xp2)
    X2 = np.vstack([Xr2, Xp2]); y2 = np.r_[yr, py]
    lam = np.zeros(X2.shape[1]); lam[D:D+3] = sigma**2/0.5**2; lam[D+3:D+6] = sigma**2/0.03**2; lam[-1] = sigma**2/0.03**2
    beta0 = np.zeros(X2.shape[1]); beta0[D+2] = 0.6; beta0[D+4] = 0.05; beta0[D+5] = 0.03; beta0[-1] = 0.03
    b2 = np.linalg.solve(X2.T @ X2 + np.diag(lam), X2.T @ y2 + np.diag(lam) @ beta0)
    for name, b in (("race only", b3), ("(i) pooled, r = T - session lap", b1), ("(ii) own intercept per practice stint", b2)):
        print(f"cut {cut:2d} {name:40s}: bias f {b[-1]-truth['f']:+.4f}  k_M {b[D+4]-truth['kM']:+.4f}  "
              f"k_H {b[D+5]-truth['kH']:+.4f}  (k_M - f) {(b[D+4]-b[-1])-(truth['kM']-truth['f']):+.4f}  "
              f"base[0] {b[0]-base[0]:+.3f}")
