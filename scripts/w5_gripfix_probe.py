"""W5 grip fix probe (2026-12-04): stadium K24 ds15, three solves, station-level check on the verifier's 2 m grid.
  .venv/bin/python scripts/w5_gripfix_probe.py
"""

import importlib.util
import time
from pathlib import Path

import numpy as np

from parc.lab import verify_lap as V
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.spline_line import line_file, solve_spline_line

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests" / "world" / "fixtures" / "ggv" / "ggv_capability.json"
spec = importlib.util.spec_from_file_location("gripfix_tests", ROOT / "tests" / "lab" / "test_w5_gripfix.py")
tmod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tmod)

env = envelope_from_capability(CAP, top_knot_policy="cap_at_last_valid").envelope
ref = tmod.stadium_ref()
CONFIGS = [
    ("a_verifier_ds15", dict(ds_m=15.0, grip_model="verifier")),
    ("d_verifier_ds7.5", dict(ds_m=7.5, grip_model="verifier")),
    ("e_verifier_ds15_sub1", dict(ds_m=15.0, grip_model="verifier", subsample=1)),
]
for name, kw in CONFIGS:
    kw = dict(kw)
    dsm = kw.pop("ds_m")
    t0 = time.time()
    try:
        r = solve_spline_line(ref, env, n_control_points=24, ds_m=dsm, car_half_length_m=2.75, corridor_check_ds_m=2.0, **kw)
    except Exception as exc:  # noqa: BLE001 - the probe reports the failure
        print(name, "FAILED", str(exc)[:200], f"{time.time() - t0:.0f}s", flush=True)
        continue
    fine = tmod._fine_check(line_file(ref, r, car_half_length_m=2.75), 1.0)
    long_fine = max(fine["drive_excess_max_mps2"], fine["brake_excess_max_mps2"])
    geo = V.rebuild_path(line_file(ref, r, car_half_length_m=2.75), 2.0)
    cap = V.CapabilityArrays(CAP, "cap_at_last_valid")
    w_q = np.interp(geo["s_ref_m"] * (float(r.reference_length_m) / float(geo["ref_length_m"])), r.node_s_m.tolist() + [float(r.reference_length_m)], (np.append(r.speed_mps, r.speed_mps[0]) ** 2).tolist())
    util = np.abs(geo["kappa"]) * w_q / cap.ay_max(np.sqrt(w_q))
    i = int(np.argmax(util))
    print("  worst station s_ref=%.1f kappa=%.5f util=%.6f ocp_v=%.2f" % (geo["s_ref_m"][i], geo["kappa"][i], util[i], np.sqrt(w_q[i])), flush=True)
    v2 = V.verify_line(line_file(ref, r, car_half_length_m=2.75), CAP, ds_m=2.0, check_boundary=False)
    print(name, r.solver_status, f"lap={r.lap_time_s:.4f}", f"ver={v2['verifier_lap_time_s']:.4f}",
          f"util={fine['lateral_utilisation_max']:.6f}", f"long={long_fine:.6f}", f"{time.time() - t0:.0f}s", flush=True)
