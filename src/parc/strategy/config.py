"""Strategy settings (`config/strategy.yaml`) and the legal-strategy rule shape.

`StrategyConfig` holds every value the baseline backend uses; no race-specific constant lives in
code. `RuleConfig` is the shape of one event's tyre and stop rules: A3's `load_rule_config` fills
it from `config/events/` rule files later; until then `default_rule_config(season)` gives the
season default from `config/strategy.yaml` (at least two distinct dry compounds), `ASSUMED`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from parc.features import LongRunParams

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "strategy.yaml"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Era(_Frozen):
    name: str
    seasons: list[int] = Field(min_length=1)


class Compounds(_Frozen):
    dry: list[str] = Field(min_length=2)
    reference: str

    @model_validator(mode="after")
    def _reference_is_dry(self) -> Compounds:
        if self.reference not in self.dry:
            raise ValueError(f"reference compound {self.reference!r} is not a dry compound")
        if len(set(self.dry)) != len(self.dry):
            raise ValueError("dry compounds are listed once each")
        return self


class Fuel(_Frozen):
    f_prior_s_per_lap: float
    sensitivity_range_s_per_lap: tuple[float, float]

    @model_validator(mode="after")
    def _range_holds_prior(self) -> Fuel:
        lo, hi = self.sensitivity_range_s_per_lap
        if not lo <= self.f_prior_s_per_lap <= hi:
            raise ValueError("the fuel prior lies inside its sensitivity range")
        return self


class PriorSd(_Frozen):
    tau_k_s_per_lap: float = Field(gt=0)
    tau_f_s_per_lap: float = Field(gt=0)
    tau_delta_o_s: float = Field(gt=0)


class EraPriors(_Frozen):
    wear_s_per_lap: dict[str, float]
    offset_vs_reference_s: dict[str, float]


class PitLoss(_Frozen):
    """Pit loss of a stop (D04). `era_default_s` is the last-resort value; `default_half_width_s`
    is the half-width of its uniform range; a value from this race or earlier races at the circuit
    gets `max(sqrt(3) * sd of the observed losses, min_half_width_s)`. `t_seg_s` is the green time
    over the stretch the pit lane bypasses (0 switches the neutralisation discount off).
    `reference_window_laps`: laps either side of a stop whose clean laps give the driver's
    reference lap time in the stop-loss estimate (D64). `min_green_stops`: the least number of
    this race's green stops visible at the cut for them to be the source; with fewer, earlier
    races at the circuit, else the default (D64 addendum)."""

    era_default_s: float = Field(gt=0)
    default_half_width_s: float = Field(gt=0)
    min_half_width_s: float = Field(gt=0)
    t_seg_s: float = Field(ge=0)
    reference_window_laps: int = Field(ge=1)
    min_green_stops: int = Field(ge=1)


class TyreAge(_Frozen):
    """Age conventions (3.1, D03). `first_lap_age`: age of the first lap on a fresh set, in the
    data's own convention. `gamma`: converts a used set's earlier laps to race green-lap
    equivalents."""

    first_lap_age: float = Field(ge=0)
    gamma: float = Field(ge=0)


class FitCfg(_Frozen):
    """Settings of the cut-safe model fit (`parc.strategy.fitting`)."""

    tau_b_s: float = Field(gt=0)  # weak prior sd of a driver base around the field's median lap
    default_noise_sd_s: float = Field(gt=0)  # lap-time noise sd until the residuals give one
    min_noise_sd_s: float = Field(gt=0)  # floor of the fitted noise sd
    sigma_iterations: int = Field(ge=1)  # fixed-point passes between the noise sd and the ridge
    age_scale_laps: float = Field(gt=0)  # tyre-age and fuel columns are divided by this (3.1)
    prior_dominant_threshold: float = Field(gt=0, lt=1)  # D01: H diagonal or H[k_c, f] above this
    residual_cut_mads: float = Field(gt=0)  # D02 sensitivity check: residual cut in MADs
    gap_threshold_s: float = Field(gt=0)  # D02 clean-lap traffic gap
    rival_max_laps_down: int = Field(ge=0)  # a car this many laps behind the cut lap still runs
    pace_window_laps: int = Field(ge=1)  # laps behind a car's pace estimate for hidden laps


class Neutralisation(_Frozen):
    sc_lap_factor: float = Field(gt=1)
    vsc_lap_factor: float = Field(gt=1)
    sc_default_duration_laps: int = Field(ge=1)
    vsc_default_duration_laps: int = Field(ge=1)
    omega_sc: float = Field(ge=0, le=1)  # D03: tyre-age weight of an SC lap
    omega_vsc: float = Field(ge=0, le=1)
    phi_sc: float = Field(ge=0, le=1)  # D03: fuel weight of an SC lap
    phi_vsc: float = Field(ge=0, le=1)


class DirtyAir(_Frozen):
    gap_s: float = Field(gt=0)
    penalty_s_per_lap: float = Field(ge=0)


class HazardPhase(_Frozen):
    """One race phase of the beta prior on a neutralisation starting on a lap. `until_fraction`
    None is the lap-1 phase."""

    name: str
    until_fraction: float | None = Field(default=None, gt=0, le=1)
    sc_alpha: float = Field(gt=0)
    sc_beta: float = Field(gt=0)
    vsc_alpha: float = Field(gt=0)
    vsc_beta: float = Field(gt=0)


class ScHazard(_Frozen):
    phases: list[HazardPhase] = Field(min_length=1)

    @model_validator(mode="after")
    def _ordered(self) -> ScHazard:
        bounds = [p.until_fraction for p in self.phases if p.until_fraction is not None]
        if bounds != sorted(bounds) or len(set(bounds)) != len(bounds):
            raise ValueError("hazard phases are in increasing order of race fraction")
        if not bounds or bounds[-1] != 1.0:
            raise ValueError("the last hazard phase ends at the full race distance (1.0)")
        return self


class VerdictCfg(_Frozen):
    regret_thresholds_pts: list[float] = Field(min_length=1)
    default_threshold_pts: float
    poor_probability: float = Field(gt=0, le=1)
    sound_probability: float = Field(ge=0, lt=1)

    @model_validator(mode="after")
    def _sane(self) -> VerdictCfg:
        if self.default_threshold_pts not in self.regret_thresholds_pts:
            raise ValueError("the default threshold is one of the reported thresholds")
        if self.sound_probability >= self.poor_probability:
            raise ValueError("sound_probability is below poor_probability")
        return self


class WhatIfCfg(_Frozen):
    n_runs: int = Field(ge=1)
    seed: int
    ci_level: float = Field(gt=0, lt=1)
    indistinguishable_band_pts: float = Field(ge=0)


class EnumerationCfg(_Frozen):
    budget_s: float = Field(gt=0)
    max_further_stops: int = Field(ge=0)


class SeasonDefaultRules(_Frozen):
    min_distinct_dry_compounds: int = Field(ge=0)
    source: str


class WeekendParams(_Frozen):
    """Settings of the weekend prior (A2b, `parc.strategy.weekend`). Every tunable is `ASSUMED`.

    `long_runs` are the thresholds of `parc.features.long_run_laps` (they equal params.yaml's
    `long_runs`, and a test checks it). `min_runs_per_compound`: the fewest long runs a compound
    needs before the weekend gives it a prior. `other_practice_sd_mult`: the uncertainty of a
    practice session that is not the one with the most long runs, as a multiple of the best one's
    (the sprint and that session count most). `transfer_sd_mult`: widening of every estimate for
    the move from practice to the race. `cross_session_offset_sd_s`: extra sd on a compound gap
    whose two runs are in different sessions (track evolution). `min_wear_sd_s_per_lap` and
    `min_offset_sd_s`: floors of the prior sds. `wear_floor_s_per_lap`: the lowest wear rate the
    weekend may give. `drive_through_max_s`: a practice pit-in to pit-out under this is a
    drive-through, a cross-check on the race's pit-lane time and never a prior.

    `compounds`, `reference` and `fuel_effect_s_per_lap` are copied from `compounds` and `fuel` by
    `StrategyConfig`, so each value has one home. The fuel effect is added back to a long run's
    net in-run slope, because a practice run burns fuel as a race stint does and its fuel load is
    unknown. `fuel_effect_sd_s_per_lap` (copied from `prior_sd.tau_f_s_per_lap`) is that add-back's
    uncertainty, combined in quadrature with the wear slope's. `offset_run_mismatch_sd_s` is the
    `ASSUMED` sd of the fuel or engine-mode difference between a driver's two runs, added in
    quadrature to a compound gap's sd."""

    long_runs: LongRunParams
    min_runs_per_compound: int = Field(ge=1)
    other_practice_sd_mult: float = Field(ge=1)
    transfer_sd_mult: float = Field(ge=1)
    cross_session_offset_sd_s: float = Field(ge=0)
    min_wear_sd_s_per_lap: float = Field(gt=0)
    min_offset_sd_s: float = Field(gt=0)
    offset_run_mismatch_sd_s: float = Field(ge=0)
    wear_floor_s_per_lap: float = Field(ge=0)
    drive_through_max_s: float = Field(gt=0)
    compounds: tuple[str, ...]
    reference: str
    fuel_effect_s_per_lap: float
    fuel_effect_sd_s_per_lap: float = Field(gt=0)


