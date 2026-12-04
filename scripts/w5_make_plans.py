"""Build W5 control plans (LLD 4.5) from VERIFIED spline lines for RISE and the five F1 packs.

  .venv/bin/python scripts/w5_make_plans.py [--tracks rise,monza,...] [--styles race_pace,qualifying] [--K 48] [--ds 20]

For each track and style: solve the spline line (spline_line.py), re-evaluate it with the independent verifier
(verify_lap.py), run the sequential energy stage, and write outputs/w5/spline/plans_<tag>/<track>_<style>.json with the AI-grid
offsets (World frame: + right, relative to the World's own centre line, re-projected from the smooth reference) and
speeds. A plan whose verification fails the proposed tolerances (config/lab/w5_study.json, ASSUMED, not frozen) is written
with "accepted": false and must not be driven as an ideal-lap result. The v0 free-line script is kept as
scripts/w5_make_plans_freeline_v0.py. Hash sources: track = sha256 of the pack's track_data.json bytes; rules = compiled
rules hash (config/world/rules_compiled.sha256); car = the g-g-v export's car hash; ggv = sha256 of the capability bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from parc.lab import verify_lap as V
from parc.lab.energy_plan import deployment_benefits, harvest_from_speed, plan_energy
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.plan import WorldCompatibility, build_plan, plan_to_json
from parc.lab.qss import TrackLine
from parc.lab.ref_curve import load_reference
from parc.lab.rules import RuleSet
from parc.lab.spline_line import basis_matrices, line_file, solve_spline_line_robust
from parc.lab.styles import make_style

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests" / "world" / "fixtures" / "ggv" / "ggv_capability.json"
PACKS = {"rise": "rwanda_official_short", "monza": "monza", "silverstone": "silverstone", "spa": "spa", "catalunya": "catalunya", "spielberg": "spielberg"}
MASS_KG = 804.0  # MODELLED, g-g-v context
SIGMA = 8.0  # ASSUMED
HALF_LENGTH = 2.75  # ASSUMED


def world_offsets_right(ref, result, fractions: np.ndarray) -> np.ndarray:
    """Lateral offset (m, + right) of the optimised path from the World's RAW centre line at lap fractions.

    The path is ref.xy + n(s) N (Lab frame, n + left). At each fraction the raw centre point P and tangent T are
    taken from the raw polyline; the path segment crossing the normal line through P gives the signed lateral distance.
    """
    n_pts = len(ref.xy)
    b0, _, _ = basis_matrices(ref.s_m, ref.length_m, result.n_control_points)
    nrm = ref.normal()
    path = ref.xy + (b0 @ result.control_points_m)[:, None] * nrm
    raw = ref.raw_xy
    traw = np.roll(raw, -1, axis=0) - np.roll(raw, 1, axis=0)
    traw /= np.hypot(traw[:, 0], traw[:, 1])[:, None]
    nraw = np.column_stack([-traw[:, 1], traw[:, 0]])
    out = np.empty(len(fractions))
    for a, f in enumerate(fractions):
        x = (f % 1.0) * n_pts
        j = int(np.floor(x)) % n_pts
        w = x - np.floor(x)
        p = raw[j] * (1 - w) + raw[(j + 1) % n_pts] * w
        t = traw[j] * (1 - w) + traw[(j + 1) % n_pts] * w
        t /= np.hypot(*t)
        nn = np.array([-t[1], t[0]])
        idx = (j + np.arange(-60, 61)) % n_pts
        tc = (path[idx] - p) @ t
        lat = (path[idx] - p) @ nn
        cross = np.nonzero((tc[:-1] <= 0) & (tc[1:] > 0))[0]
        if len(cross):
            k = cross[np.argmin(np.abs(cross - 60))]
            wk = -tc[k] / (tc[k + 1] - tc[k])
            out[a] = lat[k] * (1 - wk) + lat[k + 1] * wk
        else:
            out[a] = lat[int(np.argmin(np.abs(tc)))]
    return -out  # + right


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks", default=",".join(PACKS))
    ap.add_argument("--styles", default="race_pace,qualifying")
    ap.add_argument("--K", type=int, default=48)
    ap.add_argument("--ds", type=float, default=20.0)
    ap.add_argument("--policy", default="cap_at_last_valid")
    ap.add_argument("--tag", default="r3", help="output directory suffix; earlier plan sets are never overwritten")
    args = ap.parse_args()
    study = json.loads((ROOT / "config/lab/w5_study.json").read_text())
    tol = study["spline_line"]["verification_tolerances"]
    cap = envelope_from_capability(CAP, top_knot_policy=args.policy)
    env = cap.envelope
    ggv_doc = json.loads(CAP.read_text())
    rules = RuleSet.from_yaml(ROOT / "config/rules/2026/fia-section-c-issue-21.yaml")
    rules_hash = (ROOT / "config/world/rules_compiled.sha256").read_text().split()[0]
    car_hash = ggv_doc["manifest"]["config_hashes"]["car"]["hash"]
    out = ROOT / "outputs" / "w5" / "spline" / f"plans_{args.tag}"
    out.mkdir(parents=True, exist_ok=True)
    summary: dict = {}
    for name in args.tracks.split(","):
        path = ROOT / "world/public/tracks" / PACKS[name] / "track_data.json"
        if not path.exists():
            summary[name] = {"skipped": "pack not on disk"}
            continue
        raw_bytes = path.read_bytes()
        meta = json.loads(raw_bytes)["metadata"]
        track_hash = "sha256:" + hashlib.sha256(raw_bytes).hexdigest()
        ref = load_reference(str(path), kind="world_track_data", sigma_m=SIGMA)
        compat = WorldCompatibility(
            world_commit=ggv_doc["manifest"]["world_commit"], car_config_hash=car_hash, rules_config_hash=rules_hash,
            track_config_hash=track_hash, ggv_export_hash=cap.export_hash,
        )
        n_ai = int(round(float(meta["lengthMeters"]) / 2.0))  # the World's AI grid: round(L / 2 m)
        for style_name in args.styles.split(","):
            style = make_style(style_name)
            row: dict = {}
            tag = f"{name}|{style_name}"
            try:
                r = solve_spline_line_robust(ref, env, n_control_points=args.K, ds_m=args.ds, car_half_length_m=HALF_LENGTH, style=style)
            except (RuntimeError, ValueError) as exc:
                summary[tag] = {"failed": str(exc)[:200]}
                print(tag, summary[tag], flush=True)
                continue
            line = line_file(ref, r, car_half_length_m=HALF_LENGTH)
            ver = V.verify_line(line, CAP, top_knot_policy=args.policy, ds_m=2.0)
            ok = {
                "reevaluation_gap": abs(ver["reevaluation_gap_fraction"]) <= tol["reevaluation_gap_fraction_max"],
                "boundary_full_car": ver["boundary_full_car"]["margin_min_m"] >= tol["boundary_margin_min_m"],
                "lateral_utilisation": ver["ocp_profile_on_fine_path"]["lateral_utilisation_max"] <= tol["fine_path_lateral_utilisation_max"],
                "longitudinal": max(ver["ocp_profile_on_fine_path"]["drive_excess_max_mps2"], ver["ocp_profile_on_fine_path"]["brake_excess_max_mps2"]) <= tol["fine_path_longitudinal_excess_mps2_max"],
                "no_speed_below_lowest_knot": ver["ocp_profile_on_fine_path"]["below_lowest_knot_nodes"] == 0 and ver["needs_speed_below_lowest_knot_nodes"] == 0,
            }
            accepted = all(ok.values())
            line_seg = TrackLine(r.path_segment_length_m, r.path_curvature_inv_m)
            benefit, _, _ = deployment_benefits(line_seg, env, mass_kg=MASS_KG)
            harvest = harvest_from_speed(r.speed_mps, line_seg.ds_m, mass_kg=MASS_KG, rules=rules)
            e = plan_energy(style, speed_mps=r.speed_mps, ds_m=line_seg.ds_m, benefit_s_per_mj=benefit, initial_energy_mj=2.0, harvest_mj=harvest, rules=rules)
            frac_nodes = r.node_s_m / ref.length_m
            off_right_nodes = world_offsets_right(ref, r, frac_nodes)
            plan = build_plan(
                style=style, compat=compat, driver_id="SIM_DRIVER_01", s_m=frac_nodes * float(meta["lengthMeters"]), offset_left_m=-off_right_nodes,
                speed_mps=r.speed_mps, solver_status=r.solver_status, energy_soc_start_mj=float(e.schedule.soc_mj[0]),
                energy_soc_end_mj=float(e.schedule.soc_mj[-1]), deploy_kw=e.schedule.deployed_kw,
            )
            frac_ai = np.arange(n_ai) / n_ai
            offs_ai = world_offsets_right(ref, r, frac_ai)
            spd_ai = np.sqrt(np.interp(frac_ai * ref.length_m, np.append(r.node_s_m, ref.length_m), np.append(r.speed_mps**2, r.speed_mps[0] ** 2)))
            doc = plan_to_json(plan, offs_ai, spd_ai, planned_lap_time_s=r.lap_time_s)
            doc["verification"] = {
                "accepted": accepted, "checks": ok, "tolerances": tol, "label": "MODELLED; tolerances ASSUMED, study not frozen",
                "reevaluation_gap_fraction": ver["reevaluation_gap_fraction"], "verifier_lap_time_s": ver["verifier_lap_time_s"],
                "boundary_full_car_margin_min_m": ver["boundary_full_car"]["margin_min_m"],
                "fine_path": ver["ocp_profile_on_fine_path"],
            }
            doc["line"] = {"K": args.K, "mesh_ds_m": args.ds, "reference_sigma_m": SIGMA, "car_half_length_m": HALF_LENGTH,
                           "max_world_offset_m": float(np.max(np.abs(offs_ai)))}
            (out / f"{name}_{style_name}.json").write_text(json.dumps(doc))
            row.update(ocp_lap_s=round(r.lap_time_s, 3), verifier_lap_s=round(ver["verifier_lap_time_s"], 3), ipopt=r.solver_status,
                       accepted=accepted, failed_checks=[k for k, v in ok.items() if not v], plan_hash=plan.plan_hash,
                       soc_start_mj=round(float(e.schedule.soc_mj[0]), 4), soc_end_mj=round(plan.energy_soc_end_mj, 4),
                       max_world_offset_m=round(float(np.max(np.abs(offs_ai))), 2), n_ai=n_ai,
                       label="MODELLED; not driven in the World unless driven.json says so")
            summary[tag] = row
            print(tag, row, flush=True)
            (out.parent / f"plans_summary_{args.tag}.json").write_text(json.dumps(summary, indent=2))
    (out.parent / f"plans_summary_{args.tag}.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
