"""Run the registered W5 study (config/lab/w5_study.json) and write outputs/w5/*.json.

Every lap time is MODELLED (Lab reduced model on the World g-g-v export, soft compound, flat pad, friction ellipse
ASSUMED). Nothing here is an accepted ideal-driver lap: tolerances are not frozen and the World has not driven any plan.
Usage: .venv/bin/python scripts/w5_run_study.py [--tracks rise,monza,silverstone]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np

from parc.lab.compliance import check_compliance
from parc.lab.energy_plan import deployment_benefits, harvest_from_speed, plan_energy
from parc.lab.free_trajectory import solve_free_trajectory_min_time
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.ideal_driver import solve_fixed_line_min_time_ocp
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.rules import RuleSet
from parc.lab.styles import LateralBand, make_style
from parc.lab.track_io import load_tumftm_csv, load_world_track_data

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "w5"
STUDY = ROOT / "config" / "lab" / "w5_study.json"
CAPABILITY = ROOT / "tests" / "world" / "fixtures" / "ggv" / "ggv_capability.json"
TUM = ROOT / "data" / "sources" / "tumftm" / "e59595d1f357" / "tracks"
RISE = ROOT / "world" / "public" / "tracks" / "rwanda_official_short" / "track_data.json"
MASS_KG = 804.0  # MODELLED (g-g-v context vehicle_mass_kg)


def sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def load(track: str, ds: float):
    if track == "rise":
        return load_world_track_data(RISE, ds_m=ds, curvature_window_m=60.0)
    name = {"monza": "Monza", "silverstone": "Silverstone"}[track]
    return load_tumftm_csv(TUM / f"{name}.csv", ds_m=ds, curvature_window_m=60.0)


def free(track, env, **kw):
    t0 = time.time()
    try:
        r = solve_free_trajectory_min_time(
            track.corridor, env, boundary_margin_m=0.10, car_half_width_m=0.95, **kw
        )
    except RuntimeError:  # one retry with a larger iteration budget, recorded in the row
        kw = {**kw, "max_iterations": 4000}
        r = solve_free_trajectory_min_time(
            track.corridor, env, boundary_margin_m=0.10, car_half_width_m=0.95, **kw
        )
    grip = kw["style"].grip_cap if "style" in kw else 1.0
    comp = check_compliance(
        env, curvature_inv_m=r.path_curvature_inv_m, path_ds_m=r.path_segment_length_m,
        speed_mps=r.speed_mps, grip_cap=grip,
    )
    return r, {
        "lap_time_s": round(r.lap_time_s, 4),
        "label": "MODELLED",
        "nodes": len(r.speed_mps),
        "ipopt_status": r.solver_status,
        "ipopt_iterations": r.iterations,
        "wall_s": round(time.time() - t0, 1),
        "max_lateral_utilisation": round(r.max_lateral_utilisation, 6),
        "compliance_ok": comp.ok,
        "min_speed_mps": round(float(r.speed_mps.min()), 2),
        "max_speed_mps": round(float(r.speed_mps.max()), 2),
        "max_abs_offset_m": round(float(np.max(np.abs(r.lateral_offset_m))), 3),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks", default="rise,monza")
    args = ap.parse_args()
    study = json.loads(STUDY.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {
        "_meta": {
            "status": "EXPLORATORY: tolerances not frozen (study REGISTERED_NOT_FROZEN); nothing here is an accepted ideal lap",
            "study_sha256": sha(STUDY),
            "study_status": study["status"],
            "ggv_export": str(CAPABILITY.relative_to(ROOT)),
            "ggv_export_hash": sha(CAPABILITY),
            "caveat": "MODELLED: Lab reduced model on the World g-g-v export (soft, 35 kg fuel, flat pad, 105 C tyres written as a test initial condition); friction ellipse exponent 2 ASSUMED; elevation, banking, wind and kerbs ignored; the World has not driven any of these lines",
            "car": study["car"],
        },
        "tracks": {},
    }
    for policy in ("cap_at_last_valid", "hold_last_clip_drive"):
        cap = envelope_from_capability(CAPABILITY, top_knot_policy=policy)
        env = cap.envelope
        for track in args.tracks.split(","):
            key = f"{track}|{policy}"
            entry: dict = {"policy": policy, "top_speed_mps": env.max_speed_mps, "fixed_line": {}, "free_line": {}}
            for ds in study["mesh_convergence"]["fixed_line_ds_m"]:
                t = load(track, float(ds))
                line = t.corridor.centreline()
                row = {"nodes": len(line.ds_m)}
                for integ in ("implicit_trapezoid", "explicit_heun"):
                    q = solve_qss(line, env, integrator=integ)
                    row[f"qss_{integ}_lap_s"] = round(q.lap_time_s, 4)
                    row[f"qss_{integ}_converged"] = q.converged
                if ds >= 10:
                    t0 = time.time()
                    try:
                        o = solve_fixed_line_min_time_ocp(line, env)
                        row.update(ocp_lap_s=round(o.lap_time_s, 4), ocp_status=o.solver_status, ocp_iterations=o.iterations, ocp_wall_s=round(time.time() - t0, 1))
                    except RuntimeError as exc:
                        row.update(ocp_failed=str(exc)[:160])
                entry["fixed_line"][str(ds)] = row
            for ds in study["mesh_convergence"]["free_line_ds_m"]:
                try:
                    _, row = free(load(track, float(ds)), env)
                except RuntimeError as exc:
                    row = {"failed": str(exc)[:200]}
                entry["free_line"][str(ds)] = row
            laps = [entry["free_line"][str(d)].get("lap_time_s") for d in study["mesh_convergence"]["free_line_ds_m"]]
            if all(x is not None for x in laps):
                entry["free_line_change_last_two_meshes_s"] = round(abs(laps[-1] - laps[-2]), 4)
            result["tracks"][key] = entry
            print(key, laps, flush=True)

    # initialisation spread, styles and energy on the first track, 20 m mesh, cap policy
    cap = envelope_from_capability(CAPABILITY, top_knot_policy="cap_at_last_valid")
    env = cap.envelope
    rules = RuleSet.from_yaml(ROOT / "config" / "rules" / "2026" / "fia-section-c-issue-21.yaml")
    track_name = "monza" if "monza" in args.tracks.split(",") else args.tracks.split(",")[0]
    t = load(track_name, 20.0)
    n = len(t.corridor.ds_m)
    avail = np.minimum(t.corridor.left_width_m, t.corridor.right_width_m) - 0.10 - 0.95
    rng = np.random.default_rng(20260603)
    starts = {
        "qss_centreline": None,
        "linear_ramp_offsets_half_corridor": np.linspace(-0.5, 0.5, n) * avail,
        "random_offsets_seed_20260603_amplitude_0.3_corridor": rng.uniform(-0.3, 0.3, n) * avail,
        "constant_offset_0.8_corridor": np.full(n, 0.8 * avail.min()),
    }
    spread: dict = {"track": track_name, "ds_m": 20.0, "runs": {}}
    for name, off in starts.items():
        try:
            _, row = free(t, env, initial_offsets_m=off)
        except RuntimeError as exc:
            row = {"failed": str(exc)[:200]}
        spread["runs"][name] = row
    ok = [r["lap_time_s"] for r in spread["runs"].values() if "lap_time_s" in r]
    spread["lap_time_spread_s"] = round(max(ok) - min(ok), 4) if ok else None
    spread["n_converged"] = len(ok)
    result["initialisation_spread"] = spread

    styles: dict = {}
    lines = {}
    for name in ("qualifying", "race_pace", "tyre_saving"):
        try:
            r, row = free(t, env, style=make_style(name))
            lines[name] = r
        except RuntimeError as exc:
            row = {"failed": str(exc)[:200]}
        styles[name] = row
    kappa = t.corridor.curvature_inv_m
    s = np.concatenate([[0.0], np.cumsum(t.corridor.ds_m)[:-1]])
    i_corner = int(np.argmax(np.abs(kappa)))
    inside_left = kappa[i_corner] > 0
    lo_edge = float(avail[i_corner]) * 0.5
    band = (
        LateralBand(float(s[i_corner]) - 150.0, float(s[i_corner]), lo_edge, float(avail[i_corner]))
        if inside_left
        else LateralBand(float(s[i_corner]) - 150.0, float(s[i_corner]), -float(avail[i_corner]), -lo_edge)
    )
    try:
        r, row = free(t, env, style=make_style("defend", lateral_bands=(band,)))
        lines["defend"] = r
    except RuntimeError as exc:
        row = {"failed": str(exc)[:200]}
    row["band"] = {"s_start_m": round(band.s_start_m, 1), "s_end_m": round(band.s_end_m, 1), "min_offset_m": round(band.min_offset_m, 2), "max_offset_m": round(band.max_offset_m, 2)}
    styles["defend"] = row
    # attack and energy_saving share the race-pace line; they differ in the energy stage
    styles["attack"] = {"line": "same as race_pace; differs in the energy stage (Overtake curve in zones)", "label": "MODELLED"}
    styles["energy_saving"] = {"line": "same as race_pace; ends the lap 0.3 MJ above its start (ASSUMED margin)", "label": "MODELLED"}
    result["styles"] = {"track": track_name, "ds_m": 20.0, "laps": styles,
                        "order_check": (
                            {"race_pace_minus_qualifying_s": round(styles["race_pace"]["lap_time_s"] - styles["qualifying"]["lap_time_s"], 4),
                             "tyre_saving_minus_race_pace_s": round(styles["tyre_saving"]["lap_time_s"] - styles["race_pace"]["lap_time_s"], 4)}
                            if all("lap_time_s" in styles[k] for k in ("qualifying", "race_pace", "tyre_saving")) else "incomplete: a style failed")}

    # energy stage on the race-pace line
    rp = lines["race_pace"]  # a failed race_pace stops the energy stage (KeyError), on purpose
    line = TrackLine(rp.path_segment_length_m, rp.path_curvature_inv_m, name="race-pace free line")
    benefit, zones, base = deployment_benefits(line, env, mass_kg=MASS_KG)
    harvest = harvest_from_speed(rp.speed_mps, line.ds_m, mass_kg=MASS_KG, rules=rules)
    s_line = np.concatenate([[0.0], np.cumsum(line.ds_m)[:-1]])
    zone_s = (float(s_line[zones[0][0]]), float(s_line[zones[0][-1]])) if zones else (0.0, 0.0)
    energy: dict = {"acceleration_zones": len(zones), "harvest_mj_total": round(float(harvest.sum()), 3),
                    "recharge_cap_mj": rules.energy.recharge_per_lap_mj, "labels": "ASSUMED benefit surrogate; MODELLED schedule", "styles": {}}
    for name, kw in {"qualifying": {}, "race_pace": {}, "energy_saving": {}, "attack": {"overtake_zones_s_m": (zone_s,)}, "defend": {}, "tyre_saving": {}}.items():
        p = plan_energy(make_style(name, **kw), speed_mps=rp.speed_mps, ds_m=line.ds_m, benefit_s_per_mj=benefit, initial_energy_mj=2.0, harvest_mj=harvest, rules=rules)
        energy["styles"][name] = {"soc_start_mj": round(float(p.schedule.soc_mj[0]), 4), "soc_end_mj": round(float(p.schedule.soc_mj[-1]), 4),
                                  "predicted_time_gain_s": round(p.schedule.predicted_time_gain_s, 4), "ipopt_status": p.schedule.solver_status}
    result["energy"] = energy
    (OUT / "study_results.json").write_text(json.dumps(result, indent=2))
    print("written", OUT / "study_results.json")


if __name__ == "__main__":
    main()