class Caveats(_Frozen):
    simulator: str
    sc_per_lap: str
    inventory: str
    inventory_assumed: str


class Points(_Frozen):
    fastest_lap_point: Literal["ignored"]
    tables: dict[int, list[float]]

    @field_validator("tables")
    @classmethod
    def _tables(cls, v: dict[int, list[float]]) -> dict[int, list[float]]:
        for season, table in v.items():
            if not table:
                raise ValueError(f"points table for {season} is empty")
            if any(b > a for a, b in zip(table, table[1:], strict=False)):
                raise ValueError(f"points table for {season} must not increase down the order")
        return v


class StrategyConfig(_Frozen):
    version: int
    backend: str = "baseline_v1"  # the backend the MCP server builds (A4)
    era: Era
    compounds: Compounds
    fuel: Fuel
    prior_sd: PriorSd
    era_priors: EraPriors
    pit_loss: PitLoss
    tyre_age: TyreAge
    fit: FitCfg
    neutralisation: Neutralisation
    dirty_air: DirtyAir
    sc_hazard: ScHazard
    verdict: VerdictCfg
    what_if: WhatIfCfg
    enumeration: EnumerationCfg
    season_default_rules: SeasonDefaultRules
    weekend_prior: Literal["off", "best_session", "all_sessions"]
    weekend_params: WeekendParams
    caveats: Caveats
    points: Points

    @model_validator(mode="before")
    @classmethod
    def _weekend_params_derived(cls, data: object) -> object:
        """Fill `weekend_params.compounds`, `reference` and `fuel_effect_s_per_lap` from the
        sections that own them (a value written under `weekend_params` is replaced)."""
        if not isinstance(data, dict) or not isinstance(data.get("weekend_params"), dict):
            return data
        comp, fuel = data.get("compounds"), data.get("fuel")
        psd = data.get("prior_sd")
        if not isinstance(comp, dict) or not isinstance(fuel, dict) or not isinstance(psd, dict):
            return data  # the missing section is reported by its own validation
        derived = {
            "compounds": tuple(comp.get("dry", ())),
            "reference": comp.get("reference"),
            "fuel_effect_s_per_lap": fuel.get("f_prior_s_per_lap"),
            "fuel_effect_sd_s_per_lap": psd.get("tau_f_s_per_lap"),
        }
        return {**data, "weekend_params": {**data["weekend_params"], **derived}}

    @field_validator("weekend_prior", mode="before")
    @classmethod
    def _bare_off(cls, v: object) -> object:
        return "off" if v is False else v  # YAML reads a bare `off` as false

    @model_validator(mode="after")
    def _complete(self) -> StrategyConfig:
        missing = [s for s in self.era.seasons if s not in self.points.tables]
        if missing:
            raise ValueError(f"no points table for season(s) {missing}")
        dry = set(self.compounds.dry)
        for name, table in (
            ("wear_s_per_lap", self.era_priors.wear_s_per_lap),
            ("offset_vs_reference_s", self.era_priors.offset_vs_reference_s),
        ):
            if set(table) != dry:
                raise ValueError(f"era_priors.{name} has an entry for each dry compound")
        if self.era_priors.offset_vs_reference_s[self.compounds.reference] != 0:
            raise ValueError("the reference compound's offset is 0")
        return self


