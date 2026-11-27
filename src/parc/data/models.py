"""Data contracts shared by the pipeline modules: configs, the raw weekend, exceptions.

Only parc.core is imported from parc. Nothing here names a circuit, driver or lap count.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict

from parc.core import RefusalCode

SessionRole = Literal["practice", "qualifying", "sprint_qualifying", "sprint", "race"]


class UnknownFormat(ValueError):
    """The event format is not a race weekend format (for example testing)."""


class CacheMiss(RuntimeError):
    """A FastF1 cache item is missing. Nothing is fetched."""


class RaceNotEligible(RuntimeError):
    def __init__(self, code: RefusalCode | str):
        super().__init__(str(code))
        self.code = code


class CircuitLengthMissing(RuntimeError):
    """The circuit layout in use has no official length entered. Never guessed."""


class RaceConfig(BaseModel):
    """One Grand Prix, from config/races/<year>.yaml."""

    model_config = ConfigDict(frozen=True)

    race_id: str  # <year>_<circuit_key>, unique
    year: int
    round: int
    event_name: str
    circuit_key: str
    event_format: str
    sessions: list[str]  # in schedule order
    race_date: date | None = None


class CircuitConfig(BaseModel):
    """One circuit layout in use in a given season (resolved from config/circuits.yaml)."""

    model_config = ConfigDict(frozen=True)

    circuit_key: str
    name: str
    layout_id: str  # <circuit_key>@<from>; a layout change gives a new id
    official_length_m: float | None
    sector_bounds_m: list[float] | None = None
    zones: list[dict] | None = None  # [{name, start_m, end_m}]


@dataclass
class RawSession:
    """One FastF1 session as plain frames, in FastF1's own column names.

    car_data and position_data are dicts of driver code -> frame, and exist for the race only.
    """

    name: str
    role: SessionRole
    laps: pd.DataFrame
    timing_app: pd.DataFrame
    race_control: pd.DataFrame
    track_status: pd.DataFrame
    weather: pd.DataFrame
    session_status: pd.DataFrame = field(default_factory=pd.DataFrame)
    driver_info: pd.DataFrame = field(default_factory=pd.DataFrame)
    car_data: dict[str, pd.DataFrame] = field(default_factory=dict)
    position_data: dict[str, pd.DataFrame] = field(default_factory=dict)
    total_laps_at_start: int | None = None  # distance in force when racing began
    scheduled_laps: int | None = None
    circuit_info: dict | None = None  # corners (distances) and rotation, race only
    misaligned: dict[str, int] = field(
        default_factory=dict
    )  # driver -> laps FastF1 could not align
    repaired_stints: dict[str, int] = field(
        default_factory=dict
    )  # driver -> stints FastF1 repaired


@dataclass
class RawWeekend:
    config: RaceConfig
    sessions: dict[str, RawSession]  # schedule order

    @property
    def race(self) -> RawSession:
        return next(s for s in self.sessions.values() if s.role == "race")


class EligibilityParams(BaseModel):
    """Thresholds, all ASSUMED, from params.yaml."""

    model_config = ConfigDict(frozen=True)

    min_lap_coverage: float = 0.90  # share of expected driver-laps with a lap time
    max_misaligned_pct: float = 0.15  # share of race laps FastF1 could not align
    min_result_drivers: int = 10  # cars with a reconstructable result
    session_min_lap_coverage: float = 0.70  # a weekend session below this is excluded
    session_red_flag_share: float = 0.50  # red-flagged for more than this share: excluded
    wet_compounds: tuple[str, ...] = ("INTERMEDIATE", "WET")


class Eligibility(BaseModel):
    model_config = ConfigDict(frozen=True)

    race: Literal["ok"] | RefusalCode
    reasons: list[str] = []
    sessions: dict[str, Literal["ok", "excluded"]] = {}
    session_reasons: dict[str, str] = {}
