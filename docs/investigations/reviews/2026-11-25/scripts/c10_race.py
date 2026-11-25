"""c10: race-layer estimators (MM 3.1, 3.2, 3.3) on independent synthetic races.

Truth (each simulated race): 20 cars, 57 laps, one stop each between laps 18 and 38, MEDIUM then HARD.
  t = b_d + o_H [HARD] + k_c * a_eff - f * u + x + eta
  a_eff  tyre age in green-lap equivalents (an SC lap counts omega)       u  fuel burnt, in green laps (SC lap: phi)
  x      AR(1) within a stint, rho = 0.5, Gaussian innovations sd 0.10 s
  eta    measurement noise sd 0.05 s plus traffic: 5 % of laps slow by 1 + Exp(1) s (additive outliers)
Fitted on clean laps only (not lap 1, not in- or out-laps, not SC laps).
Estimators
  ridge     iid Gaussian ridge (MM 3.1 closed form)
  pw        Prais-Winsten Gaussian AR(1), rho iterated
  pw_t      AR(1) with Student-t INNOVATIONS (nu = 4): ECM on Prais-Winsten rows, weights on innovations
  ao_t      Gaussian AR(1) latent + Student-t MEASUREMENT noise (nu = 4): exact EM with per-stint smoothing
  pw_mad    MM 3.1 clean-lap rule: Prais-Winsten, drop |residual| > 3.5 * 1.4826 * MAD, refit
Scenarios
  S1 traffic only, linear wear (the model is right)
  S2 an unmodelled cliff on MEDIUM after age 22 (+0.08 s per lap beyond it): does the clean-lap filter hide it?
  S3 one safety car for laps 24-27: omega = 0.3, phi = 0.5 (ASSUMED) vs MM's counting (omega = phi = 1)
  S4 used sets: earlier-session laps (0-3 on the first set, 0-2 on the second) wear at gamma = 0.6 of a race lap
     (ASSUMED); OpenF1 reports them as laps completed. Fits: physical laps (gamma = 1), true gamma, new sets only.
Fourth pass: pw_t_cond is the conditional likelihood (first lap of each stint conditioned on, not given the
Gaussian stationary scaling); every RMSE has a bootstrap 95 % interval over races, and pairs of estimators are
compared on the same races (paired bootstrap of the RMSE difference).
"""
import json
import sys

import numpy as np
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


T, NC = 57, 20
TRUE = dict(oH=0.6, kM=0.060, kH=0.040, f=0.035)
PRIOR_C = np.array([0.0, 0.05, 0.05, 0.035]); PRIOR_SD = np.array([0.5, 0.05, 0.05, 0.02])   # oH, kM, kH, f
NU = 4.0


def simulate(rng, scen):
    sc = set(range(24, 28)) if scen == "S3" else set()
    om_true, ph_true = (0.3, 0.5) if scen == "S3" else (1.0, 1.0)
    rows = []                                   # (car, stint_id, lap, hard, a_true, u_true, laps_sc_list, y)
    for d in range(NC):
        b = 90 + rng.normal(0, 0.5)
        stop = int(rng.integers(18, 39))
        a0s = (int(rng.integers(0, 4)), int(rng.choice([0, 0, 1, 2]))) if scen == "S4" else (0, 0)
        gam = 0.6
        x = 0.0; sid = None; u = 0.0; u_cnt = 0.0
        a = gam * a0s[0]; a_cnt = float(a0s[0])
        for lap in range(1, T + 1):
            stint = 0 if lap <= stop else 1
            if lap == stop + 1:                   # out-lap: next set, with its earlier-session laps (S4)
                a = gam * a0s[1]; a_cnt = float(a0s[1])
            hard = stint == 1
            k = TRUE["kH"] if hard else TRUE["kM"]
            cliff = 0.08 * max(0.0, a - 22) if (scen == "S2" and not hard) else 0.0
            if (d, stint) != sid:
                x = rng.normal(0, 0.10 / np.sqrt(1 - 0.25)); sid = (d, stint)
            else:
                x = 0.5 * x + rng.normal(0, 0.10)
            eta = rng.normal(0, 0.05) + ((1.0 + rng.exponential(1.0)) if rng.random() < 0.05 else 0.0)
            y = b + (TRUE["oH"] if hard else 0.0) + k * a + cliff - TRUE["f"] * u + x + eta
            clean = lap != 1 and lap != stop and lap != stop + 1 and lap not in sc
            if clean:
                rows.append((d, d * 2 + stint, lap, hard, a, u, a_cnt, u_cnt, y, a0s[stint]))
            w_a = om_true if lap in sc else 1.0; w_u = ph_true if lap in sc else 1.0
            a += w_a; u += w_u; a_cnt += 1.0; u_cnt += 1.0     # *_cnt: MM's counting (every lap = 1)
    return rows


