"""Does a curvature-rate penalty make the free line's mesh lap time agree with an independent fine re-evaluation?
Writes outputs/w5/regularise.json. MODELLED, exploratory (study not frozen)."""
import json
from pathlib import Path

import numpy as np

from parc.lab.free_trajectory import solve_free_trajectory_min_time
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.track_io import _resample_closed, load_tumftm_csv, load_world_track_data

ROOT = Path(__file__).resolve().parents[1]
env = envelope_from_capability(
    ROOT / "tests/world/fixtures/ggv/ggv_capability.json", top_knot_policy="cap_at_last_valid"
).envelope
loaders = {
    "monza": lambda ds: load_tumftm_csv(ROOT / "data/sources/tumftm/e59595d1f357/tracks/Monza.csv", ds_m=ds, curvature_window_m=60.0),
    "rise": lambda ds: load_world_track_data(ROOT / "world/public/tracks/rwanda_official_short/track_data.json", ds_m=ds, curvature_window_m=60.0),
}
out = {"label": "MODELLED, exploratory", "runs": []}
for name, loader in loaders.items():
    for ds in (20.0,):
        t = loader(ds)
        for w in (0.0, 1e-3, 1e-2, 1e-1, 1.0):
            row = {"track": name, "ds_m": ds, "curvature_rate_weight": w}
            try:
                r = solve_free_trajectory_min_time(t.corridor, env, boundary_margin_m=0.10, car_half_width_m=0.95, curvature_rate_weight=w, max_iterations=3000)
            except RuntimeError as exc:
                row["failed"] = str(exc)[:120]
                out["runs"].append(row); print(row, flush=True); continue
            path = t.centreline_xy + r.lateral_offset_m[:, None] * t.left_normal_xy
            row["ocp_lap_s"] = round(r.lap_time_s, 3)
            row["ipopt"] = r.solver_status
            for rds, win in ((10.0, 0.0), (10.0, 40.0)):
                c, _, _ = _resample_closed(path, np.ones(len(path)), np.ones(len(path)), rds, win)
                key = f"reeval_ds{int(rds)}_win{int(win)}"
                try:
                    row[key] = round(solve_qss(TrackLine(c.ds_m, c.curvature_inv_m), env).lap_time_s, 3)
                except ValueError:
                    row[key] = "below_15mps_knot"
            out["runs"].append(row)
            print(row, flush=True)
(ROOT / "outputs/w5/regularise.json").write_text(json.dumps(out, indent=2))
