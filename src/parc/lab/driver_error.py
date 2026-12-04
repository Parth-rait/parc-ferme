"""W7 stochastic driver-error model: an interface with ASSUMED, unfitted parameters.

Per-lap error probability is a product of a style multiplier and a situation multiplier on a base rate,
capped at a ceiling. Styles are mathematical (D14, CLAUDE.md invariant 11): the table is keyed by the six
style names of styles.py and never by a driver. Nothing here is fitted on real drivers or on World runs.

The World's own mistake counter is zero at its default AI skill (70): ai-tuning.ts:250 and the draw in
ai-opponents.ts:831. So no World run can validate these numbers yet (see the W7 handoff).

All draws come from numpy.random.default_rng(seed) (CLAUDE.md: reproducible simulation).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from parc.lab.styles import STYLE_NAMES

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = REPO_ROOT / "config" / "lab" / "w7_driver_error.yaml"


@dataclass(frozen=True)
class DriverErrorModel:
    base_prob: float
    max_prob: float
    mean_time_loss_s: float
    style_multiplier: dict[str, float]
    situation_multiplier: dict[str, float]

    def __post_init__(self) -> None:
        if not (0 <= self.base_prob <= self.max_prob <= 1):
            raise ValueError("need 0 <= base_prob <= max_prob <= 1")
        if self.mean_time_loss_s < 0:
            raise ValueError("mean time loss must be non-negative")
        if set(self.style_multiplier) != set(STYLE_NAMES):
            raise ValueError("style_multiplier must name exactly the six styles of styles.py")
        if any(v <= 0 for v in self.style_multiplier.values()):
            raise ValueError("style multipliers must be positive")
        if any(v <= 0 for v in self.situation_multiplier.values()):
            raise ValueError("situation multipliers must be positive")

    @classmethod
    def from_yaml(cls, path: str | Path = DEFAULT_PATH) -> DriverErrorModel:
        raw: dict[str, Any] = yaml.safe_load(Path(path).read_text())
        if "ASSUMED" not in str(raw.get("status", "")):
            raise ValueError("driver-error parameters must be labelled ASSUMED")
        return cls(
            base_prob=float(raw["base_error_prob_per_lap"]),
            max_prob=float(raw["max_error_prob_per_lap"]),
            mean_time_loss_s=float(raw["mean_time_loss_s"]),
            style_multiplier={k: float(v) for k, v in raw["style_multiplier"].items()},
            situation_multiplier={k: float(v) for k, v in raw["situation_multiplier"].items()},
        )

    def probability(self, style: str, situation: str) -> float:
        """Per-lap probability of one error for a style in a situation (ASSUMED model, see module doc)."""
        if style not in self.style_multiplier:
            raise KeyError(f"unknown style {style!r}")
        if situation not in self.situation_multiplier:
            raise KeyError(f"unknown situation {situation!r}")
        p = self.base_prob * self.style_multiplier[style] * self.situation_multiplier[situation]
        return float(min(p, self.max_prob))

    def draw_laps(
        self, styles: list[str], situations: list[str], *, seed: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """Error flags and time losses for a sequence of laps, one (style, situation) per lap.

        A loss is drawn only where a flag is set: exponential with the configured mean (ASSUMED).
        """
        if len(styles) != len(situations):
            raise ValueError("one style and one situation per lap")
        rng = np.random.default_rng(seed)
        p = np.array([self.probability(s, q) for s, q in zip(styles, situations, strict=True)])
        flags = rng.random(len(p)) < p
        losses = np.where(flags, rng.exponential(self.mean_time_loss_s, size=len(p)), 0.0)
        return flags, losses
