"""c8c: kappa_L band when the per-wheel multiplier R(v) (P31) comes from priors that may not match the world.
World: the c8 axle car at its central values. Fit: MM 4.4's mu(F_z) with mu1_eff(v) = mu1_tyre * R(v), R from each
prior combination on the grid; the spread of kappa_L over the grid is the band 4.4 must report."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling scripts import under python -I
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)
import itertools, json, math
import numpy as np
import c8_vehicle as V
P = V.P; g = V.g
m0 = P["m_dry"] + P["fuel"]
kL_true = 0.5 * V.rho * P["ClA"] / m0
v = np.linspace(20, 85, 15)
ay_world = np.array([V.ay_max(m0, x, P, True) for x in v])
Fz0 = 4000.0
mu1_tyre = -(V.TAB_MU[2] - V.TAB_MU[1]) / (V.TAB_F[2] - V.TAB_F[1]) * Fz0
def fit(mu1):
    best = None
    for kL in np.linspace(2e-3, 7e-3, 1001):
        X = g + kL * v * v; corr = -mu1 * (m0 * X / 4 / Fz0) * X
        mu0 = float(np.sum((ay_world - corr) * X) / np.sum(X * X))
        r = float(np.sum((ay_world - (mu0 * X + corr)) ** 2))
        if best is None or r < best[0]: best = (r, kL)
    return best
bias, rms = [], []
for h_, t_, lf_, wf_ in itertools.product((0.25, 0.30, 0.35), (1.50, 1.55, 1.60), (0.45, 0.55, 0.65), (0.42, 0.45, 0.48)):
    q = dict(P, h=h_, t=t_, lam_f=lf_, wf=wf_)
    r, kL = fit(mu1_tyre * V.wheel_ratio(m0, v, q))
    bias.append(100 * (kL / kL_true - 1)); rms.append(math.sqrt(r / len(v)))
bias, rms = np.array(bias), np.array(rms)
i_best = int(np.argmin(rms))
res = {"kappa_L_bias_%_range_over_priors": [round(float(bias.min()), 1), round(float(bias.max()), 1)],
       "kappa_L_bias_%_at_central_priors": round(float(bias[40]), 1),
       "bias_%_of_best_fitting_prior": round(float(bias[i_best]), 1), "best_rms": round(float(rms[i_best]), 3),
       "rms_range": [round(float(rms.min()), 3), round(float(rms.max()), 3)], "n_prior_combinations": len(bias)}
print(json.dumps(res, indent=1)); json.dump(res, open(RESULTS / "c8c_band.json", "w"), indent=1)
