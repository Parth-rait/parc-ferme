"""Build W5 control plans (LLD 4.5) for RISE and the five F1 packs. Gate PREPARATION only: nothing here is driven
in the World, and no result is accepted until the owner freezes the W5 study.

  .venv/bin/python scripts/w5_make_plans.py [--tracks rise,monza,...] [--rate-weight 0.0] [--styles race_pace,qualifying]

Writes outputs/w5/plans/<track>_<style>.json and outputs/w5/plans_summary.json. All lap times MODELLED.
Hash sources: track = sha256 of the pack's track_data.json bytes (as race-export.ts does); rules = the compiled-rules
hash in config/world/rules_compiled.sha256 (what a --rules-profile race records); car = the g-g-v export's car hash
(race-export has none); ggv = sha256 of the capability file bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from parc.lab.compliance import check_compliance
from parc.lab.energy_plan import deployment_benefits, harvest_from_speed, plan_energy
from parc.lab.free_trajectory import solve_free_trajectory_min_time
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.plan import WorldCompatibility, build_plan, plan_to_json, to_ai_grid
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.rules import RuleSet
from parc.lab.styles import make_style
from parc.lab.track_io import _resample_closed, load_world_track_data

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests" / "world" / "fixtures" / "ggv" / "ggv_capability.json"
TRACKS = {
    "rise": ROOT / "world/public/tracks/rwanda_official_short/track_data.json",
    **{k: ROOT / f"world/public/tracks/{k}/track_data.json" for k in ("monza", "silverstone", "spa", "catalunya", "spielberg")},
}
MASS_KG = 804.0  # MODELLED, g-g-v context


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks", default=",".join(TRACKS))
    ap.add_argument("--styles", default="race_pace,qualifying")
    ap.add_argument("--rate-weight", type=float, default=0.0)
    ap.add_argument("--ds", type=float, default=20.0)
    args = ap.parse_args()
    cap = envelope_from_capability(CAP, top_knot_policy="cap_at_last_valid")
    env = cap.envelope
    ggv_doc = json.loads(CAP.read_text())
    rules = RuleSet.from_yaml(ROOT / "config/rules/2026/fia-section-c-issue-21.yaml")
    rules_hash = (ROOT / "config/world/rules_compiled.sha256").read_text().split()[0]
    car_hash = ggv_doc["manifest"]["config_hashes"]["car"]["hash"]
    out = ROOT / "outputs" / "w5" / "plans"
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name in args.tracks.split(","):
        path = TRACKS[name]
        if not path.exists():
            summary[name] = {"skipped": "pack not on disk"}
            continue
        t = load_world_track_data(path, ds_m=args.ds, curvature_window_m=60.0)
        meta = json.loads(path.read_text())["metadata"]
        compat = WorldCompatibility(
            world_commit=ggv_doc["manifest"]["world_commit"],
            car_config_hash=car_hash,
            rules_config_hash=rules_hash,
            track_config_hash=t.world_track_hash,
            ggv_export_hash=cap.export_hash,
        )
        for style_name in args.styles.split(","):
            style = make_style(style_name)
            row: dict = {"nodes": len(t.corridor.ds_m)}
            try:
                r = solve_free_trajectory_min_time(
                    t.corridor, env, boundary_margin_m=0.10, car_half_width_m=0.95, style=style,
                    curvature_rate_weight=args.rate_weight, max_iterations=3000,
                )
            except RuntimeError as exc:
                row["failed"] = str(exc)[:160]
                summary[f"{name}|{style_name}"] = row
                continue
            line = TrackLine(r.path_segment_length_m, r.path_curvature_inv_m)
            benefit, _, _ = deployment_benefits(line, env, mass_kg=MASS_KG)
            harvest = harvest_from_speed(r.speed_mps, line.ds_m, mass_kg=MASS_KG, rules=rules)
            e = plan_energy(style, speed_mps=r.speed_mps, ds_m=line.ds_m, benefit_s_per_mj=benefit,
                            initial_energy_mj=2.0, harvest_mj=harvest, rules=rules)
            s = np.concatenate([[0.0], np.cumsum(t.corridor.ds_m)[:-1]])
            plan = build_plan(
                style=style, compat=compat, driver_id="SIM_DRIVER_01", s_m=s, offset_left_m=r.lateral_offset_m,
                speed_mps=r.speed_mps, solver_status=r.solver_status, energy_soc_start_mj=float(e.schedule.soc_mj[0]),
                energy_soc_end_mj=float(e.schedule.soc_mj[-1]), deploy_kw=e.schedule.deployed_kw,
            )
            offs, spd = to_ai_grid(plan, plan_length_m=t.corridor.length_m,
                                   track_length_m=float(meta["lengthMeters"]), n_points=int(round(meta["lengthMeters"] / 2.0)))
            (out / f"{name}_{style_name}.json").write_text(json.dumps(plan_to_json(plan, offs, spd)))
            pts = t.centreline_xy + r.lateral_offset_m[:, None] * t.left_normal_xy
            c, _, _ = _resample_closed(pts, np.ones(len(pts)), np.ones(len(pts)), 10.0, 0.0)
            try:
                reeval = round(solve_qss(TrackLine(c.ds_m, c.curvature_inv_m), env).lap_time_s, 3)
            except ValueError:
                reeval = "needs speed below the 15 m/s knot"
            comp = check_compliance(env, curvature_inv_m=r.path_curvature_inv_m, path_ds_m=r.path_segment_length_m,
                                    speed_mps=r.speed_mps, grip_cap=style.grip_cap)
            row.update(
                ocp_lap_s=round(r.lap_time_s, 3), reevaluated_lap_s=reeval, ipopt=r.solver_status,
                compliance_ok=comp.ok, plan_hash=plan.plan_hash, soc_end_mj=round(plan.energy_soc_end_mj, 4),
                label="MODELLED; not driven in the World; rules hash and car hash sources: see docstring",
            )
            summary[f"{name}|{style_name}"] = row
            print(name, style_name, row, flush=True)
    (ROOT / "outputs" / "w5" / "plans_summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
