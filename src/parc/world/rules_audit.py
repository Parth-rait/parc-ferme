"""Independent audit of a rules-on World export against the rules bundle (W2 T6).

The World applies its own copy of the rules (rules_compiled.json, read by the TypeScript adapter). This module reads the
same bundle through the Python rule functions (`parc.lab.rules`) and checks what the export recorded, judged on DC-bus
quantities only (C5.2.14: the FIA polices two DC sensors; compliance is never inferred from shaft power or store energy):

* every sample: DC-bus deploy power against the C5.2.7 ceiling and the C5.2.8 cap at the sample speed (the Overtake curve
  while the export says the Overtake mode was active), DC-bus harvest power against the ceiling;
* every lap (between counter resets): the DC-bus recharge counter against C5.2.10 (+ the Overtake extra only where the
  export says it was in force, and no more than the one-sub-step overshoot the World's decision lag allows, reported);
* the store swing against C5.2.9;
* C5.2.12: no MGU-K deployment before the standing start has reached the minimum speed.

DC power above a cap (C5.2.7, C5.2.8) is reported raw and classified: within the owner-declared integration residual
(`power_cap_integration_residual` in the settings, 0.5 percent of the cap, ASSUMED) or a violation; no other check has a
tolerance. A violation is a finding; nothing is adjusted away, and a check the export cannot support is listed under `not_auditable`
rather than passed. The per-sample cap check needs every field update (120 Hz); at a lower trace rate the bus-peak channel
still holds the interval maximum, but the speed at which that peak occurred is not known.
Tolerances come from `config/world/rules_audit.yaml`; the limits come from the bundle and the manifest, never from here.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from parc.lab.rules import RuleSet, ers_k_cap_kw
from parc.lab.rules_bundle import rule_value

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_SETTINGS_PATH = _REPO_ROOT / "config" / "world" / "rules_audit.yaml"
DEFAULT_BUNDLE = _REPO_ROOT / "config" / "rules" / "2026" / "fia-2026-rules-bundle.yaml"
_SETTING_KEYS = {
    "status",
    "power_tolerance_kw",
    "energy_tolerance_mj",
    "power_cap_integration_residual",
}
_RESIDUAL_KEYS = ("label", "fraction", "status", "decided_by", "decided_on", "reason")
_REQUIRED_CHANNELS = (
    "lap_harvest_mj",
    "ers_dc_bus_power_kw",
    "ers_dc_bus_peak_deploy_kw",
    "ers_dc_bus_peak_harvest_kw",
    "ers_overtake_mode_active",
)


@dataclass(frozen=True)
class AuditSettings:
    power_tolerance_kw: float
    energy_tolerance_mj: float
    status: str
    integration_residual_fraction: float
    integration_residual: Mapping[str, Any]


def load_settings(path: Path | None = None) -> AuditSettings:
    source = Path(path) if path is not None else DEFAULT_SETTINGS_PATH
    raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError(f"{source}: expected a mapping")
    unknown = sorted(set(raw) - _SETTING_KEYS)
    if unknown:
        raise ValueError(f"{source}: unknown setting(s) {unknown}")
    status = raw.get("status")
    if not isinstance(status, str) or not status.strip():
        raise ValueError(f"{source}: a status line saying what kind of value these are is required")
    out: dict[str, float] = {}
    for key in ("power_tolerance_kw", "energy_tolerance_mj"):
        v = raw.get(key)
        if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
            raise ValueError(f"{source}: {key} must be a positive finite number")
        out[key] = float(v)
    residual = raw.get("power_cap_integration_residual")
    if not isinstance(residual, Mapping):
        raise ValueError(f"{source}: power_cap_integration_residual is required")
    for key in _RESIDUAL_KEYS:
        if residual.get(key) in (None, ""):
            raise ValueError(f"{source}: power_cap_integration_residual.{key} is required")
    extra = sorted(set(residual) - set(_RESIDUAL_KEYS))
    if extra:
        raise ValueError(f"{source}: unknown power_cap_integration_residual key(s) {extra}")
    frac = residual["fraction"]
    if type(frac) not in (int, float) or not math.isfinite(frac) or not 0 < frac < 0.05:
        raise ValueError(f"{source}: power_cap_integration_residual.fraction must be in (0, 0.05)")
    if residual["status"] != "ASSUMED":
        raise ValueError(f"{source}: power_cap_integration_residual.status must be ASSUMED")
    return AuditSettings(
        out["power_tolerance_kw"],
        out["energy_tolerance_mj"],
        status,
        float(frac),
        dict(residual),
    )


POWER_CAP_CODES = ("dc_ceiling_exceeded", "dc_cap_exceeded")


@dataclass(frozen=True)
class AuditFinding:
    code: str
    severity: str  # violation | within_integration_residual | ambiguous | info
    driver: str
    row: int
    message: str


@dataclass
class DriverAudit:
    samples: int = 0
    max_bus_deploy_kw: float = 0.0
    max_bus_harvest_kw: float = 0.0
    max_recharge_mj: float = 0.0
    min_cap_margin_kw: float | None = (
        None  # smallest (most permissive cap - peak) over the audited samples
    )
    store_swing_mj: float = 0.0
    first_sample_at_min_speed: int | None = None
    laps: list[dict[str, float]] = field(default_factory=list)


@dataclass
class AuditReport:
    settings: AuditSettings
    drivers: dict[str, DriverAudit] = field(default_factory=dict)
    findings: list[AuditFinding] = field(default_factory=list)
    not_auditable: list[str] = field(default_factory=list)
    rules_used: dict[str, float | str] = field(default_factory=dict)

    def violations(self) -> list[AuditFinding]:
        return [f for f in self.findings if f.severity == "violation"]

    def raw_overshoots(self) -> list[AuditFinding]:
        """Every DC power above its cap, whatever its classification (C5.2.7 and C5.2.8)."""
        return [f for f in self.findings if f.code in POWER_CAP_CODES and f.severity != "ambiguous"]

    def within_residual(self) -> list[AuditFinding]:
        return [f for f in self.findings if f.severity == "within_integration_residual"]

    def overshoot_counts(self) -> dict[str, int]:
        raw = self.raw_overshoots()
        return {
            "raw": len(raw),
            "within_integration_residual": sum(
                f.severity == "within_integration_residual" for f in raw
            ),
            "violation": sum(f.severity == "violation" for f in raw),
        }


def audit_rules(
    manifest: Mapping[str, Any],
    traces: Iterable[Mapping[str, Any]],
    settings: AuditSettings,
    *,
    bundle_path: str | Path | None = None,
    events_dir: Path | None = None,
) -> AuditReport:
    """Audit every driver of a rules-on export. `manifest` and `traces` are as parc.world.energy_reconcile takes them."""
    try:
        wp = manifest["replay"]["world_parameters"]
        steps_per_sample = int(manifest["replay"]["trace"]["steps_per_sample"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "manifest has no replay.world_parameters or replay.trace.steps_per_sample"
        ) from exc
    point = wp.get("energy_counting_point")
    if point is None:
        raise ValueError("manifest world_parameters.energy_counting_point is missing")
    if point != "dc_bus":
        raise ValueError(
            f"the rules audit judges DC-bus quantities (C5.2.14) and needs energy_counting_point 'dc_bus', not {point!r}"
        )
    for key in ("rules_rules_on", "rules_event_id", "force_loop_substep_s"):
        if key not in wp:
            raise ValueError(f"manifest world_parameters.{key} is missing")
    bundle = Path(bundle_path) if bundle_path is not None else DEFAULT_BUNDLE
    on = date.fromisoformat(str(wp["rules_rules_on"]))
    event = str(wp["rules_event_id"])
    rules = RuleSet.from_bundle(bundle, on=on, event=event, events_dir=events_dir)
    min_value, _ = rule_value(
        bundle, "MGUK_MIN_SPEED_START", on=on, event=event, events_dir=events_dir
    )
    extra_value, _ = rule_value(
        bundle, "RECHARGE_EXTRA_0_5MJ", on=on, event=event, events_dir=events_dir
    )
    min_speed_kph = float(min_value["mgu_k_min_speed_standing_start"]["value"])
    extra_rule_mj = float(extra_value["additional_recharge_per_lap"]["value"])
    ceiling = rules.ers.max_power_kw
    base_recharge = rules.energy.recharge_per_lap_mj
    swing = rules.energy.usable_window_mj
    substep_s = float(wp["force_loop_substep_s"])
    report = AuditReport(settings)
    report.rules_used = {
        "dc_ceiling_kw": ceiling,
        "recharge_per_lap_mj": base_recharge,
        "recharge_extra_mj": extra_rule_mj,
        "store_swing_mj": swing,
        "min_speed_standing_start_kph": min_speed_kph,
        "rules_on": on.isoformat(),
        "event": event,
    }
    if steps_per_sample != 1:
        report.not_auditable.append(
            f"per-sample C5.2.8 cap check: the trace is every {steps_per_sample} field updates, so the speed at which a "
            "bus peak occurred inside an interval is not known; ceiling, recharge, store swing and the 50 km/h rule are audited"
        )

    by_driver: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in traces:
        by_driver[r["driver_id"]].append(r)
    for driver in sorted(by_driver):
        rows = sorted(by_driver[driver], key=lambda r: r["sample_index"])
        missing = [c for c in _REQUIRED_CHANNELS if any(c not in r["channels"] for r in rows)]
        if missing:
            raise ValueError(
                f"the export does not declare the channel(s) {', '.join(missing)} the audit needs"
            )
        report.drivers[driver] = _audit_driver(
            driver,
            rows,
            rules,
            settings,
            report,
            steps_per_sample == 1,
            min_speed_kph,
            extra_rule_mj,
            substep_s,
        )
    return report


def _classify(value: float, cap: float, residual: float, row: int) -> tuple[str, int]:
    """Severity of a DC power above its cap: within the declared integration residual of the cap, or a violation."""
    return ("within_integration_residual" if value <= cap * (1.0 + residual) else "violation", row)


def _audit_driver(
    driver: str,
    rows: Sequence[Mapping[str, Any]],
    rules: RuleSet,
    s: AuditSettings,
    report: AuditReport,
    per_sample: bool,
    min_speed_kph: float,
    extra_rule_mj: float,
    substep_s: float,
) -> DriverAudit:
    out = DriverAudit(samples=len(rows))
    ptol, etol = s.power_tolerance_kw, s.energy_tolerance_mj
    resid = s.integration_residual_fraction
    ceiling = rules.ers.max_power_kw  # type: ignore[attr-defined]
    n = len(rows)

    def add(code: str, severity: str, i: int, message: str) -> None:
        if severity == "within_integration_residual":
            message += f"; within the declared integration residual ({resid * 100:g} percent of the cap), not a violation"
        report.findings.append(AuditFinding(code, severity, driver, i, message))

    ch = lambda name: [float(r["channels"][name]) for r in rows]  # noqa: E731
    peak_dep, peak_har, bus_kw, mode = (
        ch("ers_dc_bus_peak_deploy_kw"),
        ch("ers_dc_bus_peak_harvest_kw"),
        ch("ers_dc_bus_power_kw"),
        ch("ers_overtake_mode_active"),
    )
    lap_h = ch("lap_harvest_mj")
    has_extra = all("ers_overtake_extra_mj" in r["channels"] for r in rows)
    extra = ch("ers_overtake_extra_mj") if has_extra else [0.0] * n
    # a car held on the grid creeps backward by micrometres; the caps are defined for speeds from zero
    speed = [max(0.0, float(r["speed_mps"]) * 3.6) for r in rows]
    energy = [float(r["energy_store_mj"]) for r in rows]
    shaft_dep = [float(r.get("ers_deploy_kw") or 0.0) for r in rows]
    idx = [int(r["sample_index"]) for r in rows]
    out.max_bus_deploy_kw, out.max_bus_harvest_kw = max(peak_dep), max(peak_har)

    # C5.2.7 absolute ceiling, both directions, at any trace rate
    for i in range(n):
        for name, value in (
            ("deploy peak", peak_dep[i]),
            ("harvest peak", peak_har[i]),
            ("instantaneous", abs(bus_kw[i])),
        ):
            if value > ceiling + ptol:
                add(
                    "dc_ceiling_exceeded",
                    *_classify(value, ceiling, resid, idx[i]),
                    f"DC-bus {name} {value:.6f} kW above the {ceiling} kW ceiling (C5.2.7)",
                )

    # C5.2.8 caps per sample (every field update only)
    if per_sample:
        margin: float | None = None
        for i in range(n):
            speeds = [speed[i]] if i == 0 else [speed[i - 1], speed[i]]
            overtake = bool(max(mode[i], mode[i - 1] if i else 0.0))
            caps = [ers_k_cap_kw(v, overtake=overtake, rules=rules) for v in speeds]
            lo, hi = min(caps), max(caps)
            for what, value in (("peak", peak_dep[i]), ("instantaneous", max(bus_kw[i], 0.0))):
                if value > hi + ptol:
                    add(
                        "dc_cap_exceeded",
                        *_classify(value, hi, resid, idx[i]),
                        f"DC-bus deploy {what} {value:.6f} kW above the C5.2.8 cap {hi:.6f} kW at {speeds[-1]:.3f} km/h ({'Overtake' if overtake else 'normal'} curve)",
                    )
                elif value > lo + ptol:
                    add(
                        "dc_cap_ambiguous",
                        "ambiguous",
                        idx[i],
                        f"DC-bus deploy {what} {value:.6f} kW lies between the caps {lo:.6f} and {hi:.6f} kW at the two ends of the interval ({speeds[0]:.3f} to {speeds[-1]:.3f} km/h)",
                    )
            m = hi - peak_dep[i]
            margin = m if margin is None else min(margin, m)
        out.min_cap_margin_kw = margin

    # C5.2.12: nothing deployed before the standing start reached the minimum speed
    first = next((i for i in range(n) if speed[i] >= min_speed_kph), None)
    out.first_sample_at_min_speed = None if first is None else idx[first]
    for i in range(first if first is not None else n):
        if shaft_dep[i] > ptol or peak_dep[i] > ptol or bus_kw[i] > ptol:
            add(
                "deploy_below_min_speed",
                "violation",
                idx[i],
                f"MGU-K deployment (shaft {shaft_dep[i]:.6f} kW, bus peak {peak_dep[i]:.6f} kW) at {speed[i]:.3f} km/h before the standing start reached {min_speed_kph} km/h (C5.2.12)",
            )

    # C5.2.9: the store swing
    out.store_swing_mj = max(energy) - min(energy)
    if out.store_swing_mj > rules.energy.usable_window_mj + etol:
        add(
            "store_swing_exceeded",
            "violation",
            idx[energy.index(max(energy))],
            f"store energy swings {out.store_swing_mj:.9f} MJ, above {rules.energy.usable_window_mj} MJ (C5.2.9)",
        )

    # C5.2.10: recharge per lap, between counter resets, counted at the bus
    resets = [i for i in range(1, n) if lap_h[i] < lap_h[i - 1] - etol]
    overshoot = substep_s * max(peak_har) / 1000.0
    base = rules.energy.recharge_per_lap_mj
    edges = [0, *resets, n]
    for a, b_next in zip(edges, edges[1:], strict=False):
        b = b_next - 1
        seg_max = max(lap_h[a : b + 1])
        seg_extra = max(extra[a : b + 1])
        out.max_recharge_mj = max(out.max_recharge_mj, seg_max)
        out.laps.append(
            {
                "first_sample": float(idx[a]),
                "last_sample": float(idx[b]),
                "max_recharge_mj": seg_max,
                "extra_in_force_mj": seg_extra,
            }
        )
        if seg_extra > extra_rule_mj + etol:
            add(
                "extra_exceeds_rule",
                "violation",
                idx[b],
                f"the export says an extra of {seg_extra} MJ was in force, the rule gives {extra_rule_mj} MJ (C5.2.10 iii)",
            )
        if not has_extra:
            if seg_max > base + overshoot + etol:
                add(
                    "recharge_extra_unverifiable",
                    "ambiguous",
                    idx[b],
                    f"lap recharge {seg_max:.6f} MJ is above {base} MJ and the export does not say whether the Overtake extra was in force",
                )
            continue
        allowed = base + seg_extra
        if seg_max > allowed + overshoot + etol:
            add(
                "recharge_exceeded",
                "violation",
                idx[b],
                f"lap recharge {seg_max:.6f} MJ at the DC bus above {allowed} MJ (limit {base} MJ + extra {seg_extra} MJ, C5.2.10)",
            )
        elif seg_max > allowed + etol:
            add(
                "recharge_overshoot_one_substep",
                "info",
                idx[b],
                f"lap recharge {seg_max:.6f} MJ is {seg_max - allowed:.6f} MJ above {allowed} MJ, within one sub-step of the largest bus harvest ({overshoot:.6f} MJ)",
            )
    return out
