"""c8b: split longitudinal load transfer into its traction and braking parts (axle car of c8)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling scripts import under python -I
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)
import json, c8_vehicle as V
N = 3760
P = V.P
full, _ = V.lap_axle(N, P, P["fuel"])
none, _ = V.lap_axle(N, P, P["fuel"], lon=False)
# traction only: patch loads() so braking (ax < 0) sees no transfer
orig = V.loads
def loads_trac_only(m, v, ax, ay, prm, lat=True, lon=True):
    return orig(m, v, ax, ay, prm, lat, lon and ax > 0)
V.loads = loads_trac_only
trac, _ = V.lap_axle(N, P, P["fuel"])
V.loads = orig
res = {"no_longitudinal_transfer_s": round(none, 3), "traction_only_transfer_s": round(trac, 3), "full_transfer_s": round(full, 3),
       "traction_gain_s": round(trac - none, 3), "braking_cost_s": round(full - trac, 3)}
print(json.dumps(res, indent=1)); json.dump(res, open(RESULTS / "c8b_lt_split.json", "w"), indent=1)
