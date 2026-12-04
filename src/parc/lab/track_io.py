"""Closed-circuit loaders for the Lab: TUMFTM centre-line CSV (data only) and the World's track_data.json.

Lab frame: right-handed X, Y, curvature and lateral offset positive to the LEFT of travel (as `TrackCorridor`).
World file: positions are (x, y_up, z) and lateral offsets positive to the RIGHT; the Lab uses
(X, Y) = (x, -z) and offset_left = -offset_right (checked against the file's left boundary and racing-line offsets).

The curvature comes from the loader's own periodic cubic spline through the points (no TUMFTM code is used; the
CSV is read as data under its LGPL-3.0 licence).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from parc.lab.track import TrackCorridor


@dataclass(frozen=True)
class LoadedTrack:
    corridor: TrackCorridor
    centreline_xy: np.ndarray  # (n, 2) Lab frame, node i = start of segment i
    left_normal_xy: np.ndarray  # (n, 2) unit vector to the left of travel
    source_kind: str  # "tumftm_csv" | "world_track_data"
    source_path: str
    source_hash: str  # sha256 of the file bytes
    world_track_hash: str | None  # World config_hashes.track convention; None when no World file exists
    ds_m: float


def _spline_second_derivatives(t: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Second derivatives of a periodic cubic spline through (t_i, y_i); t has n+1 entries (last = period)."""
    n = len(y)
    h = np.diff(t)
    a = np.zeros((n, n))
    rhs = np.zeros(n)
    for i in range(n):
        im, ip = (i - 1) % n, (i + 1) % n
        hm, hp = h[im], h[i]
        a[i, im] += hm
        a[i, i] += 2.0 * (hm + hp)
        a[i, ip] += hp
        rhs[i] = 6.0 * ((y[ip] - y[i]) / hp - (y[i] - y[im]) / hm)
    return np.linalg.solve(a, rhs)


def _spline_eval(t: np.ndarray, y: np.ndarray, m: np.ndarray, tq: np.ndarray):
    n = len(y)
    idx = np.clip(np.searchsorted(t, tq, side="right") - 1, 0, n - 1)
    h = t[idx + 1] - t[idx]
    a = (t[idx + 1] - tq) / h
    b = (tq - t[idx]) / h
    y0, y1 = y[idx], y[(idx + 1) % n]
    m0, m1 = m[idx], m[(idx + 1) % n]
    val = a * y0 + b * y1 + ((a**3 - a) * m0 + (b**3 - b) * m1) * h**2 / 6.0
    d1 = (y1 - y0) / h - (3 * a**2 - 1) / 6.0 * h * m0 + (3 * b**2 - 1) / 6.0 * h * m1
    d2 = a * m0 + b * m1
    return val, d1, d2


