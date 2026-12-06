"""One-lap Lab-World agreement harness (W2 T11, plan section 6, D43).

Takes a rules-on World export (conventions 0.2, one car, a flying lap) and compares it with the Lab on the same lap:

* the Lab DC-bus ledger (`parc.lab.powertrain.dc_bus_store_step`) replayed on the World's recorded DC-bus powers must
  reproduce the World store trace;
* the Lab QSS lap (`parc.lab.qss.solve_qss`) from a g-g-v envelope, on the line the World drove (curvature from the
  exported x and z; y is up in the World frame), against the World lap time and speed profile.

It reports; it does not tune. Tolerances come from a registered file (`config/world/agreement_tolerances_w2.yaml`) and
`judge` only compares a result with them. Errors are Lab minus World for lap time and speed, World minus Lab for the
store (the sign says which side holds more energy). Time and speed are compared at the same fraction of the lap
(`distance_m / lap length`), because the driven line is a little longer than the centreline the World's distance counts.
The sample's DC-bus power is taken to be the power that moved the store into that sample.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from parc.lab.envelope import GGVEnvelope
from parc.lab.powertrain import ErsSplit, dc_bus_store_step
from parc.lab.qss import TrackLine, solve_qss

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_TOLERANCES = _REPO_ROOT / "config" / "world" / "agreement_tolerances_w2.yaml"
TOLERANCE_KEYS = (
    "lap_length_m",
    "lap_time_relative_error",
    "speed_rms_mps",
    "ledger_replay_max_mj",
    "counter_reset_frames",
    "lab_runtime_s",
)
_SPLIT_KEYS = (
    "ers_motor_deploy_efficiency_fraction",
    "ers_store_deploy_efficiency_fraction",
    "ers_motor_harvest_efficiency_fraction",
    "ers_store_harvest_efficiency_fraction",
)


def load_tolerances(path: str | Path | None = None) -> dict[str, float]:
    """The registered tolerances. A missing status line, a missing or unknown key, or an entry without a reason is refused."""
    source = Path(path) if path is not None else DEFAULT_TOLERANCES
    raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping) or not isinstance(raw.get("status"), str) or not raw["status"]:
        raise ValueError(f"{source}: a status line is required")
    entries = raw.get("tolerances")
    if not isinstance(entries, Mapping):
        raise ValueError(f"{source}: no tolerances mapping")
    unknown = sorted(set(entries) - set(TOLERANCE_KEYS))
    missing = sorted(set(TOLERANCE_KEYS) - set(entries))
    if unknown:
        raise ValueError(f"{source}: unknown tolerance(s) {unknown}")
    if missing:
        raise ValueError(f"{source}: missing tolerance(s) {missing}")
    out: dict[str, float] = {}
    for name, e in entries.items():
        v = e.get("value") if isinstance(e, Mapping) else None
        if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
            raise ValueError(f"{source}: {name} needs a positive finite value")
        if not e.get("unit") or not e.get("reason"):
            raise ValueError(f"{source}: {name} needs a unit and a reason")
        out[name] = float(v)
    return out


def select_lap(
    traces: Sequence[Mapping[str, Any]], driver: str, lap: int
) -> list[Mapping[str, Any]]:
    rows = sorted(
        (r for r in traces if r["driver_id"] == driver and r["lap_number"] == lap),
        key=lambda r: r["sample_index"],
    )
    if len(rows) < 3:
        raise ValueError(f"driver {driver} has no usable lap {lap} in the export")
    return rows


def lap_length_from_distances(distance_m: Sequence[float] | np.ndarray) -> float:
    """The last lap distance plus one sample step (the last sample is a step short of the line)."""
    d = np.asarray(distance_m, dtype=float)
    return float(d[-1] + (d[-1] - d[-2]))


def lap_length_m(lap: Sequence[Mapping[str, Any]]) -> float:
    return lap_length_from_distances([float(r["distance_m"]) for r in lap])


def periodic_interp(
    fraction: np.ndarray, node_fraction: np.ndarray, node_values: np.ndarray
) -> np.ndarray:
    """Interpolate a periodic profile given at node fractions in [0, 1) onto fractions, wrapping at the lap end."""
    return np.interp(
        fraction, np.append(node_fraction, 1.0), np.append(node_values, node_values[0])
    )


def distance_weighted_rms(distance_m: np.ndarray, lab_v: np.ndarray, world_v: np.ndarray) -> float:
    """RMS of lab minus world, each sample weighted by the distance it covers (the step to the next sample)."""
    weights = np.append(np.diff(distance_m), distance_m[-1] - distance_m[-2])
    return float(math.sqrt(np.sum(weights * (lab_v - world_v) ** 2) / np.sum(weights)))


def lap_time_s(lap: Sequence[Mapping[str, Any]]) -> float:
    t = np.array([float(r["elapsed_time_s"]) for r in lap])
    return float(t[-1] - t[0] + (t[-1] - t[-2]))


def driven_line(lap: Sequence[Mapping[str, Any]], *, ds_m: float = 10.0) -> TrackLine:
    """The line the car drove as a closed `TrackLine`: x, z resampled at equal arc length, curvature from three points."""
    xy = np.array([[float(r["x_m"]), float(r["z_m"])] for r in lap])  # World frame: y is up
    closed = np.vstack([xy, xy[:1]])
    seg = np.hypot(*np.diff(closed, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    n = max(3, round(s[-1] / ds_m))
    grid = np.linspace(0.0, s[-1], n, endpoint=False)
    px, py = np.interp(grid, s, closed[:, 0]), np.interp(grid, s, closed[:, 1])
    p = np.stack([px, py], axis=1)
    a, b, c = np.roll(p, 1, axis=0), p, np.roll(p, -1, axis=0)
    ab, bc, ca = b - a, c - b, a - c
    cross = ab[:, 0] * bc[:, 1] - ab[:, 1] * bc[:, 0]
    denom = np.hypot(*ab.T) * np.hypot(*bc.T) * np.hypot(*ca.T)
    kappa = 2.0 * cross / np.maximum(denom, 1e-12)
    return TrackLine(np.full(n, s[-1] / n), kappa, name="driven line")


@dataclass(frozen=True)
class LedgerReplay:
    max_abs_error_mj: float
    final_error_mj: float  # World minus Lab
    lab_energy_mj: np.ndarray


def _split(manifest: Mapping[str, Any]) -> tuple[ErsSplit, float]:
    try:
        wp = manifest["replay"]["world_parameters"]
    except (KeyError, TypeError) as exc:
        raise ValueError("manifest has no replay.world_parameters") from exc
    if wp.get("energy_counting_point") != "dc_bus":
        raise ValueError(
            "the agreement harness replays the DC-bus ledger: energy_counting_point must be dc_bus"
        )
    for k in (*_SPLIT_KEYS, "ers_store_capacity_mj"):
        if type(wp.get(k)) not in (int, float):
            raise ValueError(f"manifest world_parameters.{k} is missing")
    split = ErsSplit(*(float(wp[k]) for k in _SPLIT_KEYS))
    return split, float(wp["ers_store_capacity_mj"])


def replay_store_trace(
    lap: Sequence[Mapping[str, Any]], manifest: Mapping[str, Any]
) -> LedgerReplay:
    """The Lab ledger on the World's DC-bus power (+ deploy, - harvest), started from the World's first store value."""
    split, capacity = _split(manifest)
    t = np.array([float(r["elapsed_time_s"]) for r in lap])
    world = np.array([float(r["energy_store_mj"]) for r in lap])
    bus = np.array([float(r["channels"]["ers_dc_bus_power_kw"]) for r in lap])
    lab = np.empty_like(world)
    lab[0] = world[0]
    for i in range(1, len(lap)):
        lab[i] = dc_bus_store_step(
            lab[i - 1],
            bus_deploy_kw=max(bus[i], 0.0),
            bus_harvest_kw=max(-bus[i], 0.0),
            dt_s=t[i] - t[i - 1],
            split=split,
            store_max_mj=capacity,
        ).energy_mj
    err = world - lab
    return LedgerReplay(float(np.max(np.abs(err))), float(err[-1]), lab)


def counter_reset_offset_frames(rows: Sequence[Mapping[str, Any]], lap: int) -> int | None:
    """Samples between the lap clock starting `lap` and the lap counters dropping; None if the counters never drop there."""
    lap_start = next((i for i, r in enumerate(rows) if r["lap_number"] == lap), None)
    if lap_start is None or lap_start == 0:
        return None
    for name in ("lap_deploy_mj", "lap_harvest_mj"):
        v = [float(r["channels"].get(name) or 0.0) for r in rows]
        drops = [i for i in range(1, len(v)) if v[i] < v[i - 1] - 1e-12]
        if drops:
            return min(drops, key=lambda i: abs(i - lap_start)) - lap_start
    return None


@dataclass(frozen=True)
class AgreementResult:
    driver: str
    lap: int
    lap_length_m: float
    world_lap_time_s: float
    lab_lap_time_s: float
    lap_time_error_s: float  # Lab minus World
    lap_time_relative_error: float  # absolute error over the World lap time
    speed_rms_mps: float  # RMS over s of Lab minus World
    ledger_max_abs_error_mj: float
    ledger_final_error_mj: float
    counter_reset_offset_frames: int | None
    ledger_runtime_s: float
    lab_runtime_s: float  # driven line plus QSS


def compare_lap(
    traces: Sequence[Mapping[str, Any]],
    manifest: Mapping[str, Any],
    envelope: GGVEnvelope,
    *,
    driver: str,
    lap: int,
    ds_m: float = 10.0,
) -> AgreementResult:
    rows = sorted((r for r in traces if r["driver_id"] == driver), key=lambda r: r["sample_index"])
    this = select_lap(traces, driver, lap)
    t0 = time.perf_counter()
    ledger = replay_store_trace(this, manifest)
    t1 = time.perf_counter()
    track = driven_line(this, ds_m=ds_m)
    qss = solve_qss(track, envelope)
    t2 = time.perf_counter()

    length = lap_length_m(this)
    dist = np.array([float(r["distance_m"]) for r in this])
    world_v = np.array([float(r["speed_mps"]) for r in this])
    nodes = np.concatenate([[0.0], np.cumsum(track.ds_m)[:-1]]) / track.length_m
    lab_v = periodic_interp(dist / length, nodes, qss.speed_mps)
    rms = distance_weighted_rms(dist, lab_v, world_v)
    world_t = lap_time_s(this)
    return AgreementResult(
        driver=driver,
        lap=lap,
        lap_length_m=length,
        world_lap_time_s=world_t,
        lab_lap_time_s=float(qss.lap_time_s),
        lap_time_error_s=float(qss.lap_time_s) - world_t,
        lap_time_relative_error=abs(float(qss.lap_time_s) - world_t) / world_t,
        speed_rms_mps=rms,
        ledger_max_abs_error_mj=ledger.max_abs_error_mj,
        ledger_final_error_mj=ledger.final_error_mj,
        counter_reset_offset_frames=counter_reset_offset_frames(rows, lap),
        ledger_runtime_s=t1 - t0,
        lab_runtime_s=t2 - t1,
    )


def judge(
    result: AgreementResult, tolerances: Mapping[str, float], *, track_length_m: float | None = None
) -> dict[str, bool]:
    """True where the result is within the registered tolerance. A check that could not be made is False, not skipped."""
    expected_length = result.lap_length_m if track_length_m is None else track_length_m
    offset = result.counter_reset_offset_frames
    return {
        "lap_length_m": abs(result.lap_length_m - expected_length) <= tolerances["lap_length_m"],
        "lap_time_relative_error": result.lap_time_relative_error
        <= tolerances["lap_time_relative_error"],
        "speed_rms_mps": result.speed_rms_mps <= tolerances["speed_rms_mps"],
        "ledger_replay_max_mj": result.ledger_max_abs_error_mj
        <= tolerances["ledger_replay_max_mj"],
        "counter_reset_frames": offset is not None
        and abs(offset) <= tolerances["counter_reset_frames"],
        "lab_runtime_s": result.lab_runtime_s <= tolerances["lab_runtime_s"],
    }
