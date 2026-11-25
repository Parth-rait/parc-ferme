"""Dated 2026 power-unit rule functions. Values live in config/rules/2026/fia-section-c-issue-21.yaml."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class ERSCurve:
    max_power_kw: float = 350.0
    normal_full_until_kph: float = 290.0
    normal_first_end_kph: float = 340.0
    normal_first_intercept_kw: float = 1800.0
    normal_first_slope: float = -5.0
    normal_second_end_kph: float = 345.0
    normal_second_intercept_kw: float = 6900.0
    normal_second_slope: float = -20.0
    overtake_full_until_kph: float = 337.5
    overtake_end_kph: float = 355.0
    overtake_intercept_kw: float = 7100.0
    overtake_slope: float = -20.0
    restricted_sector_cap_kw: float = 250.0
    restricted_sector_apply_below_kph: float = 310.0


@dataclass(frozen=True)
class EnergyRules:
    usable_window_mj: float = 4.0
    recharge_per_lap_mj: float = 8.5
    reduced_recharge_per_lap_mj: float | None = 7.0


@dataclass(frozen=True)
class FuelFlowRules:
    maximum_mj_per_hour: float = 3000.0
    maximum_per_cylinder_mj_per_hour: float = 550.0
    rpm_threshold: float = 10500.0
    rpm_intercept_mj_per_hour: float = 165.0
    rpm_slope_mj_per_hour_per_rpm: float = 0.27
    partial_load_threshold_kw: float = -50.0
    partial_load_floor_mj_per_hour: float = 380.0
    partial_load_intercept_mj_per_hour: float = 869.0
    partial_load_slope_mj_per_hour_per_kw: float = 9.78


@dataclass(frozen=True)
class RuleSet:
    ers: ERSCurve = ERSCurve()
    energy: EnergyRules = EnergyRules()
    fuel_flow: FuelFlowRules = FuelFlowRules()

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
    rules: RuleSet | None = None,
) -> float:
    """Return the maximum permitted MGU-K deployment power at this speed.

    C5.2.8(iii) restricted sectors use 250 kW below the configured speed
    threshold and the normal speed taper above it, even when Overtake is active.
    The returned value is a ceiling, not a command to deploy at that power.
    """
    if not math.isfinite(speed_kph) or speed_kph < 0:
        raise ValueError("speed_kph must be finite and non-negative")
    curve = (rules or RuleSet()).ers

    if overtake:
        if speed_kph < curve.overtake_full_until_kph:
            cap = curve.max_power_kw
        elif speed_kph < curve.overtake_end_kph:
            cap = curve.overtake_intercept_kw + curve.overtake_slope * speed_kph
        else:
            cap = 0.0
    else:
        cap = _normal_ers_cap(speed_kph, curve)

    if restricted_race_sector:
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
    cylinders: int = 6,
    rules: RuleSet | None = None,
) -> float:
    """Return the C5.2.3–C5.2.5 fuel-energy-flow ceiling in MJ/h.

    Conversion to kg/s requires a fuel lower heating value, which is not
    invented here. Every constant is read from the dated rule pack.
    """
    if not math.isfinite(rpm) or not math.isfinite(engine_power_kw):
        raise ValueError("rpm and engine_power_kw must be finite")
    if rpm < 0 or cylinders <= 0:
        raise ValueError("rpm must be non-negative and cylinders positive")
    cfg = (rules or RuleSet()).fuel_flow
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
