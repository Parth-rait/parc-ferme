"""Command-line entry point for the runnable synthetic Lab demonstration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from parc.lab.assumptions import load_lab_assumptions
from parc.lab.energy_ocp import solve_deployment_ocp
from parc.lab.envelope import GGVEnvelope
from parc.lab.qss import TrackLine, solve_qss
from parc.lab.race import search_one_stop
from parc.lab.rules import RuleSet, load_dry_tyre_rules

ROOT = Path(__file__).resolve().parents[3]


def synthetic_envelope() -> GGVEnvelope:
    speed = np.array([0.0, 20.0, 40.0, 60.0, 80.0, 100.0])
    lateral_fraction = np.array([0.0, 0.25, 0.50, 0.75, 1.0])
    lateral_max = np.array([18.0, 18.5, 18.0, 17.0, 15.5, 14.0])
    drive_zero = np.array([11.0, 10.0, 8.5, 6.5, 4.2, 2.0])
    brake_zero = np.array([14.0, 14.0, 13.5, 12.5, 11.0, 9.0])
    factors = np.sqrt(1.0 - lateral_fraction**2)
    return GGVEnvelope(
        speed_mps=speed,
        lateral_fraction=lateral_fraction,
        lateral_max_mps2=lateral_max,
        drive_ax_mps2=drive_zero[:, None] * factors[None, :],
        brake_ax_mps2=brake_zero[:, None] * factors[None, :],
        source="synthetic-demo-only",
        world_commit="not-a-World-export",
    )


def synthetic_track(segments: int = 720) -> TrackLine:
    length = 5200.0
    ds = np.full(segments, length / segments)
    s = np.linspace(0.0, length, segments, endpoint=False)
    corners = [450, 1050, 1720, 2580, 3440, 4150, 4820]
    curvature = np.zeros(segments)
    for index, center in enumerate(corners):
        width = 45.0 if index in (1, 4) else 65.0
        magnitude = 0.012 if index in (1, 4) else 0.008
        distance = np.minimum(np.abs(s - center), length - np.abs(s - center))
        # Each corner has one direction; direction changes between corners,
        # not sample-by-sample along the racing line.
        direction = 1.0 if index % 2 == 0 else -1.0
        curvature += direction * magnitude * np.exp(-0.5 * (distance / width) ** 2)
    return TrackLine(ds_m=ds, curvature_inv_m=curvature, name="Synthetic 5.2 km benchmark")


def run_demo() -> dict[str, object]:
    rules_path = ROOT / "config" / "rules" / "2026" / "fia-section-c-issue-21.yaml"
    rules = RuleSet.from_yaml(rules_path)
    envelope = synthetic_envelope()
    track = synthetic_track()
    qss = solve_qss(track, envelope)
    if not qss.converged:
        raise RuntimeError("QSS solver did not converge on the synthetic benchmark")

    speed = np.array([275, 285, 295, 305, 315, 325, 335, 345, 300, 280, 310, 330], dtype=float)
    dt = np.full_like(speed, 1.5)
    gain = np.array([0.4, 0.5, 0.9, 1.5, 2.2, 2.5, 1.8, 0.5, 0.8, 0.3, 1.2, 2.0])
    harvest = np.zeros_like(speed)
    harvest[[0, 1, 8, 9]] = 0.15
    deployment = solve_deployment_ocp(
        speed_kph=speed,
        dt_s=dt,
        benefit_s_per_mj=gain,
        initial_energy_mj=3.4,
        harvest_mj=harvest,
        overtake=np.array(
            [False, False, True, True, True, True, False, False, False, False, True, True]
        ),
        restricted_race_sector=np.array(
            [True, True, False, False, False, False, True, True, True, True, False, False]
        ),
        terminal_energy_mj=0.2,
        rules=rules,
    )

    assumptions = load_lab_assumptions(ROOT / "config" / "lab" / "model_assumptions.yaml")
    tyre_rules = load_dry_tyre_rules(
        ROOT / "config" / "rules" / "2026" / "fia-section-b-issue-09-dry-tyres.yaml"
    )
    ranked = search_one_stop(
        assumptions.pace,
        assumptions.race_parameters(total_laps=57, tyre_rules=tyre_rules),
        compounds=("C1", "C2", "C3"),
        neutralisation=assumptions.neutralisation,
        scenarios=64,
        seed=20261125,
        inventory={"C1": 2, "C2": 3, "C3": 8},
    )
    best = ranked[0]
    result: dict[str, object] = {
        "status": "SYNTHETIC_DEMO_ONLY",
        "world_commit": "not-connected",
        "assumption_status": {**assumptions.status, "tyre_rules": tyre_rules.status},
        "qss": {
            "track_length_m": qss.track_length_m,
            "lap_time_s": qss.lap_time_s,
            "iterations": qss.iterations,
            "max_lateral_utilisation": qss.max_lateral_utilisation,
            "max_speed_mps": float(np.max(qss.speed_mps)),
        },
        "energy_ocp": {
            "solver_status": deployment.solver_status,
            "iterations": deployment.iterations,
            "predicted_time_gain_s": deployment.predicted_time_gain_s,
            "energy_start_mj": float(deployment.soc_mj[0]),
            "energy_end_mj": float(deployment.soc_mj[-1]),
            "max_deploy_kw": float(np.max(deployment.deployed_kw)),
            "total_deploy_mj": float(np.sum(deployment.deployed_kw * dt / 1000.0)),
            "total_harvest_mj": float(np.sum(harvest)),
        },
        "strategy_search": {
            "scenarios": best.scenario_count,
            "candidate_count": len(ranked),
            "best_mean_race_time_s": best.mean_time_s,
            "best_std_s": best.std_time_s,
            "best_p05_s": best.p05_time_s,
            "best_p95_s": best.p95_time_s,
            "standard_error_s": best.standard_error_s,
            "stints": [
                {"compound": s.compound, "start_lap": s.start_lap, "end_lap": s.end_lap}
                for s in best.strategy.stints
            ],
        },
        "notes": [
            "The g-g-v envelope and track are synthetic test fixtures, not World measurements.",
            "The OCP uses supplied marginal seconds/MJ benefits; those must come from World perturbation runs.",
            "The strategy evaluator is a reduced search model, not full race-control or vehicle physics.",
            "Replay finalists in the pinned full-physics World before accepting a recommendation.",
        ],
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(prog="parc-lab")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="run the synthetic QSS, energy OCP and one-stop strategy demo")
    args = parser.parse_args()
    if args.command == "demo":
        result = run_demo()
        output = json.dumps(result, indent=2)
        print(output)
        out_dir = ROOT / "outputs"
        out_dir.mkdir(exist_ok=True)
        (out_dir / "synthetic_demo_result.json").write_text(output + "\n")


if __name__ == "__main__":
    main()
