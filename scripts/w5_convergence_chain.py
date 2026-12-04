"""W5 convergence chain (2026-12-03): K and mesh sweep for one track and one mesh, plus diagnostic single solves.

  .venv/bin/python scripts/w5_convergence_chain.py --track monza --ds 5 --ks 144,176,208,240,256 --tag mon_ds5_chain \
      --warm-line outputs/w5/spline/lines/monza_qualifying_K144_ds10_centre_r4.json
  .venv/bin/python scripts/w5_convergence_chain.py --track monza --ds 10 --ks 144 --cold --tag diag_x --subsample 4

Each K is warm-started from the previous K of the same chain (least-squares control points, interpolated speed). A K that
violates the registered knot-spacing rule (L/K < 3 ds, config/lab/w5_study.json) is recorded as NOT_RUN and never solved.
Every solution is written as a line file and re-evaluated by verify_lap.py (ds 2 m and ds 1 m). Writes
outputs/w5/convergence_2026-12-03/<tag>.json after every solve. An existing <tag>.json is never overwritten.

Pass/fail gates use the tolerances already registered in config/lab/w5_study.json (not edited here), except the
envelope gate, which is the owner rule: the car envelope boundary margin must be >= 0 (the study's -0.01 m is reported,
not used). Path-change tolerance for "converged" is ASSUMED and proposed only. MODELLED; car size and clearance ASSUMED.
Speed: 75 m/s is the top of the validated g-g-v domain (model-domain limit, NOT a top speed).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from parc.lab import verify_lap as V
from parc.lab.energy_plan import deployment_benefits, harvest_from_speed, plan_energy, segment_times
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.qss import TrackLine
from parc.lab.ref_curve import load_reference
from parc.lab.rules import RuleSet, ers_k_cap_kw
from parc.lab.spline_line import basis_matrices, line_file, solve_spline_line_robust
from parc.lab.styles import make_style

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests/world/fixtures/ggv/ggv_capability.json"
RULES = ROOT / "config/rules/2026/fia-section-c-issue-21.yaml"
OUT = ROOT / "outputs/w5/convergence_2026-12-03"
STUDY = json.loads((ROOT / "config/lab/w5_study.json").read_text())
SL = STUDY["spline_line"]
TOL = SL["verification_tolerances"]
KNOT_MIN_INTERVALS = SL["control_point_convergence"]["knot_spacing_min_mesh_intervals"]
LAP_CHANGE_TOL_S = SL["control_point_convergence"]["lap_time_change_between_last_two_K_s_max"]
CHARGE_TOL_MJ = STUDY["energy"]["charge_sustaining_tolerance_mj"]
PATH_CHANGE_TOL_M = 0.10  # ASSUMED, proposed only (not in the study file); raw path changes are always reported
PACKS = {"rise": "rwanda_official_short", "monza": "monza"}
HALF_LENGTH = 2.75
MASS = 804.0  # kg, as the energy script
E0 = 2.0  # MJ, ASSUMED start energy
LABEL = (
    "MODELLED; car half-width 0.95 + clearance 0.10 + half-length 2.75 ASSUMED; top speed 75 m/s is the validated "
    "g-g-v domain limit (model-domain-limited), NOT a top speed"
)


def resample_cp(cp_old: np.ndarray, length: float, k_new: int) -> np.ndarray:
    """Least-squares control points of K_new reproducing the offset curve of cp_old (warm start only)."""
    s = np.arange(0.0, length, 2.0)
    old, _, _ = basis_matrices(s, length, len(cp_old))
    new, _, _ = basis_matrices(s, length, int(k_new))
    return np.linalg.lstsq(new, old @ np.asarray(cp_old, dtype=float), rcond=None)[0]


def smoothing_penalty(cp: np.ndarray, weight: float, width_scale: float) -> float:
    """Value of the control-point regulariser at the solution, as spline_line.py defines it (for the record)."""
    dd = np.roll(cp, -2) - 2.0 * np.roll(cp, -1) + cp
    return float(weight * np.sum(dd**2) / (len(cp) * width_scale**2))


def energy_check(r, env, rules, style) -> dict:
    seg = TrackLine(r.path_segment_length_m, r.path_curvature_inv_m)
    try:
        benefit, _, _ = deployment_benefits(seg, env, mass_kg=MASS)
        harvest = harvest_from_speed(r.speed_mps, seg.ds_m, mass_kg=MASS, rules=rules)
        e = plan_energy(style, speed_mps=r.speed_mps, ds_m=seg.ds_m, benefit_s_per_mj=benefit, initial_energy_mj=E0,
                        harvest_mj=harvest, rules=rules)
    except Exception as exc:  # noqa: BLE001 - recorded as infeasible
        return {"feasible": False, "error": str(exc)[:200]}
    soc, dep = np.asarray(e.schedule.soc_mj), np.asarray(e.schedule.deployed_kw)
    dt = segment_times(r.speed_mps, seg.ds_m)
    balance = soc[1:] - (soc[:-1] + harvest - dep * dt / 1000.0)
    cap = np.array([ers_k_cap_kw(float(0.5 * (v + w) * 3.6), overtake=False, restricted_race_sector=False, rules=rules)
                    for v, w in zip(r.speed_mps, np.roll(r.speed_mps, -1))])
    window = float(rules.energy.usable_window_mj)
    store_ok = bool(soc.min() >= -CHARGE_TOL_MJ and soc.max() <= window + CHARGE_TOL_MJ)
    balance_ok = bool(np.max(np.abs(balance)) <= CHARGE_TOL_MJ)
    deploy_ok = bool(np.all(dep <= cap + 1e-3))  # 1e-3 kW interior-point bound tolerance, ASSUMED numerical
    harvest_ok = bool(harvest.sum() <= rules.energy.recharge_per_lap_mj + 1e-9)
    if style.energy_end == "free_floor":
        d44_ok = bool(soc[-1] >= -CHARGE_TOL_MJ)
    elif style.energy_end == "charge_sustaining":
        d44_ok = bool(soc[-1] >= soc[0] - CHARGE_TOL_MJ)
    else:
        d44_ok = bool(soc[-1] >= min(soc[0] + style.energy_margin_mj, window) - CHARGE_TOL_MJ)
    return {
        "feasible": store_ok and balance_ok and deploy_ok and harvest_ok and d44_ok, "store_in_window": store_ok,
        "balance_ok": balance_ok, "balance_residual_max_mj": float(np.max(np.abs(balance))), "deploy_within_cap": deploy_ok,
        "harvest_within_recharge_limit": harvest_ok, "harvest_total_mj": float(harvest.sum()), "d44_end_rule_ok": d44_ok,
        "soc_start_mj": float(soc[0]), "soc_end_mj": float(soc[-1]), "soc_min_mj": float(soc.min()),
        "soc_max_mj": float(soc.max()), "usable_window_mj": window, "style": style.name,
    }


def station_margins(line: dict, path: dict) -> np.ndarray:
    """Per-station margin (m) of the full car rectangle to the RAW road edges (same rule as verify_lap.boundary_margins,
    kept per station so violating stations can be located). Positive = inside."""
    car = line["car"]
    hw, hl, clr = float(car["half_width_m"]), float(car["half_length_m"]), float(car["clearance_m"])
    raw = np.asarray(line["reference"]["raw_xy"], dtype=float)
    lw = np.asarray(line["reference"]["raw_left_w_m"], dtype=float)
    rw = np.asarray(line["reference"]["raw_right_w_m"], dtype=float)
    nraw = len(raw)
    seg_vec = np.roll(raw, -1, axis=0) - raw
    seg_len2 = np.sum(seg_vec**2, axis=1)
    xy, hd = path["xy"], path["heading"]
    n = len(xy)
    fwd = np.column_stack([np.cos(hd), np.sin(hd)])
    left = np.column_stack([-fwd[:, 1], fwd[:, 0]])
    out = np.full(n, np.inf)
    guess = (np.arange(n) / n * nraw).astype(int)
    win = 80
    for fs, ls in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        pts = xy + fs * hl * fwd + ls * hw * left
        for i in range(n):
            idx = (guess[i] + np.arange(-win, win + 1)) % nraw
            rel = pts[i] - raw[idx]
            tpar = np.clip(np.sum(rel * seg_vec[idx], axis=1) / seg_len2[idx], 0.0, 1.0)
            foot = raw[idx] + tpar[:, None] * seg_vec[idx]
            dist2 = np.sum((pts[i] - foot) ** 2, axis=1)
            kk = int(np.argmin(dist2))
            j = idx[kk]
            cross = seg_vec[j, 0] * (pts[i, 1] - foot[kk, 1]) - seg_vec[j, 1] * (pts[i, 0] - foot[kk, 0])
            side = float(np.sqrt(dist2[kk])) * (1.0 if cross >= 0 else -1.0)
            w_l = lw[j] * (1 - tpar[kk]) + lw[(j + 1) % nraw] * tpar[kk]
            w_r = rw[j] * (1 - tpar[kk]) + rw[(j + 1) % nraw] * tpar[kk]
            out[i] = min(out[i], w_l - clr - side, w_r - clr + side)
    return out


def station_check(line: dict, policy: str) -> dict:
    """Per-station envelope and grip check of the OCP speed on the verifier's 2 m path (grip cap 1, qualifying).
    Returns the violating stations in OCP arc coordinates for adaptive constraint insertion."""
    geo = V.rebuild_path(line, 2.0)
    kap, seg, s_ref = geo["kappa"], geo["seg_m"], geo["s_ref_m"]
    ocp = line["ocp"]
    period = float(line["path"]["period_m"])
    l_ref = float(geo["ref_length_m"])
    s_nodes = np.asarray(ocp["node_s_m"], dtype=float)
    w_nodes = np.asarray(ocp["speed_mps"], dtype=float) ** 2
    s_q = s_ref * (period / l_ref)
    w_q = np.interp(s_q, np.append(s_nodes, period), np.append(w_nodes, w_nodes[0]))
    v = np.sqrt(w_q)
    cap = V.CapabilityArrays(CAP, policy)
    util = np.abs(kap) * w_q / cap.ay_max(v)
    accel = (np.roll(w_q, -1) - w_q) / (2.0 * seg)
    dr = 0.5 * (cap.drive_limit(v, kap) + np.roll(cap.drive_limit(v, kap), -1))
    br = 0.5 * (cap.brake_limit(v, kap) + np.roll(cap.brake_limit(v, kap), -1))
    excess = np.maximum(np.maximum(accel - dr, 0.0), np.maximum(-accel - br, 0.0))
    margin = station_margins(line, geo)
    bad_m = margin < 0.0
    bad_u = util > 1.0 + 1e-6
    bad_l = excess > TOL["fine_path_longitudinal_excess_mps2_max"]
    bad = bad_m | bad_u | bad_l
    return {
        "margin_min": float(np.min(margin)), "util_max": float(np.max(util)), "long_max": float(np.max(excess)),
        "n_bad_margin": int(bad_m.sum()), "n_bad_util": int(bad_u.sum()), "n_bad_long": int(bad_l.sum()),
        "bad_s_ocp": np.round(s_q[bad], 3),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", required=True, choices=sorted(PACKS))
    ap.add_argument("--ds", type=float, required=True, help="mesh spacing, m (the requested mesh)")
    ap.add_argument("--ks", required=True, help="comma list of control-point counts, solved in this order")
    ap.add_argument("--tag", required=True, help="output name; must be new")
    ap.add_argument("--warm-line", default="", help="line file whose control points warm-start the first K")
    ap.add_argument("--cold", action="store_true", help="no warm start at all (qss centreline start)")
    ap.add_argument("--sigma", type=float, default=8.0, help="reference smoothing, m (ASSUMED 8)")
    ap.add_argument("--extra-margin", type=float, default=0.03, help="extra boundary margin in the OCP, m (ASSUMED)")
    ap.add_argument("--corridor-ds", type=float, default=2.0, help="OCP corridor check spacing, m")
    ap.add_argument("--subsample", type=int, default=None, help="sub-points per mesh interval (default: auto = ds/2 m stations)")
    ap.add_argument("--grip-backoff", type=float, default=1.0, help="ASSUMED OCP grip back-off factor (1.0 = none)")
    ap.add_argument("--grip-model", default="legacy", choices=["verifier", "legacy"], help="OCP grip model (default legacy until the verifier model passes)")
    ap.add_argument("--smooth", type=float, default=1e-5, help="control-point regulariser weight (solver default 1e-5)")
    ap.add_argument("--policy", default="cap_at_last_valid")
    ap.add_argument("--style", default="qualifying")
    ap.add_argument("--out-dir", default="", help="relative to the repo root; default outputs/w5/convergence_2026-12-03")
    ap.add_argument("--speed-scale", type=float, default=0.995, help="cold start speed factor (second start: 0.9)")
    ap.add_argument("--adaptive", type=int, default=0, help="re-solve up to N times with constraints added at violating stations")
    a = ap.parse_args()

    global OUT
    if a.out_dir:
        OUT = ROOT / a.out_dir
    path = OUT / f"{a.tag}.json"
    if path.exists():
        raise SystemExit(f"refusing to overwrite {path}")
    (OUT / "lines").mkdir(parents=True, exist_ok=True)
    env = envelope_from_capability(CAP, top_knot_policy=a.policy).envelope
    rules = RuleSet.from_yaml(RULES)
    ref = load_reference(str(ROOT / "world/public/tracks" / PACKS[a.track] / "track_data.json"), kind="world_track_data",
                         sigma_m=a.sigma)
    style = make_style(a.style)
    length = float(ref.length_m)
    width_scale = float(max(np.max(ref.left_avail_m), np.max(ref.right_avail_m), 1.0))
    warm = None
    if a.warm_line and not a.cold:
        wl = json.loads(Path(a.warm_line).read_text())
        warm = (np.asarray(wl["path"]["control_points_m"], dtype=float), np.asarray(wl["ocp"]["node_s_m"], dtype=float),
                np.asarray(wl["ocp"]["speed_mps"], dtype=float), Path(a.warm_line).name)

    doc = {
        "label": LABEL, "study": SL.get("status"), "study_id": STUDY.get("study_id"), "track": a.track, "tag": a.tag,
        "reference": {"sigma_m": a.sigma, "length_m": length, "kappa_max_1_m": float(ref.max_abs_curvature)},
        "settings": {"mesh_ds_requested_m": a.ds, "extra_margin_m": a.extra_margin, "corridor_check_ds_m": a.corridor_ds,
                     "subsample": a.subsample, "control_smoothing_weight": a.smooth, "top_knot_policy": a.policy,
                     "style": a.style, "car_half_length_m": HALF_LENGTH, "car_half_width_m": 0.95, "clearance_m": 0.10,
                     "path_change_tol_m_ASSUMED": PATH_CHANGE_TOL_M, "lap_change_tol_s": LAP_CHANGE_TOL_S,
                     "tolerances_from": "config/lab/w5_study.json spline_line (not edited)"},
        "runs": [],
    }

    def flush() -> None:
        path.write_text(json.dumps(doc, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))

    prev = None
    for k in [int(x) for x in a.ks.split(",")]:
        rec = {"K": k, "ds_requested_m": a.ds}
        if k < 6 or length / k < KNOT_MIN_INTERVALS * a.ds - 1e-9:
            rec.update(status="NOT_RUN", reason=(f"violates the registered knot-spacing rule: L/K = {length / k:.2f} m < "
                                                  f"{KNOT_MIN_INTERVALS} x ds = {KNOT_MIN_INTERVALS * a.ds:.1f} m"))
            doc["runs"].append(rec)
            flush()
            print(k, rec["reason"], flush=True)
            continue
        n_nodes = int(round(length / a.ds))
        ds = length / n_nodes
        c0 = v0 = None
        start = "cold"
        src = None
        if prev is not None:
            src, start = (prev["cp"], prev["s"], prev["v"]), "continuation_from_K%d" % prev["K"]
        elif warm is not None:
            src, start = warm[:3], "warm_from_" + warm[3]
        if src is not None and not a.cold:
            cp_old, s_old, v_old = src
            c0 = resample_cp(cp_old, length, k)
            v0 = np.interp(np.arange(n_nodes) * ds, np.append(s_old, length), np.append(v_old, v_old[0]))
        rec.update(start=start, n_nodes=n_nodes, mesh_ds_m=ds, knot_spacing_m=length / k)
        t0 = time.time()
        rounds: list = []
        extra = np.zeros(0)
        cur_c0, cur_v0 = c0, v0
        failed = None
        r = None
        for rd in range(a.adaptive + 1):
            try:
                r = solve_spline_line_robust(ref, env, n_control_points=k, ds_m=a.ds, car_half_length_m=HALF_LENGTH, style=style,
                                             initial_control_points_m=cur_c0, initial_speed_mps=cur_v0,
                                             initial_speed_scale=a.speed_scale, subsample=a.subsample, grip_model=a.grip_model, grip_backoff=a.grip_backoff,
                                             extra_margin_m=a.extra_margin, corridor_check_ds_m=a.corridor_ds,
                                             control_smoothing_weight=a.smooth,
                                             extra_s_m=(extra.tolist() if len(extra) else None))
            except Exception as exc:  # noqa: BLE001 - recorded as the result
                failed = str(exc)[:300]
                break
            chk = station_check(line_file(ref, r, car_half_length_m=HALF_LENGTH), a.policy)
            rounds.append({"round": rd, "extra_points": int(len(extra)), "ocp_lap_s": round(float(r.lap_time_s), 4),
                           "ipopt": r.solver_status, "margin_min_m": round(chk["margin_min"], 5),
                           "lat_util_max": round(chk["util_max"], 6), "long_excess_max": round(chk["long_max"], 4),
                           "n_bad_margin": chk["n_bad_margin"], "n_bad_util": chk["n_bad_util"], "n_bad_long": chk["n_bad_long"]})
            print(k, "round", rd, rounds[-1], flush=True)
            doc["in_progress"] = {"K": k, "tag": a.tag, "adaptive_rounds": rounds}
            flush()
            if chk["bad_s_ocp"].size == 0 or rd == a.adaptive:
                break
            extra = np.unique(np.round(np.concatenate([extra, chk["bad_s_ocp"]]), 3))
            cur_c0, cur_v0 = r.control_points_m, r.speed_mps
        if failed is not None or r is None:
            rec.update(status="FAILED", reason=failed or "no solution", secs=round(time.time() - t0, 1), adaptive_rounds=rounds)
            doc["runs"].append(rec)
            flush()
            print(k, "FAILED", rec["reason"], flush=True)
            prev = None
            continue
        rec["adaptive_rounds"] = rounds
        line = line_file(ref, r, car_half_length_m=HALF_LENGTH)
        tag_k = f"{a.tag}_K{k}_ds{a.ds:g}"
        (OUT / "lines" / f"{tag_k}.json").write_text(json.dumps(line))
        v2 = V.verify_line(line, CAP, top_knot_policy=a.policy, ds_m=2.0)
        v1 = V.verify_line(line, CAP, top_knot_policy=a.policy, ds_m=1.0, check_boundary=False)
        geo = V.rebuild_path(line, 2.0)
        kap, seg = geo["kappa"], geo["seg_m"]
        capa = V.CapabilityArrays(CAP, a.policy)
        prof = V.speed_profile(capa, kap, seg, 1.0)
        v_ver = prof["speed_mps"]
        alat = v_ver**2 * np.abs(kap)
        jerk = (np.roll(kap, -1) - kap) / (0.5 * (seg + np.roll(seg, -1)))
        fine = v2["ocp_profile_on_fine_path"]
        long_fine = max(fine["drive_excess_max_mps2"], fine["brake_excess_max_mps2"])
        bm = float(v2["boundary_full_car"]["margin_min_m"])
        en = energy_check(r, env, rules, style)
        gates = {
            "envelope_boundary_margin_ge_0_owner_rule": bm >= 0.0,
            "fine_path_lateral_utilisation_le_1": fine["lateral_utilisation_max"] <= 1.0 + 1e-6,
            "fine_path_longitudinal_excess_le_study_tol": long_fine <= TOL["fine_path_longitudinal_excess_mps2_max"],
            "no_speed_below_lowest_knot": fine["below_lowest_knot_nodes"] == 0 and v2["needs_speed_below_lowest_knot_nodes"] == 0,
            "reevaluation_gap_abs_le_study_tol": abs(v2["reevaluation_gap_fraction"]) <= TOL["reevaluation_gap_fraction_max"],
            "verifier_ds_change_le_study_tol": abs(v2["verifier_lap_time_s"] - v1["verifier_lap_time_s"]) <= TOL["verifier_ds_change_s_max"],
            "ipopt_solve_succeeded": r.solver_status == "Solve_Succeeded",
            "energy_feasible_qualifying": en["feasible"],
        }
        feasible = all(gates.values())
        rec.update(
            status="SOLVED", secs=round(time.time() - t0, 1), ipopt=r.solver_status, iterations=r.iterations,
            solver_attempts=list(r.solver_attempts), ocp_lap_s=r.lap_time_s, verifier_lap_ds2_s=v2["verifier_lap_time_s"],
            verifier_lap_ds1_s=v1["verifier_lap_time_s"], verifier_ds_change_s=v2["verifier_lap_time_s"] - v1["verifier_lap_time_s"],
            reevaluation_gap_fraction=v2["reevaluation_gap_fraction"],
            boundary_full_car_margin_min_m=bm, boundary_width_only_margin_min_m=float(v2["boundary_width_only"]["margin_min_m"]),
            boundary_full_car_margin_ds1_m=float(V.boundary_margins(line, V.rebuild_path(line, 1.0))["margin_min_m"]),
            path_curvature_abs_max_1_m=float(np.max(np.abs(kap))), path_curvature_rms_1_m=float(np.sqrt(np.mean(kap**2))),
            path_curvature_jerk_max_1_m2=float(np.max(np.abs(jerk))), path_length_m=float(np.sum(seg)),
            lateral_accel_max_mps2_verifier=float(np.max(alat)), lateral_utilisation_fine_ocp_profile=fine["lateral_utilisation_max"],
            lateral_utilisation_fine_verifier_profile=v2["verifier_profile_check"]["lateral_utilisation_max"],
            longitudinal_excess_fine_mps2=long_fine, speed_max_mps=float(np.max(r.speed_mps)), speed_min_mps=float(np.min(r.speed_mps)),
            regulariser_penalty_at_solution=smoothing_penalty(r.control_points_m, a.smooth, width_scale),
            control_points_abs_max_m=float(np.max(np.abs(r.control_points_m))), max_abs_offset_m=float(np.max(np.abs(r.offset_m))),
            energy=en, gates=gates, feasible=feasible,
        )
        if prev is not None:
            s_grid = np.arange(0.0, length, 1.0)
            dn = V.offset_at(s_grid, r.control_points_m, length) - V.offset_at(s_grid, prev["cp"], length)
            dlap = v2["verifier_lap_time_s"] - prev["verifier_lap"]
            path_max, path_rms = float(np.max(np.abs(dn))), float(np.sqrt(np.mean(dn**2)))
            rec.update(
                vs_prev_K=prev["K"], verifier_lap_change_s=float(dlap), ocp_lap_change_s=float(r.lap_time_s - prev["ocp_lap"]),
                path_change_max_m=path_max, path_change_rms_m=path_rms,
                lap_change_ok=bool(abs(dlap) < LAP_CHANGE_TOL_S), path_change_ok_ASSUMED=bool(path_max <= PATH_CHANGE_TOL_M),
            )
            rec["converged_vs_prev_K"] = bool(rec["lap_change_ok"] and rec["path_change_ok_ASSUMED"] and feasible)
        doc["runs"].append(rec)
        flush()
        prev = {"K": k, "cp": r.control_points_m, "s": r.node_s_m, "v": r.speed_mps, "verifier_lap": v2["verifier_lap_time_s"],
                "ocp_lap": r.lap_time_s}
        print(k, {x: rec[x] for x in ("ocp_lap_s", "verifier_lap_ds2_s", "boundary_full_car_margin_min_m", "feasible", "secs")},
              flush=True)
    doc["done"] = True
    flush()
    print("done", path, flush=True)


if __name__ == "__main__":
    main()
