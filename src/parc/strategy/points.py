"""Championship points by finishing position, from the season's table in `config/strategy.yaml`.

No table lives in code. Positions below the table score 0. The fastest-lap point is ignored (it
is not a strategy outcome the backend models), and the config says so.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike

from parc.strategy.config import StrategyConfig


def _table(season: int, cfg: StrategyConfig) -> np.ndarray:
    try:
        table = cfg.points.tables[season]
    except KeyError:
        raise ValueError(f"no points table for season {season}") from None
    return np.asarray(table, dtype=float)


def points_for_position(season: int, position: int, cfg: StrategyConfig) -> float:
    """Points for one finishing position (1 is the winner)."""
    return float(points_of(np.asarray([position]), season, cfg)[0])


def points_of(position_samples: ArrayLike, season: int, cfg: StrategyConfig) -> np.ndarray:
    """Points for each finishing position in an array of any shape, same shape out."""
    pos = np.asarray(position_samples)
    if pos.size and not np.issubdtype(pos.dtype, np.integer):
        if not np.all(np.equal(np.mod(pos, 1), 0)):
            raise ValueError("finishing positions are whole numbers")
        pos = pos.astype(int)
    if pos.size and pos.min() < 1:
        raise ValueError("a finishing position is at least 1")
    table = _table(season, cfg)
    padded = np.concatenate([table, [0.0]])  # index len(table) scores 0
    idx = np.minimum(pos.astype(int) - 1, len(table))
    return padded[idx]


def expected_points(
    position_samples: ArrayLike, season: int, cfg: StrategyConfig
) -> float | np.ndarray:
    """Mean points over the last axis of `position_samples` (the runs): a float for one set of
    samples, an array for a batch of shape (..., n_runs)."""
    pts = points_of(position_samples, season, cfg)
    if pts.ndim == 0 or pts.shape[-1] == 0:
        raise ValueError("expected_points needs at least one sample")
    mean = pts.mean(axis=-1)
    return float(mean) if np.ndim(mean) == 0 else mean