def design(rows, weights):
    """weights = 'true' (effective age/fuel) or 'count' (MM: every lap counts 1)."""
    n = len(rows); p = NC + 4
    X = np.zeros((n, p)); y = np.zeros(n); st = np.zeros(n, int); age = np.zeros(n); hard = np.zeros(n, bool)
    for i, (d, s, lap, h, a, u, ac, uc, yy, a0p) in enumerate(rows):
        aa, uu = (a, u) if weights == "true" else (ac, uc)
        X[i, d] = 1.0; X[i, NC] = float(h); X[i, NC + 1] = aa * (not h); X[i, NC + 2] = aa * h; X[i, NC + 3] = -uu
        y[i] = yy; st[i] = s; age[i] = a; hard[i] = h
    return X, y, st, age, hard


def ridge(X, y, w, Lam_scale, sig2):
    """Weighted ridge toward priors; prior only on the last 4 columns."""
    p = X.shape[1]
    Lam = np.zeros(p); Lam[NC:] = sig2 / PRIOR_SD ** 2
    Lam[:NC] = 1e-9                                   # keeps a driver with no rows (new-sets-only fits) solvable
    b0 = np.zeros(p); b0[NC:] = PRIOR_C
    A = X.T @ (w[:, None] * X) + np.diag(Lam); rhs = X.T @ (w * y) + Lam * b0
    return np.linalg.solve(A, rhs)


def pw_rows(X, y, st, rho):
    Xt, yt = X.copy(), y.copy()
    first = np.r_[True, st[1:] != st[:-1]]
    c = np.sqrt(1 - rho ** 2)
    Xt[first] *= c; yt[first] *= c
    idx = np.where(~first)[0]
    Xt[idx] = X[idx] - rho * X[idx - 1]; yt[idx] = y[idx] - rho * y[idx - 1]
    return Xt, yt, first


def fit_ridge(X, y, st):
    b = ridge(X, y, np.ones(len(y)), 1, 1.0)
    s2 = np.mean((y - X @ b) ** 2)
    return ridge(X, y, np.ones(len(y)), 1, s2)


def fit_pw(X, y, st, robust=False, keep=None, conditional=False):
    """Prais-Winsten AR(1). robust: Student-t innovations by ECM (s2 is then the t scale squared, P29).
    conditional: condition on the first lap of each stint instead of giving it the Gaussian stationary scaling,
    which is exact only for Gaussian innovations (P30)."""
    if keep is not None:
        X, y, st = X[keep], y[keep], st[keep]
    rho, w = 0.0, np.ones(len(y)); s2 = 0.04
    for _ in range(60):
        Xt, yt, first = pw_rows(X, y, st, rho)
        use = ~first if conditional else np.ones(len(y), bool)
        b = ridge(Xt[use], yt[use], w[use], 1, s2)
        e = yt - Xt @ b                          # innovations (first row of each stint scaled)
        if robust:
            w = (NU + 1) / (NU + e ** 2 / s2)
        s2 = float(np.sum((w * e ** 2)[use]) / use.sum())  # Gaussian: innovation variance; t: scale squared (P15, P29)
        r = y - X @ b
        idx = np.where(np.r_[False, st[1:] == st[:-1]])[0]
        ww = w[idx]
        rho_new = float(np.sum(ww * r[idx] * r[idx - 1]) / np.sum(ww * r[idx - 1] ** 2))
        rho_new = min(max(rho_new, -0.95), 0.95)
        if abs(rho_new - rho) < 1e-7:
            rho = rho_new; break
        rho = rho_new
    return b, rho


