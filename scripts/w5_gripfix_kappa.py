"""W5 grip fix (2026-12-04): OCP geometry curvature (verifier reference method) vs verifier station curvature, stadium."""
import importlib.util
from pathlib import Path

import numpy as np

from parc.lab import verify_lap as V
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.spline_line import _verifier_reference_curvature, line_file, solve_spline_line

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests" / "world" / "fixtures" / "ggv" / "ggv_capability.json"
spec = importlib.util.spec_from_file_location("gripfix_tests", ROOT / "tests" / "lab" / "test_w5_gripfix.py")
tmod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tmod)
env = envelope_from_capability(CAP, top_knot_policy="cap_at_last_valid").envelope
ref = tmod.stadium_ref()
k_at, _ = _verifier_reference_curvature(ref)
r = solve_spline_line(ref, env, n_control_points=24, ds_m=15.0, car_half_length_m=2.75, corridor_check_ds_m=2.0)
line = line_file(ref, r, car_half_length_m=2.75)
geo = V.rebuild_path(line, 2.0)
L_ref = float(geo["ref_length_m"])
s_st = geo["s_ref_m"]
s_nodes = np.asarray(r.node_s_m, dtype=float)
kp_nodes = np.asarray(r.path_curvature_inv_m, dtype=float)
kp_at_st = np.interp(s_st, np.append(s_nodes, L_ref), np.append(kp_nodes, kp_nodes[0]))
for s0 in (100.0, 604.1, 1200.0):
    i = int(np.argmin(np.abs(s_st - s0)))
    print("s=%.1f verifier_kappa=%.6f ocp_kp=%.6f ref_v_kappa=%.6f" % (s_st[i], geo["kappa"][i], kp_at_st[i], float(k_at(np.array([s_st[i]]))[0])), flush=True)
m = np.abs(geo["kappa"]) > 2e-3
rel = np.abs(geo["kappa"] - kp_at_st)[m] / np.abs(geo["kappa"])[m]
print("max rel diff (|kappa|>2e-3): %.5f" % rel.max(), flush=True)
print("max abs diff: %.6f" % np.max(np.abs(geo["kappa"] - kp_at_st)), flush=True)
