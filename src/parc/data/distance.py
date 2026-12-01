"""The one definition of distance along a lap (PLAN_TRACK_A.md Task A1, Clean and Features).

`parc.data.clean` writes `car_data_clean.distance_m` with `lap_distance_m`, and
`parc.features.lap_distance` delegates to it, so the training tables and the served features cannot
disagree on where a car was.

The model:

- A lap is a list of samples at `t_lap_s` seconds since the lap start, each with a speed. Distance
  is integrated by the right rectangle rule from the lap start: the sample at `t[i]` adds
  `speed[i] / 3.6 * (t[i] - t[i-1])`, the first sample's step running from `t = 0`. A gap in the
  samples is bridged by the next sample's speed. Nothing is interpolated into the data.
- A sample with a NaN speed is dropped from the integration: it adds nothing, and the next valid
  sample's step runs from the last valid sample. Its own distance is the distance of the last valid
  sample before it (0 before the first), so the lap is kept and the curve never folds back.
- The integrated distance at a time between two samples is the linear interpolation of the
  cumulative distance between them (the same rule, read at that time), so a sector end that falls
  between samples is placed consistently.
- Rescaling: with no sector bounds, the whole lap is scaled so it ends on the official length. With
  `sector_bounds_m` (the distances at the ends of every sector but the last) and one sector time
  each, each sector is scaled to land on its bound (a piecewise-linear map of the integrated
  distance). When a sector time is NaN (lap 1 of a race has no sector 1 time) or the sector ends
  would not be strictly increasing inside the lap, the lap falls back to the whole-lap rescale.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


class NoDistance(ValueError):
    """The lap has no positive integrated distance, so it cannot be rescaled."""


def integrated_distance_m(t_lap_s, speed_kmh) -> np.ndarray:
    """Distance at each sample before any rescaling (see the module docstring)."""
    t = np.asarray(t_lap_s, dtype=float)
    v = np.asarray(speed_kmh, dtype=float)
    if len(t) == 0:
        return np.zeros(0)
    valid = ~np.isnan(v)
    out = np.zeros(len(t))
    if not valid.any():
        return out
    tv = t[valid]
    step = v[valid] / 3.6 * np.diff(np.concatenate([[0.0], tv]))
    cum = np.cumsum(step)
    # each sample carries the distance of the last valid sample at or before it
    idx = np.cumsum(valid) - 1
    out = np.where(idx >= 0, cum[np.maximum(idx, 0)], 0.0)
    return out


def _sector_knots(
    t_lap_s: np.ndarray,
    speed_kmh: np.ndarray,
    raw: np.ndarray,
    sector_times_s: Sequence[float],
) -> np.ndarray | None:
    """Integrated distance at each sector end, or None when a sector time is missing."""
    times = np.asarray(sector_times_s, dtype=float)
    if np.isnan(times).any():
        return None
    valid = ~np.isnan(speed_kmh)
    tp = np.concatenate([[0.0], t_lap_s[valid]])
    dp = np.concatenate([[0.0], raw[valid]])
    return np.interp(np.cumsum(times), tp, dp)


def lap_distance_m(
    t_lap_s,
    speed_kmh,
    official_length_m: float,
    sector_bounds_m: Sequence[float] | None = None,
    sector_times_s: Sequence[float] | None = None,
) -> np.ndarray:
    """Distance along the lap in metres at each sample, rescaled to `official_length_m`.

    `sector_times_s` are the durations of the first sectors, one per bound in `sector_bounds_m`.
    Raises NoDistance when the lap integrates to no distance, and ValueError when bounds are given
    without one sector time each.
    """
    t = np.asarray(t_lap_s, dtype=float)
    v = np.asarray(speed_kmh, dtype=float)
    raw = integrated_distance_m(t, v)
    if len(raw) == 0:
        return raw
    total = float(raw[-1])
    if not total > 0:
        raise NoDistance("the lap has no distance to rescale")
    length = float(official_length_m)
    whole = raw * (length / total)
    if not sector_bounds_m:
        return whole
    bounds = [float(b) for b in sector_bounds_m]
    if sector_times_s is None or len(sector_times_s) != len(bounds):
        raise ValueError(f"{len(bounds)} sector bounds need {len(bounds)} sector times")
    knots = _sector_knots(t, v, raw, sector_times_s)
    if knots is None:
        return whole
    raw_knots = np.concatenate([[0.0], knots, [total]])
    true_knots = np.concatenate([[0.0], bounds, [length]])
    if np.any(np.diff(raw_knots) <= 0) or np.any(np.diff(true_knots) <= 0):
        return whole
    return np.interp(raw, raw_knots, true_knots)
