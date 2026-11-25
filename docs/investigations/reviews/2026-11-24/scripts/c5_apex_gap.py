"""Check 5: apex sampling bias with the real OpenF1 gap pattern (MATHEMATICAL_MODEL 4.6, identity 12).

The sample gap that contains an apex is a length-biased draw, so the bias formula needs
dt_eff = E[G^2]/E[G], not the mean or median gap.

Usage: python c5_apex_gap.py [path to car_data.json]  (default: data/probe/2026-11-21/car_data.json in the repo)
"""
import datetime as dt
import json
import random
import sys
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd


path = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[5] / "data/probe/2026-11-21/car_data.json")
rows = json.load(open(path))
ts = sorted(dt.datetime.fromisoformat(r["date"].replace("Z", "+00:00")) for r in rows)
g = [(b - a).total_seconds() for a, b in zip(ts, ts[1:]) if (b - a).total_seconds() > 0]
gs = sorted(g)
m1 = sum(g) / len(g)
m2 = sum(x * x for x in g) / len(g)
print(f"gaps n={len(g)} median={gs[len(gs)//2]:.3f} p90={gs[int(0.9*len(gs))]:.3f} max={max(g):.3f} "
      f"mean={m1:.4f} E[G2]/E[G]={m2/m1:.4f}")

random.seed(0)
a_b, a_a = 40.0, 12.0                 # m/s^2 braking into the apex, accelerating out (illustrative)
H = a_a * a_b / (a_a + a_b)
N, tot = 200_000, 0.0
for _ in range(N):                    # renewal process built from the empirical gaps
    t0, t = random.uniform(50, 60), 0.0
    while True:
        gi = random.choice(g)
        if t + gi > t0:
            break
        t += gi
    tot += min(a_b * (t0 - t), a_a * (t + gi - t0))
print(f"simulated mean bias {tot/N:.4f} m/s")
print(f"formula: mean gap {m1/2*H:.4f}, E[G2]/E[G] {m2/m1/2*H:.4f}, 0.27 s {0.27/2*H:.4f}")