def _resample_closed(
    xy: np.ndarray,
    left_w: np.ndarray,
    right_w: np.ndarray,
    ds_m: float,
    curvature_window_m: float = 0.0,
) -> tuple[TrackCorridor, np.ndarray, np.ndarray]:
    if ds_m <= 0:
        raise ValueError("ds_m must be positive")
    if np.hypot(*(xy[0] - xy[-1])) < 1e-6:
        xy, left_w, right_w = xy[:-1], left_w[:-1], right_w[:-1]
    n_in = len(xy)
    if n_in < 8:
        raise ValueError("a closed circuit needs at least 8 points")
    closed = np.vstack([xy, xy[:1]])
    chord = np.hypot(*np.diff(closed, axis=0).T)
    if np.any(chord <= 0):
        raise ValueError("consecutive points must be distinct")
    t = np.concatenate([[0.0], np.cumsum(chord)])
    mx = _spline_second_derivatives(t, xy[:, 0])
    my = _spline_second_derivatives(t, xy[:, 1])
    # arc length of the spline on a dense grid, then uniform-in-arc-length nodes
    dense_t = np.linspace(0.0, t[-1], 24 * n_in + 1)
    _, dx, _ = _spline_eval(t, xy[:, 0], mx, dense_t)
    _, dy, _ = _spline_eval(t, xy[:, 1], my, dense_t)
    speed = np.hypot(dx, dy)
    arc = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]) * np.diff(dense_t))])
    total = float(arc[-1])
    n = max(int(round(total / ds_m)), 8)
    # Geometry is computed on a fine grid (at most ~5 m) and smoothed there, THEN sampled at the requested
    # spacing, so the smoothing window is the same number of metres on every mesh (a mesh study must not change
    # the track it solves).
    sub = max(int(np.ceil(total / n / 5.0 - 0.02)), 1)
    n_fine = n * sub
    s_fine = np.arange(n_fine) * (total / n_fine)
    tq = np.interp(s_fine, arc, dense_t)
    x, dx, ddx = _spline_eval(t, xy[:, 0], mx, tq)
    y, dy, ddy = _spline_eval(t, xy[:, 1], my, tq)
    norm = np.hypot(dx, dy)
    kappa = (dx * ddy - dy * ddx) / norm**3
    if curvature_window_m < 0:
        raise ValueError("curvature_window_m must be non-negative")
    half = int(round(curvature_window_m / (total / n_fine) / 2.0))
    if half > 0:  # periodic moving average: keeps the total turning, up to sampling
        padded = np.concatenate([kappa[-half:], kappa, kappa[:half]])
        kappa = np.convolve(padded, np.ones(2 * half + 1) / (2 * half + 1), mode="valid")
    keep = slice(None, None, sub)
    tq, x, y, dx, dy, kappa, norm = (a[keep] for a in (tq, x, y, dx, dy, kappa, norm))
    tangent = np.column_stack([dx, dy]) / norm[:, None]
    left_normal = np.column_stack([-tangent[:, 1], tangent[:, 0]])
    cum_in = t[:-1]
    left = np.interp(tq, np.append(cum_in, t[-1]), np.append(left_w, left_w[0]))
    right = np.interp(tq, np.append(cum_in, t[-1]), np.append(right_w, right_w[0]))
    corridor = TrackCorridor(
        ds_m=np.full(n, total / n),
        curvature_inv_m=kappa,
        left_width_m=left,
        right_width_m=right,
    )
    return corridor, np.column_stack([x, y]), left_normal


def _hash_bytes(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def load_tumftm_csv(
    path: str | Path, *, ds_m: float = 10.0, curvature_window_m: float = 0.0
) -> LoadedTrack:
    """Read a TUMFTM track CSV: columns x_m, y_m, w_tr_right_m, w_tr_left_m (README of the pinned clone).

    The CSV centre lines are noisy in curvature (their README says so). ``curvature_window_m`` applies a periodic
    moving average of that total width to the spline curvature (ASSUMED processing; 0 means none).
    """
    p = Path(path)
    raw = p.read_bytes()
    rows = [
        [float(v) for v in line.split(",")]
        for line in raw.decode().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    arr = np.array(rows)
    if arr.ndim != 2 or arr.shape[1] != 4:
        raise ValueError("expected four columns: x_m, y_m, w_tr_right_m, w_tr_left_m")
    corridor, centre, normal = _resample_closed(
        arr[:, :2], arr[:, 3], arr[:, 2], ds_m, curvature_window_m
    )
    corridor = TrackCorridor(
        corridor.ds_m,
        corridor.curvature_inv_m,
        corridor.left_width_m,
        corridor.right_width_m,
        name=p.stem,
    )
    return LoadedTrack(corridor, centre, normal, "tumftm_csv", str(p), _hash_bytes(raw), None, ds_m)


def load_world_track_data(
    path: str | Path, *, ds_m: float = 10.0, curvature_window_m: float = 0.0
) -> LoadedTrack:
    """Read a World track_data.json: centreline samples 'p' with road width 'w' (road edges, not run-off)."""
    p = Path(path)
    raw = p.read_bytes()
    doc = json.loads(raw)
    samples = doc["samples"]
    xy = np.array([[s["p"][0], -s["p"][2]] for s in samples], dtype=float)
    half = np.array([0.5 * float(s["w"]) for s in samples], dtype=float)
    corridor, centre, normal = _resample_closed(xy, half, half, ds_m, curvature_window_m)
    corridor = TrackCorridor(
        corridor.ds_m,
        corridor.curvature_inv_m,
        corridor.left_width_m,
        corridor.right_width_m,
        name=str(doc.get("metadata", {}).get("shortName", p.parent.name)),
    )
    return LoadedTrack(
        corridor, centre, normal, "world_track_data", str(p), _hash_bytes(raw), _hash_bytes(raw), ds_m
    )