def load_strategy_config(path: str | Path | None = None) -> StrategyConfig:
    """Load and validate `config/strategy.yaml` (or `path`). Raises `ValueError` (pydantic's
    `ValidationError`) on a missing season's points table or any other gap."""
    p = Path(path) if path is not None else DEFAULT_PATH
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return StrategyConfig.model_validate(data)


class RuleConfig(_Frozen):
    """One event's legal-strategy rules (D06, D54). `event` None is the season default. A limit
    left None is not applied. `mandatory_stops` is the least number of stops in the race;
    stint limits count laps per set; `min_sets_used` is the least number of sets used in the race.
    `evidence` is `ASSUMED` until a person approves the rule file, then
    `CITED` with its FIA source."""

    season: int
    event: str | None = None
    min_distinct_dry_compounds: int = Field(ge=0)
    mandatory_stops: int | None = Field(default=None, ge=0)
    max_stops: int | None = Field(default=None, ge=0)
    min_stint_laps: int | None = Field(default=None, ge=1)
    max_stint_laps: int | None = Field(default=None, ge=1)
    min_sets_used: int | None = Field(default=None, ge=1)
    evidence: Literal["ASSUMED", "CITED"]
    source: str

    @model_validator(mode="after")
    def _consistent(self) -> RuleConfig:
        if (
            self.min_stint_laps is not None
            and self.max_stint_laps is not None
            and self.min_stint_laps > self.max_stint_laps
        ):
            raise ValueError("min_stint_laps exceeds max_stint_laps")
        if (
            self.mandatory_stops is not None
            and self.max_stops is not None
            and self.mandatory_stops > self.max_stops
        ):
            raise ValueError("mandatory_stops exceeds max_stops")
        if not self.source.strip():
            raise ValueError("a rule names its source")
        return self


def default_rule_config(season: int, cfg: StrategyConfig | None = None) -> RuleConfig:
    """The season default rule (at least two distinct dry compounds), `ASSUMED`. Raises
    `ValueError` for a season outside the era."""
    cfg = cfg if cfg is not None else load_strategy_config()
    if season not in cfg.era.seasons:
        raise ValueError(f"season {season} is outside the era {cfg.era.name}")
    d = cfg.season_default_rules
    return RuleConfig(
        season=season,
        min_distinct_dry_compounds=d.min_distinct_dry_compounds,
        evidence="ASSUMED",
        source=d.source,
    )
