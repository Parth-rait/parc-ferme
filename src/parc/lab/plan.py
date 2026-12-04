"""The World control-plan contract (LLD 4.5): what the Lab hands the World, and when the World must refuse it.

A plan is compatible only when every hash matches the World's configuration EXACTLY. A null hash on either side
never matches (the rules hash is `not_yet_exported` in the pinned World, so a rules-bound plan is refused until the
World exports one). A plan built on a track the World has never seen (a TUMFTM CSV) carries no track hash and is
refused. No rescaling, no tyre substitution, no pit-lap shift.

Frames: the plan stores offsets in the World convention (positive RIGHT); the Lab solvers work positive LEFT.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from parc.lab.styles import STYLE_NAMES, DrivingStyle

HASH_FIELDS = (
    "world_commit",
    "car_config_hash",
    "rules_config_hash",
    "track_config_hash",
    "ggv_export_hash",
)


class PlanRejected(ValueError):
    """The World refuses this plan; the message lists every reason."""


@dataclass(frozen=True)
class WorldCompatibility:
    world_commit: str | None
    car_config_hash: str | None
    rules_config_hash: str | None
    track_config_hash: str | None
    ggv_export_hash: str | None

    def as_dict(self) -> dict[str, str | None]:
        return {f: getattr(self, f) for f in HASH_FIELDS}


@dataclass(frozen=True)
class ControlPlan:
    style_name: str
    objective: str  # LLD 4.5 name
    compat: WorldCompatibility
    driver_id: str
    s_m: np.ndarray
    reference_offset_right_m: np.ndarray
    speed_target_mps: np.ndarray
    solver_status: str
    energy_soc_start_mj: float
    energy_soc_end_mj: float
    deploy_kw: np.ndarray | None = None
    label: str = "MODELLED (Lab reduced model on the World g-g-v); ideal-driver candidate until the World drives it"

    def canonical(self) -> dict:
        def arr(a: np.ndarray | None):
            return None if a is None else [round(float(x), 6) for x in np.asarray(a).ravel()]

        return {
            "style": self.style_name,
            "objective": self.objective,
            "compat": self.compat.as_dict(),
            "driver_id": self.driver_id,
            "s_m": arr(self.s_m),
            "reference_offset_right_m": arr(self.reference_offset_right_m),
            "speed_target_mps": arr(self.speed_target_mps),
            "solver_status": self.solver_status,
            "energy_soc_start_mj": round(self.energy_soc_start_mj, 6),
            "energy_soc_end_mj": round(self.energy_soc_end_mj, 6),
            "deploy_kw": arr(self.deploy_kw),
        }

    @property
    def plan_hash(self) -> str:
        text = json.dumps(self.canonical(), sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def build_plan(
    *,
    style: DrivingStyle,
    compat: WorldCompatibility,
    driver_id: str,
    s_m: np.ndarray,
    offset_left_m: np.ndarray,
    speed_mps: np.ndarray,
    solver_status: str,
    energy_soc_start_mj: float,
    energy_soc_end_mj: float,
    deploy_kw: np.ndarray | None = None,
) -> ControlPlan:
    return ControlPlan(
        style_name=style.name,
        objective=style.lld_objective,
        compat=compat,
        driver_id=driver_id,
        s_m=np.asarray(s_m, dtype=float),
        reference_offset_right_m=-np.asarray(offset_left_m, dtype=float),
        speed_target_mps=np.asarray(speed_mps, dtype=float),
        solver_status=solver_status,
        energy_soc_start_mj=float(energy_soc_start_mj),
        energy_soc_end_mj=float(energy_soc_end_mj),
        deploy_kw=None if deploy_kw is None else np.asarray(deploy_kw, dtype=float),
    )


def validate_plan_against_world(plan: ControlPlan, world: Mapping[str, str | None]) -> bool:
    """Return True if the World may execute the plan; raise PlanRejected with every reason otherwise."""
    reasons: list[str] = []
    mine = plan.compat.as_dict()
    for field in HASH_FIELDS:
        a, b = mine[field], world.get(field)
        if a is None or b is None:
            reasons.append(f"{field}: null on {'plan' if a is None else 'World'} side never matches")
        elif a != b:
            reasons.append(f"{field}: plan {a[:19]}... does not match World {b[:19]}...")
    if plan.solver_status != "Solve_Succeeded":
        reasons.append(f"solver status {plan.solver_status!r} is not Solve_Succeeded")
    if plan.style_name not in STYLE_NAMES:
        reasons.append(f"unknown style {plan.style_name!r}")
    n = len(plan.s_m)
    if (
        n < 3
        or plan.reference_offset_right_m.shape != (n,)
        or plan.speed_target_mps.shape != (n,)
        or not np.all(np.diff(plan.s_m) > 0)
    ):
        reasons.append("grid: s_m must be strictly increasing and match offset and speed arrays")
    if not np.all(np.isfinite(plan.speed_target_mps)) or np.any(plan.speed_target_mps <= 0):
        reasons.append("speed targets must be finite and positive")
    if not np.all(np.isfinite(plan.reference_offset_right_m)):
        reasons.append("reference offsets must be finite")
    if plan.style_name != "qualifying" and plan.energy_soc_end_mj < plan.energy_soc_start_mj - 1e-6:
        reasons.append("D44: only a qualifying lap may end with less energy than it started with")
    if reasons:
        raise PlanRejected("; ".join(reasons))
    return True


@dataclass(frozen=True)
class TrackingReport:
    path_error_max_m: float
    path_error_rms_m: float
    speed_error_rms_mps: float
    lap_time_gap_fraction: float
    lap_time_gap_s: float

    def as_dict(self) -> dict[str, float]:
        return {
            "path_error_max_m": self.path_error_max_m,
            "path_error_rms_m": self.path_error_rms_m,
            "speed_error_rms_mps": self.speed_error_rms_mps,
            "lap_time_gap_fraction": self.lap_time_gap_fraction,
            "lap_time_gap_s": self.lap_time_gap_s,
        }


def tracking_report(
    plan: ControlPlan,
    *,
    world_s_m: np.ndarray,
    world_offset_right_m: np.ndarray,
    world_speed_mps: np.ndarray,
    world_lap_time_s: float,
    planned_lap_time_s: float,
) -> TrackingReport:
    """Path error, speed error and lap-time gap as three separate numbers (D31); never combined."""
    ref_off = np.interp(world_s_m, plan.s_m, plan.reference_offset_right_m, period=None)
    ref_v = np.interp(world_s_m, plan.s_m, plan.speed_target_mps)
    path = np.asarray(world_offset_right_m, dtype=float) - ref_off
    speed = np.asarray(world_speed_mps, dtype=float) - ref_v
    gap = world_lap_time_s - planned_lap_time_s
    return TrackingReport(
        path_error_max_m=float(np.max(np.abs(path))),
        path_error_rms_m=float(np.sqrt(np.mean(path**2))),
        speed_error_rms_mps=float(np.sqrt(np.mean(speed**2))),
        lap_time_gap_fraction=float(gap / planned_lap_time_s),
        lap_time_gap_s=float(gap),
    )


def to_ai_grid(
    plan: ControlPlan, *, plan_length_m: float, track_length_m: float, n_points: int
) -> tuple[np.ndarray, np.ndarray]:
    """Resample a plan to the World AI's uniform grid (``AiTrack.n`` points), periodic in the lap.

    The Lab's centreline is a spline through the World's own samples, so its length differs a little from the
    track file's; positions are matched by FRACTION of the lap (ASSUMED, error about the length ratio, under 0.2
    percent on RISE). Returns (offsets, speeds) in the World convention (offsets positive right), ready for the
    proposed `makeDrivePlanFromTargets` hook (.parc/handoff/PROPOSED_W5_ADAPTER.diff).
    """
    if plan_length_m <= 0 or track_length_m <= 0 or n_points < 8:
        raise ValueError("lengths must be positive and n_points at least 8")
    frac = np.arange(n_points) / n_points
    x = frac * plan_length_m
    offsets = np.interp(x, plan.s_m, plan.reference_offset_right_m, period=plan_length_m)
    speeds = np.interp(x, plan.s_m, plan.speed_target_mps, period=plan_length_m)
    return offsets, speeds


def world_config_from_manifests(
    race_manifest: Mapping, ggv_capability_doc: Mapping, ggv_export_hash: str
) -> dict[str, str | None]:
    """The World configuration a plan is checked against, from the World's own export manifests.

    track and rules hashes come from a race-export manifest (track = sha256 of the track_data.json bytes; rules =
    the compiled-rules hash, null unless the race ran with a rules profile). The race-export manifest carries NO car
    hash (the car lives in source), so the car hash is taken from the g-g-v capability export, which does; the two
    exports must name the same World commit or the plan is refused. This split is an owner decision (W5 handoff).
    """

    def h(block: Mapping, name: str) -> str | None:
        entry = (block.get("config_hashes") or {}).get(name) or {}
        return entry.get("hash") if (entry.get("availability") or {}).get("status") == "available" else None

    ggv_manifest = ggv_capability_doc["manifest"]
    if race_manifest.get("world_commit") != ggv_manifest.get("world_commit"):
        raise PlanRejected("world_commit: the race export and the g-g-v export come from different World commits")
    return {
        "world_commit": race_manifest.get("world_commit"),
        "car_config_hash": h(ggv_manifest, "car"),
        "rules_config_hash": h(race_manifest, "rules"),
        "track_config_hash": h(race_manifest, "track"),
        "ggv_export_hash": ggv_export_hash,
    }


def plan_to_json(
    plan: ControlPlan,
    ai_offsets_right_m: np.ndarray,
    ai_speeds_mps: np.ndarray,
    planned_lap_time_s: float | None = None,
) -> dict:
    """Serialisable plan: LLD 4.5 fields plus the AI-grid arrays the proposed World hook would read."""
    return {
        "schema_version": "1.0",
        "plan_id": plan.plan_hash[7:23],
        "plan_hash": plan.plan_hash,
        "world_compatibility": plan.compat.as_dict(),
        "driver_id": plan.driver_id,
        "objective": plan.objective,
        "style": plan.style_name,
        "label": plan.label,
        "solver": {"status": plan.solver_status},
        "planned_lap_time_s": None if planned_lap_time_s is None else round(float(planned_lap_time_s), 4),
        "energy": {"soc_start_mj": plan.energy_soc_start_mj, "soc_end_mj": plan.energy_soc_end_mj},
        "ai_grid": {
            "n_points": int(len(ai_speeds_mps)),
            "offsets_right_m": [round(float(x), 4) for x in ai_offsets_right_m],
            "speeds_mps": [round(float(x), 3) for x in ai_speeds_mps],
        },
        "constraints": {"max_tracking_error_m": None, "max_speed_error_mps": None, "note": "null until the owner freezes the W5 study"},
    }