def fit_ao_t(X, y, st, iters=80):
    """EM for y = X b + x + eta, x AR(1) Gaussian per stint, eta Student-t (scale mixture)."""
    groups = [np.where(st == s)[0] for s in np.unique(st)]
    rho, se2, s2 = 0.3, 0.01, 0.01
    lam = np.ones(len(y))
    b = fit_ridge(X, y, st)
    for _ in range(iters):
        # GLS ridge for b given (rho, se2, s2, lam)
        p = X.shape[1]
        A = np.zeros((p, p)); rhs = np.zeros(p); Vinv = []
        for g in groups:
            n = len(g); ii = np.arange(n)
            Sx = se2 * rho ** np.abs(ii[:, None] - ii[None, :]) / (1 - rho ** 2)
            V = Sx + np.diag(s2 / lam[g])
            Vi = np.linalg.inv(V); Vinv.append((g, Sx, V, Vi))
            A += X[g].T @ Vi @ X[g]; rhs += X[g].T @ Vi @ y[g]
        Lam = np.zeros(p); Lam[NC:] = se2 / PRIOR_SD ** 2      # innovation variance in the prior weight
        b0 = np.zeros(p); b0[NC:] = PRIOR_C
        b = np.linalg.solve(A + np.diag(Lam), rhs + Lam * b0)
        # E-step: posterior of x and eta per stint
        Exx, Exx1, Ex1x1, Eee, n_inn, Eeta2 = 0.0, 0.0, 0.0, 0.0, 0, np.zeros(len(y))
        first_terms = 0.0; nfirst = 0
        for g, Sx, V, Vi in Vinv:
            r = y[g] - X[g] @ b
            D = np.diag(s2 / lam[g])
            mx = Sx @ Vi @ r; Cx = Sx - Sx @ Vi @ Sx
            me = D @ Vi @ r; Ce = D - D @ Vi @ D
            Eeta2[g] = np.diag(Ce) + me ** 2
            M2 = Cx + np.outer(mx, mx)
            n = len(g)
            Exx1 += np.sum(np.diag(M2, -1)); Ex1x1 += np.sum(np.diag(M2)[:-1]); Exx += np.sum(np.diag(M2)[1:])
            first_terms += M2[0, 0]; nfirst += 1; n_inn += n - 1
        rho = float(np.clip(Exx1 / Ex1x1, -0.95, 0.95))
        se2 = float((Exx - 2 * rho * Exx1 + rho ** 2 * Ex1x1 + (1 - rho ** 2) * first_terms) / (n_inn + nfirst))
        lam = (NU + 1) / (NU + Eeta2 / s2)
        s2 = float(np.mean(lam * Eeta2))
    return b, rho


def fit_pw_mad(X, y, st):
    b, rho = fit_pw(X, y, st)
    r = y - X @ b
    keep = np.abs(r - np.median(r)) <= 3.5 * 1.4826 * np.median(np.abs(r - np.median(r)))
    b2, rho2 = fit_pw(X, y, st, keep=keep)
    return b2, rho2, keep


def boot_rmse(E, tv, rng, B=2000):
    err2 = (E - tv) ** 2
    idx = rng.integers(0, len(E), (B, len(E)))
    r = np.sqrt(err2[idx].mean(axis=1))
    return np.percentile(r, [2.5, 97.5], axis=0)


