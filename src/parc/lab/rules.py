"""Dated 2026 power-unit rule functions. Values live in config/rules/2026/fia-section-c-issue-21.yaml."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class ERSCurve:
    max_power_kw: float
    normal_full_until_kph: float
    normal_first_end_kph: float
    normal_first_intercept_kw: float
    normal_first_slope: float
    normal_second_end_kph: float
    normal_second_intercept_kw: float
    normal_second_slope: float
    overtake_full_until_kph: float
    overtake_end_kph: float
    overtake_intercept_kw: float
    overtake_slope: float
    restricted_sector_cap_kw: float
    restricted_sector_apply_below_kph: float


@dataclass(frozen=True)
class EnergyRules:
    usable_window_mj: float
    recharge_per_lap_mj: float
    reduced_recharge_per_lap_mj: float | None


@dataclass(frozen=True)
class FuelFlowRules:
    maximum_mj_per_hour: float
    maximum_per_cylinder_mj_per_hour: float
    rpm_threshold: float
    rpm_intercept_mj_per_hour: float
    rpm_slope_mj_per_hour_per_rpm: float
    partial_load_threshold_kw: float
    partial_load_floor_mj_per_hour: float
    partial_load_intercept_mj_per_hour: float
    partial_load_slope_mj_per_hour_per_kw: float


@dataclass(frozen=True)
class RuleSet:
    ers: ERSCurve
    energy: EnergyRules
    fuel_flow: FuelFlowRules

    @classmethod
    def from_yaml(cls, path: str | Path) -> RuleSet:
        raw: dict[str, Any] = yaml.safe_load(Path(path).read_text())
        e = raw["ers_k"]
        n = e["normal"]
        o = e["overtake"]
        r = e["restricted_race_sector"]
        store = raw["energy_store"]
        fuel = raw["fuel_flow"]
        return cls(
            ers=ERSCurve(
                max_power_kw=float(e["max_power_kw"]),
                normal_full_until_kph=float(n["full_power_until_kph"]),
                normal_first_end_kph=float(n["first_taper_end_kph"]),
                normal_first_intercept_kw=float(n["first_intercept_kw"]),
                normal_first_slope=float(n["first_slope_kw_per_kph"]),
                normal_second_end_kph=float(n["second_taper_end_kph"]),
                normal_second_intercept_kw=float(n["second_intercept_kw"]),
                normal_second_slope=float(n["second_slope_kw_per_kph"]),
                overtake_full_until_kph=float(o["full_power_until_kph"]),
                overtake_end_kph=float(o["taper_end_kph"]),
                overtake_intercept_kw=float(o["intercept_kw"]),
                overtake_slope=float(o["slope_kw_per_kph"]),
                restricted_sector_cap_kw=float(r["cap_kw"]),
                restricted_sector_apply_below_kph=float(r["apply_below_kph"]),
            ),
            energy=EnergyRules(
                usable_window_mj=float(store["usable_window_mj"]),
                recharge_per_lap_mj=float(store["recharge_per_lap_mj"]),
                reduced_recharge_per_lap_mj=(
                    None
                    if store.get("reduced_recharge_per_lap_mj") is None
                    else float(store["reduced_recharge_per_lap_mj"])
                ),
            ),
            fuel_flow=FuelFlowRules(
                maximum_mj_per_hour=float(fuel["max_mj_per_hour"]),
                maximum_per_cylinder_mj_per_hour=float(fuel["max_per_cylinder_mj_per_hour"]),
                rpm_threshold=float(fuel["rpm_threshold"]),
                rpm_intercept_mj_per_hour=float(fuel["rpm_intercept_mj_per_hour"]),
                rpm_slope_mj_per_hour_per_rpm=float(fuel["rpm_slope_mj_per_hour_per_rpm"]),
                partial_load_threshold_kw=float(fuel["partial_load_threshold_kw"]),
                partial_load_floor_mj_per_hour=float(fuel["partial_load_floor_mj_per_hour"]),
                partial_load_intercept_mj_per_hour=float(
                    fuel["partial_load_intercept_mj_per_hour"]
                ),
                partial_load_slope_mj_per_hour_per_kw=float(
                    fuel["partial_load_slope_mj_per_hour_per_kw"]
                ),
            ),
        )

    @classmethod
    def from_bundle(
        cls,
        path: str | Path,
        *,
        on: date,
        event: str | None = None,
        events_dir: str | Path | None = None,
        allow_open: bool = False,
        assumptions_path: str | Path | None = None,
        uses_assumptions: Iterable[str] | None = None,
    ) -> BundleRuleSet:
        """Rules from the dated rules bundle (W2). Refuses OPEN values unless allow_open (then not rule-correct).

        The owner's assumptions file is read from assumptions_path, or from assumptions.yaml beside the bundle if
        that exists, and its values are exposed as `owner_assumptions`. Everything in it is ASSUMED, but an
        assumption makes the result not rule-correct only when the run uses it: `uses_assumptions` names the ids
        the run consumes (default none). Naming an id the file does not hold is an error."""
        from parc.lab.rules_bundle import build_rule_set

        return build_rule_set(
            path,
            on=on,
            event=event,
            allow_open=allow_open,
            events_dir=None if events_dir is None else Path(events_dir),
            assumptions_path=None if assumptions_path is None else Path(assumptions_path),
            uses_assumptions=None if uses_assumptions is None else tuple(uses_assumptions),
        )

    def for_event(self, *, reduced_recharge_applies: bool = False) -> RuleSet:
        """Return an event-specific rule set when the dated event pack says 7 MJ applies.

        The default remains 8.5 MJ. This method never guesses which event is eligible.
        """
        if not reduced_recharge_applies:
            return self
        reduced = self.energy.reduced_recharge_per_lap_mj
        if reduced is None:
            raise ValueError("reduced event recharge is not configured in this rule pack")
        return replace(self, energy=replace(self.energy, recharge_per_lap_mj=reduced))


@dataclass(frozen=True)
class DryTyreRules:
    maximum_dry_sets: int
    require_two_dry_compounds: bool
    status: str


def load_dry_tyre_rules(path: str | Path) -> DryTyreRules:
    raw: dict[str, Any] = yaml.safe_load(Path(path).read_text())
    tyres = raw["dry_tyres"]
    return DryTyreRules(
        maximum_dry_sets=int(tyres["maximum_dry_sets"]),
        require_two_dry_compounds=bool(tyres["require_two_dry_compounds"]),
        status=str(raw["status"]),
    )


def _normal_ers_cap(speed_kph: float, curve: ERSCurve) -> float:
    if speed_kph < curve.normal_full_until_kph:
        return curve.max_power_kw
    if speed_kph < curve.normal_first_end_kph:
        return curve.normal_first_intercept_kw + curve.normal_first_slope * speed_kph
    if speed_kph < curve.normal_second_end_kph:
        return curve.normal_second_intercept_kw + curve.normal_second_slope * speed_kph
    return 0.0


def ers_k_cap_kw(
    speed_kph: float,
    *,
    overtake: bool = False,
    restricted_race_sector: bool = False,
    rules: RuleSet,
) -> float:
    """Return the maximum permitted MGU-K deployment power at this speed.

    C5.2.8(iii) restricted sectors use 250 kW below the configured speed
    threshold and the normal speed taper above it, even when Overtake is active.
    The returned value is a ceiling, not a command to deploy at that power.
    """
    if not math.isfinite(speed_kph) or speed_kph < 0:
        raise ValueError("speed_kph must be finite and non-negative")
    curve = rules.ers

    if overtake:
        if speed_kph < curve.overtake_full_until_kph:
            cap = curve.max_power_kw
        elif speed_kph < curve.overtake_end_kph:
            cap = curve.overtake_intercept_kw + curve.overtake_slope * speed_kph
        else:
            cap = 0.0
    else:
        cap = _normal_ers_cap(speed_kph, curve)

    # A rule set whose event has no restricted sectors never applies the restricted-sector cap
    if restricted_race_sector and getattr(rules, "restricted_sector_cap_applies", True):
        restricted_cap = (
            curve.restricted_sector_cap_kw
            if speed_kph < curve.restricted_sector_apply_below_kph
            else _normal_ers_cap(speed_kph, curve)
        )
        cap = min(cap, restricted_cap)
    return max(0.0, min(curve.max_power_kw, cap))


def fuel_flow_cap_mj_per_hour(
    rpm: float,
    engine_power_kw: float,
    *,
    cylinders: int,
    rules: RuleSet,
) -> float:
    """Return the C5.2.3–C5.2.5 fuel-energy-flow ceiling in MJ/h.

    Conversion to kg/s requires a fuel lower heating value, which is not
    invented here. Every constant is read from the dated rule pack.
    """
    if not math.isfinite(rpm) or not math.isfinite(engine_power_kw):
        raise ValueError("rpm and engine_power_kw must be finite")
    if rpm < 0 or cylinders <= 0:
        raise ValueError("rpm must be non-negative and cylinders positive")
    cfg = rules.fuel_flow
    caps = [cfg.maximum_mj_per_hour, cfg.maximum_per_cylinder_mj_per_hour * cylinders]
    if rpm < cfg.rpm_threshold:
        caps.append(cfg.rpm_slope_mj_per_hour_per_rpm * rpm + cfg.rpm_intercept_mj_per_hour)
    if engine_power_kw <= cfg.partial_load_threshold_kw:
        caps.append(cfg.partial_load_floor_mj_per_hour)
    else:
        caps.append(
            cfg.partial_load_slope_mj_per_hour_per_kw * engine_power_kw
            + cfg.partial_load_intercept_mj_per_hour
        )
    return max(0.0, min(caps))


class OpenRuleError(ValueError):
    """A rule the run needs is OPEN (or has no entry in force); `rule_ids` names them."""

    def __init__(self, rule_ids: list[str], message: str):
        super().__init__(message)
        self.rule_ids = tuple(rule_ids)


@dataclass(frozen=True)
class BundleRuleSet(RuleSet):
    """A RuleSet read from the rules bundle, with how far it can be trusted as rule-correct."""

    rule_correct: bool = True
    open_rule_ids: tuple[str, ...] = ()
    assumed_rule_ids: tuple[str, ...] = ()
    provenance: dict[str, tuple[str, str]] = field(default_factory=dict, compare=False)
    # The owner's ASSUMED values (config/rules/2026/assumptions.yaml), by rule id: value, article, reason, who and when.
    owner_assumptions: dict[str, dict[str, Any]] = field(default_factory=dict, compare=False)
    # The event's restricted sectors: None = the event does not say (the bundle's cap applies), () = none, so no
    # restricted-sector cap applies at this event (C5.2.8(iii) is for specified sectors only).
    restricted_sectors: tuple[str, ...] | None = field(default=None, compare=False)
    restricted_sector_cap_applies: bool = field(default=True, compare=False)
    # The event's Overtake detection gap in seconds (B7.2.1b.vii); None if no event value is in force.
    overtake_detection_gap_s: float | None = field(default=None, compare=False)


@dataclass(frozen=True)
class BundleDryTyreRules(DryTyreRules):
    rule_correct: bool = True
    open_rule_ids: tuple[str, ...] = ()
    assumed_rule_ids: tuple[str, ...] = ()
    provenance: dict[str, tuple[str, str]] = field(default_factory=dict, compare=False)


def load_dry_tyre_rules_from_bundle(
    path: str | Path,
    *,
    on: date,
    event: str | None = None,
    events_dir: str | Path | None = None,
    allow_open: bool = False,
    competition_format: str = "standard",
) -> BundleDryTyreRules:
    """Dry-tyre limits from the rules bundle (W2). Refuses OPEN values unless allow_open."""
    from parc.lab.rules_bundle import build_dry_tyre_rules

    return build_dry_tyre_rules(
        path,
        on=on,
        event=event,
        allow_open=allow_open,
        competition_format=competition_format,
        events_dir=None if events_dir is None else Path(events_dir),
    )
