"""Independent re-evaluation of a free-line solution: rebuild the path as a polyline, take its curvature from a
fresh spline at fine spacing, and run the fixed-line QSS on it. If the OCP exploited its own finite-difference
curvature, this lap time will be slower than the OCP lap time. Writes outputs/w5/reeval.json. MODELLED."""
import json
from pathlib import Path

import numpy as np

from parc.lab.compliance import check_compliance
from parc.lab.free_trajectory import solve_free_trajectory_min_time
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.track_io import _resample_closed, load_tumftm_csv, load_world_track_data

ROOT = Path(__file__).resolve().parents[1]
env = envelope_from_capability(
    ROOT / "tests/world/fixtures/ggv/ggv_capability.json", top_knot_policy="cap_at_last_valid"
).envelope
out = {"label": "MODELLED", "tracks": {}}
for name, loader in {
    "monza": lambda ds: load_tumftm_csv(ROOT / "data/sources/tumftm/e59595d1f357/tracks/Monza.csv", ds_m=ds, curvature_window_m=60.0),
    "rise": lambda ds: load_world_track_data(ROOT / "world/public/tracks/rwanda_official_short/track_data.json", ds_m=ds, curvature_window_m=60.0),
}.items():
    t = loader(20.0)
    r = solve_free_trajectory_min_time(t.corridor, env, boundary_margin_m=0.10, car_half_width_m=0.95)
    path = t.centreline_xy + r.lateral_offset_m[:, None] * t.left_normal_xy
    row = {"ocp_lap_s": round(r.lap_time_s, 4), "ocp_nodes": len(r.speed_mps)}
    for ds in (10.0, 5.0):
        for window in (0.0, 40.0, 80.0):
            c, _, _ = _resample_closed(path, np.ones(len(path)), np.ones(len(path)), ds, window)
            key = f"requss_ds{int(ds)}_window{int(window)}"
            row[key + "_max_abs_curvature"] = round(float(np.max(np.abs(c.curvature_inv_m))), 4)
            try:
                row[key + "_lap_s"] = round(solve_qss(TrackLine(c.ds_m, c.curvature_inv_m), env).lap_time_s, 4)
            except ValueError as exc:
                row[key + "_lap_s"] = f"needs speed below the 15 m/s knot: {exc}"
    row["path_length_m"] = round(float(np.sum(r.path_segment_length_m)), 2)
    row["centreline_length_m"] = round(t.corridor.length_m, 2)
    out["tracks"][name] = row
    print(name, row, flush=True)
(ROOT / "outputs/w5/reeval.json").write_text(json.dumps(out, indent=2))
