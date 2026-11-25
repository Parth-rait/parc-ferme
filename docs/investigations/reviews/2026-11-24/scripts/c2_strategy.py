"""Check 2: the closed-form strategy identities (MATHEMATICAL_MODEL 3.2, 3.8; identities 4-6).

Discrete race of T laps, linear wear, compound offsets, fuel common to all strategies (dropped).
Age convention: the first lap on a new set has age a0 (0 or 1).
  1. one-stop optimum s* = (k2 T + do)/(k1 + k2)  vs brute force; discrete correction
  2. n-stop count n*+1 = T sqrt(k / 2L)            vs brute force
  3. the safety-car claim "optimum stint count x 1/sqrt(0.55)" vs the exact single-SC decision
"""
import itertools
import json
import math

import numpy as np
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)



def stint_cost(o, k, n, a0=0):
    # sum over laps of o + k*age, ages a0 .. a0+n-1
    return n * o + k * (n * a0 + n * (n - 1) / 2)


def one_stop_bruteforce(T, o1, k1, o2, k2, a0=0, min_stint=1):
    best = None
    for s in range(min_stint, T - min_stint + 1):
        c = stint_cost(o1, k1, s, a0) + stint_cost(o2, k2, T - s, a0)
        if best is None or c < best[1]:
            best = (s, c)
    return best


out = {"one_stop": []}
rng = np.random.default_rng(3)
max_err_formula, max_err_corrected = 0.0, 0.0
for _ in range(2000):
    T = int(rng.integers(44, 78))
    k1, k2 = rng.uniform(0.02, 0.15, 2)
    o1, o2 = rng.uniform(-0.8, 0.8, 2)
    a0 = int(rng.integers(0, 2))
    s_bf, _ = one_stop_bruteforce(T, o1, k1, o2, k2, a0)
    do = o2 - o1
    s_formula = (k2 * T + do) / (k1 + k2)
    s_corr = s_formula + (k1 - k2) * (0.5 - a0) / (k1 + k2)
    if 1 < s_formula < T - 1:
        max_err_formula = max(max_err_formula, abs(s_bf - s_formula))
        max_err_corrected = max(max_err_corrected, abs(s_bf - s_corr))
out["one_stop_max_abs_err_laps"] = {"spec_formula": round(max_err_formula, 3), "with_discrete_correction": round(max_err_corrected, 3)}
out["one_stop_note"] = "do = o2 - o1; discrete optimum = ceil((k2 T + do - k2 - (k1 - k2) a0)/(k1 + k2)); the age convention a0 moves s* by -(k1-k2) a0/(k1+k2)"

# 2. n-stop count, single compound, equal stints, brute force over all stint splits (continuous optimum vs discrete)
def best_n_stops(T, k, L):
    costs = {}
    for n in range(0, 5):
        m = n + 1
        base, extra = divmod(T, m)
        lens = [base + 1] * extra + [base] * (m - extra)
        costs[n] = sum(stint_cost(0, k, x) for x in lens) + n * L
    return min(costs, key=costs.get), costs

rows = []
for T, k, L in [(57, 0.06, 22), (57, 0.10, 22), (57, 0.15, 20), (70, 0.08, 18), (44, 0.12, 21), (57, 0.06, 22 * 0.55)]:
    n_bf, costs = best_n_stops(T, k, L)
    n_cont = T * math.sqrt(k / (2 * L)) - 1
    rows.append({"T": T, "k": k, "L": L, "n_bruteforce": n_bf, "n_continuous": round(n_cont, 2)})
out["n_stops"] = rows

# 3. Safety car. One-stop race, rho = 0.55. SC starts at lap l (whole lap neutralised, as Task 10 does).
# Exact: compare best plan that stops under SC at l with best plan that does not.
T, o1, k1, o2, k2, L, rho = 57, -0.3, 0.07, 0.3, 0.04, 22.0, 0.55
s_star, c_star = one_stop_bruteforce(T, o1, k1, o2, k2)
window = []
for l in range(2, T - 1):
    c_sc = stint_cost(o1, k1, l) + stint_cost(o2, k2, T - l) + rho * L
    c_green = c_star + L
    window.append((l, c_sc < c_green))
inside = [l for l, ok in window if ok]
half_width_exact = (max(inside) - min(inside)) / 2 if inside else 0
half_width_formula = math.sqrt(2 * (1 - rho) * L / (k1 + k2))
out["sc_window"] = {"s_star": s_star, "pit_under_sc_if_lap_in": [min(inside), max(inside)],
                    "half_width_exact_laps": half_width_exact,
                    "half_width_formula_laps": round(half_width_formula, 2),
                    "spec_claim_stint_count_factor": round(1 / math.sqrt(rho), 3)}
# Does an SC ever justify an extra stop (one-stop -> two-stop) in this race?
def cost_plan(stops, sc_lap):
    # stops: sorted list of stop laps, compounds alternate 1,2,2...
    comps = [(o1, k1)] + [(o2, k2)] * len(stops)
    edges = [0] + list(stops) + [T]
    c = sum(stint_cost(o, k, edges[i + 1] - edges[i]) for i, (o, k) in enumerate(comps))
    c += sum((rho * L if s == sc_lap else L) for s in stops)
    return c
extra_stop_laps = []
for l in range(2, T - 1):
    best1 = min(cost_plan([s], l) for s in range(1, T))
    best2 = min(cost_plan([a, b], l) for a in range(1, T) for b in range(a + 1, T))
    if best2 < best1:
        extra_stop_laps.append(l)
out["sc_extra_stop"] = {"laps_where_two_stop_beats_one_stop_with_sc": extra_stop_laps[:3] + (["..."] if len(extra_stop_laps) > 3 else []) + extra_stop_laps[-1:] if extra_stop_laps else []}
# scan: when does one SC turn a one-stop into a two-stop?
scan = []
for kk in (0.055, 0.07, 0.085, 0.10):
    global_k = kk
    k1_, k2_ = kk * 1.2, kk * 0.8
    def cp(stops, sc_lap, k1_=k1_, k2_=k2_):
        comps = [(o1, k1_)] + [(o2, k2_)] * len(stops)
        edges = [0] + list(stops) + [T]
        c = sum(stint_cost(o, k, edges[i + 1] - edges[i]) for i, (o, k) in enumerate(comps))
        return c + sum((rho * L if s == sc_lap else L) for s in stops)
    green1 = min(cp([s], -1) for s in range(1, T)); green2 = min(cp([a, b], -1) for a in range(1, T) for b in range(a + 1, T))
    laps = []
    for l in range(2, T - 1):
        b1 = min(cp([s], l) for s in range(1, T)); b2 = min(cp([a, b], l) for a in range(1, T) for b in range(a + 1, T))
        if b2 < b1: laps.append(l)
    nc = T * math.sqrt(kk / (2 * L)) - 1
    nc_sc = T * math.sqrt(kk / (2 * rho * L)) - 1
    scan.append({"k_mean": kk, "green_best": 1 if green1 <= green2 else 2, "n_cont_green": round(nc, 2), "n_cont_if_all_stops_discounted": round(nc_sc, 2),
                 "sc_laps_where_two_stop_wins": f"{len(laps)} of {T-3}" + (f" (laps {min(laps)}-{max(laps)})" if laps else "")})
out["sc_scan"] = scan
print(json.dumps(out, indent=1))
json.dump(out, open(RESULTS / "c2.json", "w"), indent=1)
