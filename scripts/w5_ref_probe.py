"""W5 probe: smooth reference curve on the World packs for several sigma (length, peak curvature, displacement, narrowest corridor). MODELLED, ASSUMED sigma."""
import json, sys, time
from pathlib import Path
import numpy as np
from parc.lab.ref_curve import load_reference
ROOT = Path(__file__).resolve().parents[1]
PACKS = {"rise": "rwanda_official_short", "monza": "monza", "silverstone": "silverstone", "spa": "spa", "catalunya": "catalunya", "spielberg": "spielberg"}
out = {}
for name in sys.argv[1].split(",") if len(sys.argv) > 1 else PACKS:
    for sigma in (4.0, 6.0, 8.0, 10.0):
        t = time.time()
        r = load_reference(str(ROOT / "world/public/tracks" / PACKS[name] / "track_data.json"), kind="world_track_data", sigma_m=sigma)
        row = dict(sigma_m=sigma, length_m=round(r.length_m, 2), raw_length_m=round(r.raw_length_m, 2), kappa_max=round(r.max_abs_curvature, 4),
                   disp_max_m=round(float(np.max(np.hypot(*(r.xy - r.raw_xy).T))), 2), min_left_m=round(float(r.left_avail_m.min()), 2),
                   min_right_m=round(float(r.right_avail_m.min()), 2), secs=round(time.time() - t, 1))
        out[f"{name}|{sigma}"] = row
        print(name, row, flush=True)
(ROOT / "outputs/w5/spline").mkdir(parents=True, exist_ok=True)
(ROOT / "outputs/w5/spline/ref_probe_small_sigma.json").write_text(json.dumps(out, indent=1))
