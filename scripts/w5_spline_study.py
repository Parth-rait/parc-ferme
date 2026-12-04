"""W5 spline-line study (registered in config/lab/w5_study.json, v0.3): control-point convergence (K), mesh convergence (ds),
several initialisations, every solution re-evaluated by the independent verifier (verify_lap.py).

  .venv/bin/python scripts/w5_spline_study.py --track monza [--styles qualifying] [--policy cap_at_last_valid] [--quick]

Writes outputs/w5/spline/study_<track>_<policy>.json (appended after every run) and outputs/w5/spline/lines/*.json.
Nothing existing is overwritten or deleted. All lap times MODELLED; car size and clearance ASSUMED (study file).
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np

from parc.lab import verify_lap as V
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.ref_curve import load_reference
from parc.lab.spline_line import line_file, resample_control_points, solve_spline_line_robust
from parc.lab.styles import make_style

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests" / "world" / "fixtures" / "ggv" / "ggv_capability.json"
PACKS = {"rise": "rwanda_official_short", "monza": "monza", "silverstone": "silverstone", "spa": "spa", "catalunya": "catalunya", "spielberg": "spielberg"}
HALF_LENGTH = 2.75  # ASSUMED car half length (m)


def inits(ref, k):
    rng = np.random.default_rng(20260603)
    amp = float(min(ref.left_avail_m.min(), ref.right_avail_m.min())) - 1.05
    return {
        "qss_centreline": (None, 0.995),
        "qss_centreline_speed_x0.9": (None, 0.9),
        "linear_ramp_offsets_half_corridor": (np.linspace(-0.5, 0.5, k) * amp, 0.995),
        "random_offsets_seed_20260603_amplitude_0.3_corridor": (rng.uniform(-0.3, 0.3, k) * amp, 0.995),
    }


SUBSAMPLE = 2


def one(ref, env, k, ds, init_name, c0, speed_scale, style, policy, out, tag, save_line, v0=None):
    row = {"K": k, "ds_m": ds, "init": init_name, "style": style.name, "subsample": SUBSAMPLE}
    t = time.time()
    try:
        r = solve_spline_line_robust(ref, env, n_control_points=k, ds_m=ds, car_half_length_m=HALF_LENGTH, style=style,
                              initial_control_points_m=c0, initial_speed_scale=speed_scale, initial_speed_mps=v0, subsample=SUBSAMPLE)
    except Exception as exc:  # noqa: BLE001 - recorded as the result
        row["failed"] = str(exc)[:200]
        row["secs"] = round(time.time() - t, 1)
        out.append(row)
        print(tag, row, flush=True)
        return None
    row.update(ocp_lap_s=round(r.lap_time_s, 4), ipopt=r.solver_status, iterations=r.iterations, secs=round(time.time() - t, 1),
               ocp_max_lateral_util=round(r.max_lateral_utilisation, 6), max_abs_offset_m=round(float(np.max(np.abs(r.offset_m))), 3))
    row["solver_attempts"] = [f"{x['options']}:{x.get('status', 'failed')}" for x in r.solver_attempts]
    line = line_file(ref, r, car_half_length_m=HALF_LENGTH)
    v2 = V.verify_line(line, CAP, top_knot_policy=policy, ds_m=2.0)
    v1 = V.verify_line(line, CAP, top_knot_policy=policy, ds_m=1.0, check_boundary=False)
    row.update(
        verifier_lap_ds2_s=round(v2["verifier_lap_time_s"], 4), verifier_lap_ds1_s=round(v1["verifier_lap_time_s"], 4),
        reevaluation_gap_fraction=round(v2["reevaluation_gap_fraction"], 5), reevaluation_gap_s=round(v2["reevaluation_gap_s"], 4),
        verifier_ds_change_s=round(v2["verifier_lap_time_s"] - v1["verifier_lap_time_s"], 4),
        ocp_profile_on_fine_path=v2["ocp_profile_on_fine_path"], needs_below_knot_nodes=v2["needs_speed_below_lowest_knot_nodes"],
        boundary_full_car_margin_min_m=round(v2["boundary_full_car"]["margin_min_m"], 4),
        boundary_width_only_margin_min_m=round(v2["boundary_width_only"]["margin_min_m"], 4),
        path_length_m=round(v2["path_length_m"], 2), path_curvature_abs_max=round(v2["path_curvature_abs_max"], 4),
    )
    if save_line:
        d = ROOT / "outputs/w5/spline/lines"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{tag}.json").write_text(json.dumps(line))
    out.append(row)
    print(tag, {k_: row[k_] for k_ in ("ocp_lap_s", "verifier_lap_ds2_s", "reevaluation_gap_fraction", "boundary_full_car_margin_min_m", "ipopt", "secs")}, flush=True)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", required=True)
    ap.add_argument("--styles", default="qualifying")
    ap.add_argument("--policy", default="cap_at_last_valid")
    ap.add_argument("--ks", default="24,36,48,72,96")
    ap.add_argument("--meshes", default="40,20,10")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--tag", default="r2")
    ap.add_argument("--sigma", type=float, default=8.0)
    ap.add_argument("--ds", type=float, default=20.0)
    ap.add_argument("--continuation", action="store_true", help="warm-start each K from the previous K")
    ap.add_argument("--subsample", type=int, default=2)
    a = ap.parse_args()
    global SUBSAMPLE
    SUBSAMPLE = a.subsample
    env = envelope_from_capability(CAP, top_knot_policy=a.policy).envelope
    ref = load_reference(str(ROOT / "world/public/tracks" / PACKS[a.track] / "track_data.json"), kind="world_track_data", sigma_m=a.sigma)
    print(a.track, "reference length", round(ref.length_m, 1), "kmax", round(ref.max_abs_curvature, 4), flush=True)
    outdir = ROOT / "outputs/w5/spline"
    outdir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    path = outdir / f"study_{a.track}_{a.policy}_{a.tag}.json"

    def flush():
        path.write_text(json.dumps({"label": "MODELLED; ASSUMED car/clearance/sigma; study v0.3 not frozen", "track": a.track, "policy": a.policy,
                                    "reference": {"sigma_m": a.sigma, "length_m": ref.length_m, "raw_length_m": ref.raw_length_m, "kappa_max": ref.max_abs_curvature},
                                    "runs": rows}, indent=1))

    for style_name in a.styles.split(","):
        style = make_style(style_name)
        # control-point convergence at the 20 m mesh
        prev = None
        for k in [int(x) for x in a.ks.split(",")]:
            if ref.length_m / k < 3 * a.ds:
                continue
            c0 = resample_control_points(prev, k) if (a.continuation and prev is not None) else None
            v0 = prev.speed_mps if (a.continuation and prev is not None) else None
            r = one(ref, env, k, a.ds, "continuation" if c0 is not None else "qss_centreline", c0, 0.995, style, a.policy, rows,
                    f"{a.track}_{style_name}_K{k}_ds{int(a.ds)}_centre_{a.tag}", True, v0)
            prev = r if r is not None else prev
            flush()
        if style_name != "qualifying" or a.quick:
            continue
        # mesh convergence at K = 48
        for ds in [float(x) for x in a.meshes.split(",") if float(x) != a.ds]:
            one(ref, env, 48, ds, "qss_centreline", None, 0.995, style, a.policy, rows, f"{a.track}_{style_name}_K48_ds{int(ds)}_centre_{a.tag}", True)
            flush()
        # initialisations at K = 48, ds = 20
        for name, (c0, sc) in list(inits(ref, 48).items())[1:]:
            one(ref, env, 48, a.ds, name, c0, sc, style, a.policy, rows, f"{a.track}_{style_name}_K48_ds{int(a.ds)}_{name[:12]}_{a.tag}", True)
            flush()
    print("done", path)


if __name__ == "__main__":
    main()
