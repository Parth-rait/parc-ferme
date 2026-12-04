"""W5 item 6: energy consistency over the whole lap for each of the six styles (sequential energy stage).

  .venv/bin/python scripts/w5_energy_styles.py --track monza [--K 48] [--ds 20]

Per style: solve the spline line with the style's constraints, verify it independently, run plan_energy, then re-check from the
raw schedule (not from the optimiser's own bookkeeping): the store never leaves [0, usable window], the energy balance
e_(i+1) = e_i + harvest_i - deploy_i dt_i / 1000 holds at every segment, deployment never exceeds the rule cap, the lap
harvest is within the recharge limit, and the D44 end-of-lap rule holds (only qualifying may end below its start; race pace,
tyre saving, attack and defend end at least where they began; energy saving ends at least the margin above).
Writes outputs/w5/spline/energy_styles_<track>.json. MODELLED; start energy 2.0 MJ and the benefit surrogate are ASSUMED.
Limitation for W6: ICE/ERS are not coupled (the exported drive authority already includes ERS in RAC mode), so these are
schedules on a fixed speed profile, not an energy-aware lap time.
"""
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
from parc.lab.rules import ers_k_cap_kw, RuleSet
from parc.lab.spline_line import line_file, solve_spline_line_robust
from parc.lab.styles import STYLE_NAMES, make_style

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests/world/fixtures/ggv/ggv_capability.json"
PACKS = {"rise": "rwanda_official_short", "monza": "monza"}
E0 = 2.0  # MJ, ASSUMED start energy


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", required=True)
    ap.add_argument("--K", type=int, default=48)
    ap.add_argument("--ds", type=float, default=20.0)
    ap.add_argument("--styles", default=",".join(STYLE_NAMES))
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    env = envelope_from_capability(CAP, top_knot_policy="cap_at_last_valid").envelope
    rules = RuleSet.from_yaml(ROOT / "config/rules/2026/fia-section-c-issue-21.yaml")
    ref = load_reference(str(ROOT / "world/public/tracks" / PACKS[a.track] / "track_data.json"), kind="world_track_data", sigma_m=8.0)
    window = rules.energy.usable_window_mj
    out = {"label": "MODELLED; start energy ASSUMED 2.0 MJ", "track": a.track, "usable_window_mj": window, "styles": {}}
    for name in a.styles.split(","):
        style = make_style(name)
        t = time.time()
        r = solve_spline_line_robust(ref, env, n_control_points=a.K, ds_m=a.ds, car_half_length_m=2.75, style=style)
        ver = V.verify_line(line_file(ref, r, car_half_length_m=2.75), CAP, ds_m=2.0)
        seg = TrackLine(r.path_segment_length_m, r.path_curvature_inv_m)
        benefit, _, _ = deployment_benefits(seg, env, mass_kg=804.0)
        harvest = harvest_from_speed(r.speed_mps, seg.ds_m, mass_kg=804.0, rules=rules)
        e = plan_energy(style, speed_mps=r.speed_mps, ds_m=seg.ds_m, benefit_s_per_mj=benefit, initial_energy_mj=E0, harvest_mj=harvest, rules=rules)
        soc, dep = np.asarray(e.schedule.soc_mj), np.asarray(e.schedule.deployed_kw)
        dt = segment_times(r.speed_mps, seg.ds_m)
        balance = soc[1:] - (soc[:-1] + harvest - dep * dt / 1000.0)
        cap = np.array([ers_k_cap_kw(float(0.5 * (v + w) * 3.6), overtake=False, restricted_race_sector=False, rules=rules)
                        for v, w in zip(r.speed_mps, np.roll(r.speed_mps, -1))])
        tol = 1e-6
        if style.energy_end == "free_floor":
            rule_ok = soc[-1] >= -tol
        elif style.energy_end == "charge_sustaining":
            rule_ok = soc[-1] >= soc[0] - tol
        else:
            rule_ok = soc[-1] >= min(soc[0] + style.energy_margin_mj, window) - tol
        out["styles"][name] = {
            "ocp_lap_s": round(r.lap_time_s, 3), "verifier_lap_s": round(ver["verifier_lap_time_s"], 3), "ipopt": r.solver_status,
            "reevaluation_gap_fraction": round(ver["reevaluation_gap_fraction"], 5), "grip_cap": style.grip_cap, "tyre_weight": style.tyre_weight,
            "soc_start_mj": round(float(soc[0]), 6), "soc_end_mj": round(float(soc[-1]), 6), "soc_min_mj": round(float(soc.min()), 6),
            "soc_max_mj": round(float(soc.max()), 6), "store_in_window": bool(soc.min() >= -tol and soc.max() <= window + tol),
            "balance_residual_max_mj": float(np.max(np.abs(balance))), "deploy_cap_excess_max_kw": float(np.max(dep - cap)), "deploy_within_cap": bool(np.all(dep <= cap + 1e-3)),  # 1e-3 kW: the interior-point bound tolerance, ASSUMED numerical
            
            "harvest_total_mj": round(float(harvest.sum()), 4), "harvest_within_recharge_limit": bool(harvest.sum() <= rules.energy.recharge_per_lap_mj + 1e-9),
            "deployed_total_mj": round(float(np.sum(dep * dt / 1000.0)), 4), "d44_end_rule": style.energy_end, "d44_rule_ok": bool(rule_ok),
            "predicted_deploy_gain_s_surrogate": round(float(e.schedule.predicted_time_gain_s), 3), "secs": round(time.time() - t, 1),
        }
        print(name, out["styles"][name], flush=True)
        (ROOT / f"outputs/w5/spline/energy_styles_{a.track}{a.tag}.json").write_text(json.dumps(out, indent=1))
    # style ordering (nested constraints): tyre_saving >= race_pace (grip cap), qualifying fastest
    t = {k: v["ocp_lap_s"] for k, v in out["styles"].items()}
    if not {"tyre_saving", "race_pace", "qualifying"} <= set(t):
        return
    out["style_order_check"] = {"tyre_saving_ge_race_pace": t["tyre_saving"] >= t["race_pace"] - 0.05, "race_pace_ge_qualifying": t["race_pace"] >= t["qualifying"] - 0.05,
                                "lap_times_s": t, "tolerance_s": 0.05}
    (ROOT / f"outputs/w5/spline/energy_styles_{a.track}{a.tag}.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