def run(scen, S, seed):
    rng = np.random.default_rng(seed)
    names = ["ridge", "pw", "pw_t", "pw_t_cond", "ao_t", "pw_mad"]
    if scen == "S3": names += ["pw_true_weights"]
    if scen == "S4": names = ["pw_t", "pw_t_true_gamma", "pw_t_new_sets_only"]
    est = {k: [] for k in names}; dropped = []; late_err = {k: [] for k in names}; drop_late = []; drop_other = []
    for _ in range(S):
        rows = simulate(rng, scen)
        X, y, st, age, hard = design(rows, "count")
        fits = {}
        if scen == "S4":
            fits["pw_t"] = fit_pw(X, y, st, robust=True, conditional=True)[0]
            Xw, yw, stw, _, _ = design(rows, "true")
            fits["pw_t_true_gamma"] = fit_pw(Xw, yw, stw, robust=True, conditional=True)[0]
            new = np.array([r[9] == 0 for r in rows])
            fits["pw_t_new_sets_only"] = fit_pw(X, y, st, robust=True, conditional=True, keep=new)[0]
        else:
            fits = {"ridge": fit_ridge(X, y, st), "pw": fit_pw(X, y, st)[0], "pw_t": fit_pw(X, y, st, robust=True)[0],
                    "pw_t_cond": fit_pw(X, y, st, robust=True, conditional=True)[0], "ao_t": fit_ao_t(X, y, st)[0]}
            b, _, keep = fit_pw_mad(X, y, st); fits["pw_mad"] = b; dropped.append(float(1 - keep.mean()))
            late = (~hard) & (age > 22)
            if late.any():
                drop_late.append(float(1 - keep[late].mean())); drop_other.append(float(1 - keep[~late].mean()))
            if scen == "S3":
                Xw, yw, stw, _, _ = design(rows, "true")
                fits["pw_true_weights"] = fit_pw(Xw, yw, stw)[0]
        for k, bb in fits.items():
            est[k].append(bb[NC:])
            if scen == "S2":
                m = (~hard) & (age > 22)
                true_late = TRUE["kM"] * age[m] + 0.08 * (age[m] - 22)
                late_err[k].append(float(np.mean(bb[NC + 1] * age[m] - true_late)) if m.any() else np.nan)
    tv = np.array([TRUE["oH"], TRUE["kM"], TRUE["kH"], TRUE["f"]])
    brng = np.random.default_rng(seed + 999)
    out = {}
    keys = ["oH", "kM", "kH", "f"]
    for k in names:
        E = np.array(est[k])
        lo, hi = boot_rmse(E, tv, brng)
        out[k] = {"bias": dict(zip(keys, np.round(E.mean(0) - tv, 5).tolist())),
                  "rmse": dict(zip(keys, np.round(np.sqrt(((E - tv) ** 2).mean(0)), 5).tolist())),
                  "rmse_95ci": {kk: [round(float(lo[j]), 5), round(float(hi[j]), 5)] for j, kk in enumerate(keys)}}
        if scen == "S2":
            out[k]["late_stint_pace_error_s"] = round(float(np.nanmean(late_err[k])), 3)
    # paired comparisons on k_MEDIUM: RMSE(a) - RMSE(b) on the same races, bootstrap 95 % interval
    pairs = [("pw_t_cond", "ao_t"), ("pw_t_cond", "pw_mad"), ("ao_t", "pw_mad"), ("pw_t", "pw_t_cond"), ("pw", "pw_t_cond"),
             ("pw_t", "ao_t"), ("pw_t", "pw_mad")] if scen != "S4" else \
            [("pw_t", "pw_t_true_gamma"), ("pw_t_new_sets_only", "pw_t_true_gamma")]
    comp = {}
    for a_, b_ in pairs:
        ea = (np.array(est[a_])[:, 1] - tv[1]) ** 2; eb = (np.array(est[b_])[:, 1] - tv[1]) ** 2
        idx = brng.integers(0, len(ea), (2000, len(ea)))
        d = np.sqrt(ea[idx].mean(1)) - np.sqrt(eb[idx].mean(1))
        comp[f"{a_} - {b_}"] = {"rmse_diff_kM": round(float(np.sqrt(ea.mean()) - np.sqrt(eb.mean())), 5),
                                "95ci": [round(float(np.percentile(d, 2.5)), 5), round(float(np.percentile(d, 97.5)), 5)]}
    out["paired_kM"] = comp
    if scen != "S4":
        out["pw_mad_fraction_dropped"] = round(float(np.mean(dropped)), 4)
    if scen == "S2":
        out["pw_mad_dropped_late_medium_laps"] = round(float(np.mean(drop_late)), 4)
        out["pw_mad_dropped_other_laps"] = round(float(np.mean(drop_other)), 4)
    return out


if __name__ == "__main__":
    S = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    res = {"sims_per_scenario": S, "truth": TRUE}
    for i, scen in enumerate(("S1", "S2", "S3", "S4")):
        res[scen] = run(scen, S, 100 + i)
        print(scen, json.dumps(res[scen]), flush=True)
    json.dump(res, open(RESULTS / "c10_race.json", "w"), indent=1)
