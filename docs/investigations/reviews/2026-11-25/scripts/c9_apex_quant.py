"""c9: apex minimum with irregular sampling AND whole-km/h speed (MM 4.6).

MM 4.6 says "the recorded minimum always overstates the true one". Sampling alone gives a bias >= 0, but
OpenF1 speed is in whole km/h, which can push the recorded minimum below the truth. The docs state the unit, not the
quantisation rule, so both nearest rounding (+-0.139 m/s) and truncation (0 to -0.278 m/s) are run.
Gaps: renewal process drawn from a gamma law matched to the 2026 probe (mean 0.262 s, E[G^2]/E[G] = 0.296 s).
"""
import json

import numpy as np
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


rng = np.random.default_rng(11)
mean, lb = 0.262, 0.296                      # mean gap and length-biased gap (MM 4.6, review c5)
var = lb * mean - mean ** 2                  # E[G^2] = lb * mean
shape, scale = mean ** 2 / var, var / mean
q = 1 / 3.6 / 2                              # half a km/h in m/s


def trial(kind, n=40000, conv="round"):
    out_samp, out_tot = [], []
    for _ in range(n):
        t0 = -rng.random() * 3.0             # random phase: start the renewal process well before the apex
        ts = t0 + np.cumsum(rng.gamma(shape, scale, 40))
        ts = ts[(ts > -1.5) & (ts < 1.5)]
        vmin = 20 + rng.random() * 40
        if kind == "cusp":                   # braking at 40 m/s^2 into accelerating at 12 m/s^2
            v = vmin + np.where(ts < 0, -40 * ts, 12 * ts)
        else:                                # smooth: v = vmin + 0.5 * vdd * t^2, vdd = 30 m/s^3
            v = vmin + 0.5 * 30 * ts ** 2
        rec = (np.round(v * 3.6) if conv == "round" else np.floor(v * 3.6)) / 3.6
        out_samp.append(v.min() - vmin); out_tot.append(rec.min() - vmin)
    s, t = np.array(out_samp), np.array(out_tot)
    return {"sampling_bias_mean_m/s": round(float(s.mean()), 4), "sampling_bias_min_m/s": round(float(s.min()), 4),
            "total_error_mean_m/s": round(float(t.mean()), 4), "total_error_min_m/s": round(float(t.min()), 4),
            "P(recorded min < true min)": round(float((t < 0).mean()), 3)}


res = {"half_km/h_m/s": round(q, 4), "cusp": trial("cusp"), "smooth": trial("smooth"),
       "cusp_if_truncated": trial("cusp", conv="floor"), "smooth_if_truncated": trial("smooth", conv="floor"),
       "gap_model": {"gamma_shape": round(shape, 3), "gamma_scale_s": round(scale, 4)}}
print(json.dumps(res, indent=1))
json.dump(res, open(RESULTS / "c9_apex_quant.json", "w"), indent=1)
