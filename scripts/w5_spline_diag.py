"""W5 diagnostic: IPOPT robustness of the spline OCP on a case that failed (K=36). Tries option sets and a continuation warm start."""
import json, sys, time
from pathlib import Path
import numpy as np
from parc.lab import verify_lap as V
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.ref_curve import load_reference
from parc.lab.spline_line import line_file, resample_control_points, solve_spline_line
ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests/world/fixtures/ggv/ggv_capability.json"
track, sigma = sys.argv[1], float(sys.argv[2])
packs = {"rise": "rwanda_official_short", "monza": "monza"}
env = envelope_from_capability(CAP, top_knot_policy="cap_at_last_valid").envelope
ref = load_reference(str(ROOT / "world/public/tracks" / packs[track] / "track_data.json"), kind="world_track_data", sigma_m=sigma)
base = solve_spline_line(ref, env, n_control_points=24, ds_m=20.0, car_half_length_m=2.75)
print("K24 base", base.lap_time_s, base.solver_status, flush=True)
variants = {
    "default": {},
    "adaptive_mu": {"ipopt.mu_strategy": "adaptive"},
    "bound_relax": {"ipopt.bound_relax_factor": 1e-6, "ipopt.constr_viol_tol": 1e-6},
    "lbfgs": {"ipopt.hessian_approximation": "limited-memory"},
    "adaptive_mu_relax": {"ipopt.mu_strategy": "adaptive", "ipopt.bound_relax_factor": 1e-6, "ipopt.constr_viol_tol": 1e-6},
}
res = {}
for k in (36, 48, 72):
    for name, opts in variants.items():
        for warm in (False, True):
            t = time.time()
            tag = f"K{k}|{name}|{'warm' if warm else 'cold'}"
            try:
                r = solve_spline_line(ref, env, n_control_points=k, ds_m=20.0, car_half_length_m=2.75, ipopt_options=opts,
                                      initial_control_points_m=resample_control_points(base, k) if warm else None,
                                      initial_speed_mps=base.speed_mps if warm else None)
                res[tag] = dict(lap=round(r.lap_time_s, 3), status=r.solver_status, it=r.iterations, secs=round(time.time() - t, 1))
            except Exception as exc:  # noqa: BLE001
                res[tag] = dict(failed=str(exc)[:90], secs=round(time.time() - t, 1))
            print(tag, res[tag], flush=True)
(ROOT / f"outputs/w5/spline/diag_{track}_s{int(sigma)}.json").write_text(json.dumps(res, indent=1))
