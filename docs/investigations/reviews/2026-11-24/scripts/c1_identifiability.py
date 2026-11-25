"""Check 1: identifiability of the race-layer lap-time design (MATHEMATICAL_MODEL 3.1).

t = b_d + o_c + k_c a + q_c a^2 + f r
Tests:
  A. rank of the design with all driver and all compound dummies (gauge b_d + o_c)
  B. adding a linear track-evolution term e*lap (exact collinearity with f*r)
  C. pre-stop cut: is o_H - o_M identified at all?
  D. what Task 8's ridge does when compound offsets are or are not penalised
"""
import json
import numpy as np
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


rng = np.random.default_rng(1)
T, D = 57, 20
COMP = ["SOFT", "MEDIUM", "HARD"]


def race(cut_lap=T, stops=True):
    rows = []
    for d in range(D):
        start = COMP[rng.integers(0, 2)]          # SOFT or MEDIUM start
        stop = int(rng.integers(14, 30)) if stops else 10**6
        second = "HARD" if start == "MEDIUM" else rng.choice(["MEDIUM", "HARD"])
        for lap in range(2, min(cut_lap, T) + 1):
            if lap in (stop, stop + 1):            # in-lap and out-lap excluded
                continue
            c = start if lap < stop else second
            a = lap - 1 if lap < stop else lap - stop
            rows.append((d, COMP.index(c), a, T - lap, lap))
    return np.array(rows)


def design(R, with_track=False):
    n = len(R)
    Xd = np.zeros((n, D)); Xd[np.arange(n), R[:, 0]] = 1
    Xc = np.zeros((n, 3)); Xc[np.arange(n), R[:, 1]] = 1
    Xk = Xc * R[:, [2]]
    Xq = Xc * R[:, [2]] ** 2
    Xf = R[:, [3]].astype(float)
    cols = [Xd, Xc, Xk, Xq, Xf]
    names = [f"b{d}" for d in range(D)] + [f"o_{c}" for c in COMP] + [f"k_{c}" for c in COMP] + \
            [f"q_{c}" for c in COMP] + ["f"]
    if with_track:
        cols.append(R[:, [4]].astype(float)); names.append("e_track")
    return np.hstack(cols), names


out = {}
R = race()
X, names = design(R)
used = X.any(axis=0)
X, names = X[:, used], [n for n, u in zip(names, used) if u]
s = np.linalg.svd(X, compute_uv=False)
out["A_full_dummies"] = {"cols": X.shape[1], "rank": int(np.linalg.matrix_rank(X)),
                         "smallest_sv": float(s[-1]), "cond": float(s[0] / s[-1])}
# null vector
_, _, Vt = np.linalg.svd(X)
v = Vt[-1]; v = v / np.max(np.abs(v))
out["A_null_vector_nonzero"] = {n: round(float(x), 3) for n, x in zip(names, v) if abs(x) > 1e-6}

Xt, nt = design(R, with_track=True)
Xt = Xt[:, list(used) + [True]]
out["B_with_linear_track_evolution"] = {"cols": Xt.shape[1], "rank": int(np.linalg.matrix_rank(Xt))}

# C: pre-stop cut (lap 12, nobody has stopped): is o_H - o_M estimable?
Rc = race(cut_lap=12)
Xc_, nc = design(Rc)
usedc = Xc_.any(axis=0)
Xc_, nc = Xc_[:, usedc], [n for n, u in zip(nc, usedc) if u]
rank_c = int(np.linalg.matrix_rank(Xc_))
# estimability of contrast c'beta: c must lie in row space of X
def estimable(Xm, cvec):
    P = np.linalg.pinv(Xm) @ Xm
    return bool(np.allclose(P @ cvec, cvec, atol=1e-8))
cS_M = np.array([1.0 if n == "o_SOFT" else -1.0 if n == "o_MEDIUM" else 0.0 for n in nc])
cK = np.array([1.0 if n == "k_MEDIUM" else 0.0 for n in nc])
cKF = np.array([1.0 if n == "k_MEDIUM" else -1.0 if n == "f" else 0.0 for n in nc])
out["C_pre_stop_cut_lap12"] = {"cols": Xc_.shape[1], "rank": rank_c,
                               "o_SOFT-o_MEDIUM estimable": estimable(Xc_, cS_M),
                               "k_MEDIUM estimable": estimable(Xc_, cK),
                               "k_MEDIUM - f estimable": estimable(Xc_, cKF)}
# after stops: contrasts
cHM = np.array([1.0 if n == "o_HARD" else -1.0 if n == "o_MEDIUM" else 0.0 for n in names])
cKm = np.array([1.0 if n == "k_MEDIUM" else 0.0 for n in names])
cO = np.array([1.0 if n == "o_HARD" else 0.0 for n in names])
out["C_full_race"] = {"o_HARD-o_MEDIUM estimable": estimable(X, cHM),
                      "k_MEDIUM estimable": estimable(X, cKm),
                      "o_HARD alone estimable": estimable(X, cO)}

# D: Task 8 ridge. Lambda on tyre+fuel terms; driver bases zero. Two readings: offsets penalised or not.
truth = {"o_SOFT": -0.6, "o_MEDIUM": 0.0, "o_HARD": 0.5, "k_SOFT": 0.09, "k_MEDIUM": 0.06, "k_HARD": 0.04,
         "q_SOFT": 0.0, "q_MEDIUM": 0.0, "q_HARD": 0.0, "f": 0.055}
bd = rng.normal(92, 0.5, D)
beta_true = np.array([bd[int(n[1:])] if n.startswith("b") else truth[n] for n in names])
y = X @ beta_true + rng.normal(0, 0.15, len(X))
prior = {"o_SOFT": -0.5, "o_MEDIUM": 0.0, "o_HARD": 0.6, "k_SOFT": 0.08, "k_MEDIUM": 0.05, "k_HARD": 0.03,
         "q_SOFT": 0.0, "q_MEDIUM": 0.0, "q_HARD": 0.0, "f": 0.05}
b0 = np.array([0.0 if n.startswith("b") else prior[n] for n in names])
res = {}
for reading, pen_offsets in (("offsets_unpenalised", False), ("offsets_penalised", True)):
    lam = np.array([0.0 if n.startswith("b") or (n.startswith("o_") and not pen_offsets) else 5.0 for n in names])
    A = X.T @ X + np.diag(lam)
    try:
        cond = float(np.linalg.cond(A))
        beta = np.linalg.solve(A, X.T @ y + lam * b0)
        pred_err = float(np.sqrt(np.mean((X @ beta - X @ beta_true) ** 2)))
        res[reading] = {"cond(XtX+L)": cond, "o_HARD-o_MEDIUM": float(beta[names.index("o_HARD")] - beta[names.index("o_MEDIUM")]),
                        "o_MEDIUM_level": float(beta[names.index("o_MEDIUM")]), "pred_rmse_vs_truth": pred_err}
    except np.linalg.LinAlgError as e:
        res[reading] = {"error": str(e), "cond(XtX+L)": cond}
out["D_task8_ridge"] = res
out["D_truth"] = {"o_HARD-o_MEDIUM": 0.5}
print(json.dumps(out, indent=1))
json.dump(out, open(RESULTS / "c1.json", "w"), indent=1)
