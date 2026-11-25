"""Check 4: the cornering line a_y = mu g + mu kappa_L v^2 (MATHEMATICAL_MODEL 4.4, 4.11).

  A. fit it to LibreCorsa's LC26 reference cornering-limit table and to the simulator's own curve
     (docs/physics/lc26-lateral-g.csv at the pinned commit)
  B. what tyre load sensitivity does to the line and to the L/D cross-check (one mu assumed)
"""
import json
import numpy as np
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


g = 9.81
ref = {86.4: 2.37513, 144: 2.66055, 180: 2.91539, 216: 3.32314, 248.4: 3.98573}
sim = {86.4: 2.03388, 144: 2.77101, 180: 3.32823, 216: 3.90188, 248.4: 4.27164}
out = {}
for name, tab in (("reference_data", ref), ("simulator", sim)):
    v = np.array(list(tab)) / 3.6
    ay = np.array(list(tab.values())) * g
    X1 = np.c_[np.ones_like(v), v ** 2]
    c, res1, *_ = np.linalg.lstsq(X1, ay, rcond=None)
    X2 = np.c_[np.ones_like(v), v ** 2, v ** 4]
    c2, *_ = np.linalg.lstsq(X2, ay, rcond=None)
    rms1 = float(np.sqrt(np.mean((X1 @ c - ay) ** 2)))
    out[name] = {"mu_g_intercept_ms2": round(c[0], 2), "implied_mu": round(c[0] / g, 3),
                 "slope_mu_kL_per_m": float(f"{c[1]:.3e}"), "linear_rms_ms2": round(rms1, 2),
                 "v4_term_sign": "convex (aero load grows faster than v^2: ride height)" if c2[2] > 0 else "concave (load sensitivity)"}

# B: load sensitivity taken from LibreCorsa's own f12026-car tyre table (docs/physics/tyre-mu-vs-load.csv)
fz_kN = np.array([2, 4, 6, 8, 10]); mu_tab = np.array([2.065, 1.833, 1.7082, 1.5964, 1.5052])
m, rho, cla, cda = 800.0, 1.225, 5.70, 1.216       # LibreCorsa F12026 config, Z-mode
kL, kD = rho * cla / (2 * m), rho * cda / (2 * m)
v = np.linspace(20, 85, 40)
fz_per_tyre = m * (g + kL * v ** 2) / 4 / 1000
mu_eff = np.interp(fz_per_tyre, fz_kN, mu_tab)
ay = mu_eff * (g + kL * v ** 2)
c, *_ = np.linalg.lstsq(np.c_[np.ones_like(v), v ** 2], ay, rcond=None)
mu_hat = c[0] / g
kL_hat = c[1] / mu_hat
out["load_sensitivity_librecorsa_tyre"] = {"mu_at_static_load": round(float(np.interp(m * g / 4000, fz_kN, mu_tab)), 3),
    "mu_at_300kmh_load": round(float(np.interp(m * (g + kL * (300 / 3.6) ** 2) / 4000, fz_kN, mu_tab)), 3),
    "fitted_mu": round(mu_hat, 3), "true_kL": float(f"{kL:.3e}"), "fitted_kL": float(f"{kL_hat:.3e}"),
    "LD_true": round(kL / kD, 3), "LD_from_telemetry_formula": round(kL_hat / kD, 3),
    "LD_bias_pct": round(100 * (kL_hat / kD - kL / kD) / (kL / kD), 1)}
print(json.dumps(out, indent=1))
json.dump(out, open(RESULTS / "c4.json", "w"), indent=1)
