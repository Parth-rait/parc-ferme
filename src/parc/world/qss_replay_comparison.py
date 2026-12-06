"""QSS lap against one World replay lap, compared at the same lap fraction (model against model).

The QSS solver works on nodes at cumulative arc length over the geometry length. The World lap is a sampled replay
whose distance counts its own centreline. Both are placed on the lap fraction, and the two checks below refuse a
comparison in which those fractions are not the same lap:

* the lap length implied by the World distances must agree with the geometry length within 1 %;
* each World position, projected onto the geometry centreline, must give the same lap fraction as its distance does
  (median absolute difference at most 0.005).

The result reports metrics and carries verdict NOT_REVIEWED. It has no tolerance and no pass or fail.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from parc.lab.track_io import LoadedTrack
from parc.world.agreement import (
    distance_weighted_rms,
    lap_length_from_distances,
    periodic_interp,
)

MAX_LENGTH_RELATIVE_DIFFERENCE = 0.01
MAX_MEDIAN_FRACTION_ERROR = 0.005


def _project_fractions(centreline_xy: np.ndarray, points_xy: np.ndarray) -> np.ndarray:
    """Lap fraction of each point's nearest position on the closed centreline polyline."""
    start = centreline_xy
    end = np.roll(centreline_xy, -1, axis=0)
    seg = end - start
    seg_len = np.hypot(seg[:, 0], seg[:, 1])
    if np.any(seg_len <= 0.0):
        raise ValueError("the geometry centreline has a repeated point")
    seg_len2 = seg_len**2
    total = float(np.sum(seg_len))
    arc_at_start = np.concatenate([[0.0], np.cumsum(seg_len)[:-1]])
    rel = points_xy[:, None, :] - start[None, :, :]
    t = np.clip(np.sum(rel * seg[None, :, :], axis=2) / seg_len2[None, :], 0.0, 1.0)
    closest = start[None, :, :] + t[:, :, None] * seg[None, :, :]
    d2 = np.sum((points_xy[:, None, :] - closest) ** 2, axis=2)
    nearest = np.argmin(d2, axis=1)
    rows = np.arange(len(points_xy))
    arc = arc_at_start[nearest] + t[rows, nearest] * seg_len[nearest]
    return np.mod(arc / total, 1.0)


def compare_qss_to_world(
    qss: dict[str, Any], track: LoadedTrack, replay: dict[str, Any]
) -> dict[str, Any]:
    """Compare a QSS lap on `track` with the World replay lap `replay` (parc.world.hpc_replay shape)."""
    ds = np.asarray(track.corridor.ds_m, dtype=float)
    length_geom = float(np.sum(ds))
    node_fraction = np.concatenate([[0.0], np.cumsum(ds)[:-1]]) / length_geom

    qss_speed = np.asarray(qss["speed_mps"], dtype=float)
    if qss_speed.shape != ds.shape:
        raise ValueError(
            f"QSS speed has {qss_speed.size} nodes but the geometry has {ds.size}; the speed profile is not on this track"
        )
    if not np.all(np.isfinite(qss_speed)):
        raise ValueError("QSS speed contains non-finite values")

    frames = replay["frames"]
    if len(frames) < 2:
        raise ValueError("the World replay has fewer than two frames")
    distance = np.array([float(f["distance_m"]) for f in frames], dtype=float)
    world_speed = np.array([float(f["speed_mps"]) for f in frames], dtype=float)
    positions = np.array([[float(f["position_m"][0]), -float(f["position_m"][2])] for f in frames])
    if not (np.all(np.isfinite(distance)) and np.all(np.isfinite(world_speed))):
        raise ValueError("the World replay has non-finite distance or speed")

    length_world = lap_length_from_distances(distance)
    relative = abs(length_world - length_geom) / length_geom
    if relative > MAX_LENGTH_RELATIVE_DIFFERENCE:
        raise ValueError(
            f"World lap length {length_world:.3f} m differs from the geometry length {length_geom:.3f} m "
            f"by {100.0 * relative:.2f} %; the two are not the same lap"
        )

    world_fraction_all = distance / length_world
    projected = _project_fractions(track.centreline_xy, positions)
    error = np.abs((projected - world_fraction_all + 0.5) % 1.0 - 0.5)
    median_error = float(np.median(error))
    if median_error > MAX_MEDIAN_FRACTION_ERROR:
        raise ValueError(
            f"projection of the World positions onto the geometry disagrees with the World distance: "
            f"median fraction error {median_error:.4f} exceeds {MAX_MEDIAN_FRACTION_ERROR}"
        )

    keep = (world_fraction_all >= 0.0) & (world_fraction_all < 1.0)
    n_dropped = int(np.count_nonzero(~keep))
    fraction = world_fraction_all[keep]
    dist_kept = distance[keep]
    world_kept = world_speed[keep]
    lab_kept = periodic_interp(fraction, node_fraction, qss_speed)

    weights = np.append(np.diff(dist_kept), dist_kept[-1] - dist_kept[-2])
    diff = lab_kept - world_kept
    rmse = distance_weighted_rms(dist_kept, lab_kept, world_kept)
    mae = float(np.sum(weights * np.abs(diff)) / np.sum(weights))

    qss_lap = float(qss["lap_time_s"])
    world_lap = float(replay["session"]["lap_time_s"])
    delta = qss_lap - world_lap
    return {
        "qss_lap_time_s": qss_lap,
        "world_lap_time_s": world_lap,
        "delta_s": delta,
        "delta_pct": 100.0 * delta / world_lap,
        "speed_mae_mps": mae,
        "speed_rmse_mps": rmse,
        "speed_max_abs_mps": float(np.max(np.abs(diff))),
        "n_world_samples": len(frames),
        "n_dropped": n_dropped,
        "length_check": {"l_geom_m": length_geom, "l_world_m": length_world, "rel": relative},
        "projection_check": {"median_abs_fraction_error": median_error},
        "profile": {
            "fraction": [float(v) for v in fraction],
            "distance_m": [float(v) for v in dist_kept],
            "qss_speed_mps": [float(v) for v in lab_kept],
            "world_speed_mps": [float(v) for v in world_kept],
        },
        "weighting": "distance",
        "verdict": "NOT_REVIEWED",
    }
