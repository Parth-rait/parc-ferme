"""Check 6: which estimator goes with which residual model (MATHEMATICAL_MODEL 3.1).

The ridge closed form (X'X + L)^-1 (X'y + L b0) is the posterior mode only for iid Gaussian errors.
  A. AR(1) errors within a stint: Prais-Winsten transform per stint, then the same ridge on the
     transformed rows, equals the GLS ridge (X'S^-1 X + L)^-1 (X'S^-1 y + L b0). Checked numerically.
  B. With AR(1) errors, how far the iid formula understates the spread of k_hat, against GLS.
  C. With a few traffic laps (+1.5 s), bias of k_hat under iid least squares against Student-t (IRLS).
"""
import json
import numpy as np
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


rng = np.random.default_rng(6)
T, D, sigma = 57, 20, 0.15
k_true, f_true = 0.06, 0.05


def race(rho, p_out=0.0):
    rows, stint_id, y = [], [], []
    sid = 0
    for d in range(D):
        stop = int(rng.integers(20, 36))
        for st, (lo, hi) in enumerate(((2, stop - 1), (stop + 2, T))):
            e_prev = None
            for lap in range(lo, hi + 1):
                a = lap - 1 if st == 0 else lap - stop
                r = T - lap
                eps = rng.normal(0, sigma) if e_prev is None else rho * e_prev + rng.normal(0, sigma * np.sqrt(1 - rho ** 2))
                e_prev = eps
                out = 1.5 if rng.random() < p_out else 0.0
                rows.append((d, a, r)); stint_id.append(sid)
                y.append(90 + 0.1 * d + k_true * a + f_true * r + eps + out)
            sid += 1
    R = np.array(rows)
    X = np.zeros((len(R), D + 2)); X[np.arange(len(R)), R[:, 0]] = 1
    X[:, D] = R[:, 1]; X[:, D + 1] = R[:, 2]
    return X, np.array(y), np.array(stint_id)


def prais_winsten(X, y, sid, rho):
    Xt, yt = X.copy(), y.copy()
    for s in np.unique(sid):
        idx = np.where(sid == s)[0]
        Xt[idx[0]] *= np.sqrt(1 - rho ** 2); yt[idx[0]] *= np.sqrt(1 - rho ** 2)
        Xt[idx[1:]] = X[idx[1:]] - rho * X[idx[:-1]]
        yt[idx[1:]] = y[idx[1:]] - rho * y[idx[:-1]]
    return Xt, yt


def ridge(X, y, lam, b0, w=None):
    W = np.ones(len(y)) if w is None else w
    A = X.T @ (W[:, None] * X) + np.diag(lam)
    return np.linalg.solve(A, X.T @ (W * y) + lam * b0), A


lam = np.r_[np.zeros(D), 1e-6, 1e-6]          # near-flat priors: isolate the likelihood
b0 = np.zeros(D + 2)
out = {}

# A: identity check
X, y, sid = race(0.5)
Xt, yt = prais_winsten(X, y, sid, 0.5)
b_pw, _ = ridge(Xt, yt, lam, b0)
n = len(y)
Sig = np.zeros((n, n))
for s in np.unique(sid):
    idx = np.where(sid == s)[0]
    m = len(idx)
    Sig[np.ix_(idx, idx)] = 0.5 ** np.abs(np.subtract.outer(np.arange(m), np.arange(m))) / (1 - 0.25)
Si = np.linalg.inv(Sig)
b_gls = np.linalg.solve(X.T @ Si @ X + np.diag(lam) * 1 / (1 - 0.25), X.T @ Si @ y + lam * b0 / (1 - 0.25))
out["A_prais_winsten_equals_gls_max_abs_diff"] = float(np.max(np.abs(b_pw - b_gls)))

# B: spread of k_hat under AR(1) rho = 0.5
for rho in (0.0, 0.5, 0.7):
    ks_iid, ks_gls, se_iid, se_gls = [], [], [], []
    for _ in range(300):
        X, y, sid = race(rho)
        b, A = ridge(X, y, lam, b0)
        res = y - X @ b
        s2 = res @ res / (len(y) - X.shape[1])
        ks_iid.append(b[D]); se_iid.append(np.sqrt(s2 * np.linalg.inv(A)[D, D]))
        Xt, yt = prais_winsten(X, y, sid, rho)
        b2, A2 = ridge(Xt, yt, lam, b0)
        res2 = yt - Xt @ b2
        s22 = res2 @ res2 / (len(y) - X.shape[1])
        ks_gls.append(b2[D]); se_gls.append(np.sqrt(s22 * np.linalg.inv(A2)[D, D]))
    out[f"B_rho_{rho}"] = {"iid_fit_true_sd_k": round(float(np.std(ks_iid)), 5), "iid_fit_reported_se": round(float(np.mean(se_iid)), 5),
                           "gls_true_sd_k": round(float(np.std(ks_gls)), 5), "gls_reported_se": round(float(np.mean(se_gls)), 5)}

# C: 5 % traffic laps at +1.5 s, iid least squares vs Student-t (nu = 4) by IRLS
bias_ls, bias_t = [], []
for _ in range(200):
    X, y, sid = race(0.0, p_out=0.05)
    b, _ = ridge(X, y, lam, b0)
    bt = b.copy(); s2 = sigma ** 2; nu = 4.0
    for _ in range(50):
        r = y - X @ bt
        w = (nu + 1) / (nu + r ** 2 / s2)
        bt, _ = ridge(X, y, lam, b0, w)
        s2 = float(np.sum(w * (y - X @ bt) ** 2) / len(y))
    bias_ls.append(b[D] - k_true); bias_t.append(bt[D] - k_true)
    bias_ls_f = None
out["C_outliers_5pct_plus_1p5s"] = {"k_bias_least_squares": round(float(np.mean(bias_ls)), 5), "k_rmse_least_squares": round(float(np.sqrt(np.mean(np.square(bias_ls)))), 5),
                                    "k_bias_student_t": round(float(np.mean(bias_t)), 5), "k_rmse_student_t": round(float(np.sqrt(np.mean(np.square(bias_t)))), 5)}
print(json.dumps(out, indent=1))
json.dump(out, open(RESULTS / "c6.json", "w"), indent=1)
