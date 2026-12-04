"""W5 diagnostics summary (2026-12-03): reads the run JSONs written by w5_convergence_chain.py into
outputs/w5/diagnostics_2026-12-03/ and writes diagnostics_summary.txt and diagnostics_summary.json. Reads only; no solving.
  python3 scripts/w5_diag_summary.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "outputs/w5/diagnostics_2026-12-03"
rows = []
for f in sorted(DIR.glob("*.json")):
    if f.name.startswith("diagnostics_summary"):
        continue
    d = json.loads(f.read_text())
    for r in d.get("runs", []):
        if r.get("status") != "SOLVED":
            rows.append({"tag": d.get("tag"), "K": r.get("K"), "status": r.get("status"), "reason": r.get("reason", "")})
            continue
        g = r.get("gates", {})
        rows.append({
            "tag": d.get("tag"), "K": r["K"], "ds": r["mesh_ds_m"], "start": r.get("start"),
            "settings": d.get("settings", {}), "ocp_lap_s": round(r["ocp_lap_s"], 4),
            "verifier_lap_ds2_s": round(r["verifier_lap_ds2_s"], 4), "verifier_lap_ds1_s": round(r["verifier_lap_ds1_s"], 4),
            "boundary_min_m": round(r["boundary_full_car_margin_min_m"], 5),
            "grip_util_max": round(r["lateral_utilisation_fine_ocp_profile"], 6),
            "long_excess_max": round(r["longitudinal_excess_fine_mps2"], 4),
            "curvature_jerk_max_1_m2": round(r["path_curvature_jerk_max_1_m2"], 6),
            "ipopt": r["ipopt"], "adaptive_rounds": len(r.get("adaptive_rounds", [])),
            "rounds": r.get("adaptive_rounds", []), "feasible": r.get("feasible"),
            "gates_failed": [k for k, v in g.items() if not v], "reevaluation_gap": round(r["reevaluation_gap_fraction"], 5),
        })
out = {"label": "MODELLED; car half-width 0.95, clearance 0.10, half-length 2.75 ASSUMED; 75 m/s = validated domain limit (model-domain-limited), NOT a top speed",
       "rows": rows}
(DIR / "diagnostics_summary.json").write_text(json.dumps(out, indent=1))
lines = [f"{'tag':34} {'K':>4} {'ds':>3} {'start':12} {'OCP':>9} {'ver ds2':>9} {'ver ds1':>9} {'bound':>9} {'util':>8} {'long':>7} {'jerk':>9} {'ipopt':22} {'feas':5} failed-gates"]
for r in rows:
    if "ocp_lap_s" not in r:
        lines.append(f"{r['tag'] or '':34} {r['K']:>4} {'':>3} {r['status']}: {r['reason'][:80]}")
        continue
    lines.append(f"{r['tag']:34} {r['K']:>4} {r['ds']:>3g} {str(r['start'])[:12]:12} {r['ocp_lap_s']:9.4f} {r['verifier_lap_ds2_s']:9.4f} {r['verifier_lap_ds1_s']:9.4f} {r['boundary_min_m']:9.5f} {r['grip_util_max']:8.5f} {r['long_excess_max']:7.3f} {r['curvature_jerk_max_1_m2']:9.5f} {r['ipopt']:22} {str(r['feasible']):5} {','.join(r['gates_failed'])}")
    for rd in r["rounds"]:
        lines.append(f"    round {rd['round']}: extra={rd['extra_points']} ocp={rd['ocp_lap_s']} margin={rd['margin_min_m']} util={rd['lat_util_max']} long={rd['long_excess_max']} bad(m,u,l)=({rd['n_bad_margin']},{rd['n_bad_util']},{rd['n_bad_long']}) {rd['ipopt']}")
(DIR / "diagnostics_summary.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
