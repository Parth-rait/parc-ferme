"""Versioned file contracts between the TypeScript World and Python Lab.

SUPERSEDED by the export contract v1 (contracts/jsonschema/v1, W1-a); kept by owner decision 2026-12-01.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from parc.lab.envelope import GGVEnvelope


class StrictWorldModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class WorldExportMeta(StrictWorldModel):
    schema_version: Literal["1.0"]
    origin: Literal["world"] = "world"
    world_name: str = Field(min_length=1)
    world_commit: str = Field(min_length=7)
    car_config_hash: str = Field(min_length=8)
    rule_config_hash: str = Field(min_length=8)
    track_id: str = Field(min_length=1)
    race_id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    seed: int
    generated_at_utc: datetime
    time_step_hz: int = Field(gt=0)
    trace_sample_rate_hz: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def timestamp_is_utc(self) -> WorldExportMeta:
        stamp = self.generated_at_utc
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("generated_at_utc must include a timezone")
        if stamp.utcoffset() != UTC.utcoffset(stamp):
            raise ValueError("generated_at_utc must be UTC")
        return self


class WorldLapRow(StrictWorldModel):
    race_id: str = Field(min_length=1)
    driver_id: str = Field(min_length=1)
    lap_number: int = Field(ge=1)
    lap_time_s: float = Field(gt=0)
    sector_1_s: float | None = Field(default=None, gt=0)
    sector_2_s: float | None = Field(default=None, gt=0)
    sector_3_s: float | None = Field(default=None, gt=0)
    compound: str = Field(min_length=1)
    tyre_age_laps: float = Field(ge=0)
    fuel_mass_kg: float = Field(ge=0)
    position: int = Field(ge=1)
    track_state: Literal["green", "yellow", "vsc", "sc"]
    pit_in: bool = False
    pit_out: bool = False


class WorldPitRow(StrictWorldModel):
    race_id: str = Field(min_length=1)
    driver_id: str = Field(min_length=1)
    lap_number: int = Field(ge=1)
    pit_entry_time_s: float = Field(ge=0)
    pit_exit_time_s: float = Field(gt=0)
    stationary_time_s: float = Field(ge=0)
    pit_lane_time_s: float = Field(gt=0)
    pit_loss_s: float = Field(ge=0)
    compound_before: str = Field(min_length=1)
    compound_after: str = Field(min_length=1)
    tyre_set_id_after: str | None = None

    @model_validator(mode="after")
    def pit_times_are_ordered(self) -> WorldPitRow:
        if self.pit_exit_time_s <= self.pit_entry_time_s:
            raise ValueError("pit exit must occur after pit entry")
        if self.pit_lane_time_s > self.pit_exit_time_s - self.pit_entry_time_s + 1e-6:
            raise ValueError("pit_lane_time_s cannot exceed entry-to-exit elapsed time")
        return self


class WorldStatusEvent(StrictWorldModel):
    race_id: str = Field(min_length=1)
    elapsed_time_s: float = Field(ge=0)
    lap_number: int = Field(ge=1)
    state: Literal["green", "yellow", "vsc", "sc", "red", "chequered"]
    sector: int | None = Field(default=None, ge=1, le=3)
    reason: str = ""


class WorldIntervalRow(StrictWorldModel):
    race_id: str = Field(min_length=1)
    driver_id: str = Field(min_length=1)
    lap_number: int = Field(ge=1)
    position: int = Field(ge=1)
    gap_ahead_s: float | None = None
    interval_ahead_s: float | None = None


class WorldGridRow(StrictWorldModel):
    race_id: str = Field(min_length=1)
    driver_id: str = Field(min_length=1)
    grid_position: int = Field(ge=1)
    qualifying_time_s: float | None = Field(default=None, gt=0)


class WorldWeatherRow(StrictWorldModel):
    race_id: str = Field(min_length=1)
    elapsed_time_s: float = Field(ge=0)
    air_temperature_c: float
    track_temperature_c: float
    rainfall_mm: float = Field(ge=0)
    wind_speed_mps: float = Field(ge=0)
    wind_direction_deg: float = Field(ge=0, lt=360)


class WorldTraceRow(StrictWorldModel):
    """Downsampled trace contract; high-rate internal logs can be separate files."""

    race_id: str = Field(min_length=1)
    driver_id: str = Field(min_length=1)
    sample_index: int = Field(ge=0)
    elapsed_time_s: float = Field(ge=0)
    lap_number: int = Field(ge=1)
    distance_m: float = Field(ge=0)
    speed_kph: float = Field(ge=0)
    throttle_pct: float = Field(ge=0, le=100)
    brake_pct: float = Field(ge=0, le=100)
    steering_input: float | None = None
    gear: int | None = Field(default=None, ge=0)
    rpm: float = Field(ge=0)
    x_m: float | None = None
    y_m: float | None = None
    z_m: float | None = None
    yaw_rad: float | None = None
    lateral_g: float | None = None
    longitudinal_g: float | None = None
    vertical_g: float | None = None
    energy_store_mj: float | None = Field(default=None, ge=0, le=4.0)
    ers_deploy_kw: float | None = Field(default=None, ge=0, le=350.0)
    ers_harvest_kw: float | None = Field(default=None, ge=0, le=350.0)
    tyre_inner_temp_c: float | None = None
    tyre_middle_temp_c: float | None = None
    tyre_outer_temp_c: float | None = None
    tyre_carcass_temp_c: float | None = None
    tyre_pressure_bar: float | None = Field(default=None, gt=0)
    tyre_wear_fraction: float | None = Field(default=None, ge=0, le=1)


class WorldGGVExport(StrictWorldModel):
    schema_version: Literal["1.0"]
    origin: Literal["world"] = "world"
    world_commit: str = Field(min_length=7)
    car_config_hash: str = Field(min_length=8)
    rule_config_hash: str = Field(min_length=8)
    track_id: str = Field(min_length=1)
    speed_mps: list[float]
    lateral_fraction: list[float]
    lateral_max_mps2: list[float]
    drive_ax_mps2: list[list[float]]
    brake_ax_mps2: list[list[float]]

    @model_validator(mode="after")
    def check_shapes_and_values(self) -> WorldGGVExport:
        # Reuse the same contract checks the Lab uses after parsing.
        GGVEnvelope(
            speed_mps=self.speed_mps,
            lateral_fraction=self.lateral_fraction,
            lateral_max_mps2=self.lateral_max_mps2,
            drive_ax_mps2=self.drive_ax_mps2,
            brake_ax_mps2=self.brake_ax_mps2,
            source="world-export",
            world_commit=self.world_commit,
        )
        return self


class WorldRaceExport(StrictWorldModel):
    meta: WorldExportMeta
    laps: list[WorldLapRow] = Field(default_factory=list)
    pits: list[WorldPitRow] = Field(default_factory=list)
    status: list[WorldStatusEvent] = Field(default_factory=list)
    intervals: list[WorldIntervalRow] = Field(default_factory=list)
    grid: list[WorldGridRow] = Field(default_factory=list)
    weather: list[WorldWeatherRow] = Field(default_factory=list)
    traces: list[WorldTraceRow] = Field(default_factory=list)
    ggv: WorldGGVExport | None = None
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def enforce_single_race_and_origin(self) -> WorldRaceExport:
        race_id = self.meta.race_id
        groups = (
            self.laps,
            self.pits,
            self.status,
            self.intervals,
            self.grid,
            self.weather,
            self.traces,
        )
        for rows in groups:
            if any(row.race_id != race_id for row in rows):
                raise ValueError("all exported records must match meta.race_id")

        lap_keys = [(row.driver_id, row.lap_number) for row in self.laps]
        if len(lap_keys) != len(set(lap_keys)):
            raise ValueError("duplicate (driver_id, lap_number) lap records")
        grid_drivers = [row.driver_id for row in self.grid]
        grid_positions = [row.grid_position for row in self.grid]
        if len(grid_drivers) != len(set(grid_drivers)) or len(grid_positions) != len(
            set(grid_positions)
        ):
            raise ValueError("grid drivers and positions must be unique")
        trace_keys = [(row.driver_id, row.sample_index) for row in self.traces]
        if len(trace_keys) != len(set(trace_keys)):
            raise ValueError("trace sample indices must be unique per driver")
        for driver in {row.driver_id for row in self.traces}:
            driver_rows = [row for row in self.traces if row.driver_id == driver]
            if any(
                driver_rows[i + 1].elapsed_time_s <= driver_rows[i].elapsed_time_s
                for i in range(len(driver_rows) - 1)
            ):
                raise ValueError("trace time must increase strictly for each driver")
        if self.ggv is not None:
            if self.ggv.world_commit != self.meta.world_commit:
                raise ValueError("GGV and race exports must come from the same World commit")
            if self.ggv.car_config_hash != self.meta.car_config_hash:
                raise ValueError("GGV and race exports must use the same car configuration")
            if self.ggv.rule_config_hash != self.meta.rule_config_hash:
                raise ValueError("GGV and race exports must use the same rule configuration")
            if self.ggv.track_id != self.meta.track_id:
                raise ValueError("GGV and race exports must use the same track")
        return self


def parse_world_export(payload: dict[str, Any]) -> WorldRaceExport:
    """Validate exported World data before any Lab fitting or search."""
    return WorldRaceExport.model_validate(payload)
