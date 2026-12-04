"""W7 report: writes the labelled W7 numbers to one JSON file (run on the HPC after the W7 tests).

Every number is labelled MODELLED (a computed output of an ASSUMED-parameter model), ASSUMED (an input),
or CITED (a value taken from a repo rules file). Nothing here is a World result.
  python scripts/w7_report.py --out outputs/w7/<job>/w7_report.json
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np

from parc.lab import w7_pointmass as pm
from parc.lab.driver_error import DriverErrorModel
from parc.lab.ers_segments import (
    check_feasibility,
    gain_by_kind,
    load_placeholders,
    load_rules_2026,
    load_store_params,
    optimal_policy,
    rule_based_policy,
    sample_segments,
)
from parc.lab.styles import make_style

STYLES = ("qualifying", "race_pace", "tyre_saving", "energy_saving", "attack", "defend")


def point_mass_block() -> dict:
    ds, kappa = pm.oval(straight_m=300.0, radius_m=60.0, nodes=600)
    car = pm.PointMassCar()
    full = pm.lap(car, ds, kappa, grip=1.0)
    styles = {}
    for name in STYLES:
        st = make_style(name)
        r = pm.lap(car, ds, kappa, grip=st.grip_cap)
        styles[name] = {
            "grip_cap": st.grip_cap,
            "lap_s": r.time_s,
            "wear_proxy": r.wear_proxy,
            "label": "MODELLED on ASSUMED point-mass oracle",
        }
    cap = make_style("tyre_saving").grip_cap
    saved = pm.lap(car, ds, kappa, grip=cap)
    return {
        "label": "MODELLED: point-mass oracle, ASSUMED car and tyre parameters; not a World or Lab result",
        "car": car.__dict__,
        "oval": {"straight_m": 300.0, "radius_m": 60.0, "nodes": 600},
        "styles": styles,
        "tyre_saving_time_cost_s": saved.time_s - full.time_s,
        "tyre_saving_wear_drop": full.wear_proxy - saved.wear_proxy,
    }


def ers_block() -> dict:
    ds, kappa = pm.oval(straight_m=300.0, radius_m=60.0, nodes=600)
    car = pm.PointMassCar()
    res = pm.lap(car, ds, kappa)
    ph = load_placeholders()
    seg = sample_segments(ds, kappa, res.speed_mps, res.accel_mps2, block_nodes=20, placeholders=ph)
    rules = load_rules_2026(date(2026, 12, 4))
    store = load_store_params(rules, start_mj=ph["start_store_mj"])
    opt = optimal_policy(seg, store, rules, end_rule="charge_sustaining")
    rule = rule_based_policy(seg, store, rules, ramp_kph=ph["rule_based_ramp_kph"])
    out = {
        "label": "MODELLED: segment LP and rule policy on the ASSUMED point-mass lap; sensitivities are ASSUMED placeholders (W6 replaces them)",
        "rules_source": "config/rules/2026 bundle via RuleSet.from_bundle (SOURCED_UNVERIFIED values; see rule_correct)",
        "rule_correct": bool(getattr(rules, "rule_correct", False)),
        "assumed_rule_ids": list(getattr(rules, "assumed_rule_ids", ())),
        "store": {
            "start_mj": store.start_mj,
            "window_mj": store.window_mj,
            "recharge_limit_mj": store.recharge_limit_mj,
            "eta_deploy": store.eta_deploy,
            "eta_harvest": store.eta_harvest,
            "label": "CITED rule limits; efficiencies ASSUMED (owner split of round trips)",
        },
        "segments": len(seg),
        "policies": {},
    }
    for pol in (opt, rule):
        rep = check_feasibility(pol, seg, store, rules, end_rule="charge_sustaining")
        out["policies"][pol.name] = {
            "gain_s": pol.gain_s,
            "solver_status": pol.status,
            "deploy_total_mj": float(pol.deploy_mj.sum()),
            "harvest_total_mj": float(pol.harvest_mj.sum()),
            "soc_min_mj": float(pol.soc_mj.min()),
            "soc_max_mj": float(pol.soc_mj.max()),
            "soc_end_mj": float(pol.soc_mj[-1]),
            "gain_by_kind_s": gain_by_kind(pol, seg),
            "feasibility": rep,
        }
    out["optimal_minus_rule_gain_s"] = opt.gain_s - rule.gain_s
    return out


def driver_error_block() -> dict:
    model = DriverErrorModel.from_yaml()
    table = {s: {q: model.probability(s, q) for q in model.situation_multiplier} for s in STYLES}
    return {
        "label": "ASSUMED parameters, MODELLED probabilities; unfitted; no real driver",
        "probability_per_lap": table,
        "mean_time_loss_s": model.mean_time_loss_s,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    report = {
        "schema": "parc.w7-report/1",
        "date": str(date.today()),
        "numpy": np.__version__,
        "pointmass": point_mass_block(),
        "ers": ers_block(),
        "driver_error": driver_error_block(),
    }
    Path(args.out).write_text(json.dumps(report, indent=2, default=float))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
