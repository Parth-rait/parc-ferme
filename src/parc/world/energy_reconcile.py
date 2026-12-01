"""Reconcile a World export's energy counters with the store-side ledger (W1 gate item).

The export carries, per driver and sample, the store energy and four counters (MJ): the World's per-lap deploy and
harvest counters (reset at the timing line) and the exporter's session counters (monotonic sums of their increments;
across a line crossing they miss at most one field step). The ledger they must obey is the World's own, store side
(`VehiclePhysics.ts:3420-3439`): deploy draws from the store, harvest adds to it, both counted after the efficiencies.
Two facts shape the checks:

* The harvest counter adds the full amount offered even when the store is full. So between two samples the store
  changes by `harvest - deploy - spill` with `spill >= 0`, and a spill is believable only if the store was at its
  capacity at some point in the interval.
* The session counters, not the lap counters, are differenced between samples, because they stay continuous across a
  line crossing; the crossing interval may then be off by the part of one field step that cannot be observed.

The manifest declares where the counters are counted (`world_parameters.energy_counting_point`): `store` (conventions
0.1: store side, what the original World does) or `dc_bus` (conventions 0.2: the DC bus between the MGU-K and the store,
the rules-on profile). With `store` the store changes by the counter change; with `dc_bus` by the harvest bus energy times
the store efficiency and the deploy bus energy over it. A missing or unknown declaration, or one that disagrees with
`conventions_version`, is refused. In a `dc_bus` run a lap's recharge allowance is raised by the Overtake extra only on
samples where the export's channel `ers_overtake_extra_mj` says the extra was in force.

Residuals are in MJ. Tolerances come from `config/world/energy_reconcile.yaml`; the physical parameters (capacity,
allowances, efficiencies, step sizes) come from the manifest's `world_parameters`. Nothing is defaulted.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_SETTINGS_PATH = _REPO_ROOT / "config" / "world" / "energy_reconcile.yaml"
_SETTING_KEYS = {
    "status",
    "step_residual_tolerance_mj",
    "total_residual_tolerance_mj",
    "crossing_field_steps",
}
_COUNTING_POINTS = {"store": "0.1", "dc_bus": "0.2"}
_BUS_PARAMETERS = {
    "ers_motor_deploy_efficiency_fraction",
    "ers_store_deploy_efficiency_fraction",
    "ers_motor_harvest_efficiency_fraction",
    "ers_store_harvest_efficiency_fraction",
}
_PARAMETERS = {
    "field_update_step_s",
    "ers_deploy_efficiency_fraction",
    "ers_harvest_efficiency_fraction",
    "ers_deploy_allowance_per_lap_mj",
    "ers_harvest_allowance_per_lap_mj",
    "ers_store_capacity_mj",
}
_CHANNELS = ("lap_deploy_mj", "lap_harvest_mj", "session_deploy_mj", "session_harvest_mj")


@dataclass(frozen=True)
class ReconcileSettings:
    step_residual_tolerance_mj: float
    total_residual_tolerance_mj: float
    crossing_field_steps: int
    status: str


def load_settings(path: Path | None = None) -> ReconcileSettings:
    """Read the settings file. A missing, unknown, unlabelled or unusable entry is an error."""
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
    values: dict[str, float] = {}
    for key in ("step_residual_tolerance_mj", "total_residual_tolerance_mj"):
        v = raw.get(key)
        if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
            raise ValueError(f"{source}: {key} must be a positive finite number")
        values[key] = float(v)
    steps = raw.get("crossing_field_steps")
    if type(steps) is not int or steps < 1:
        raise ValueError(f"{source}: crossing_field_steps must be a positive integer")
    return ReconcileSettings(
        values["step_residual_tolerance_mj"],
        values["total_residual_tolerance_mj"],
        steps,
        status,
    )


@dataclass(frozen=True)
class Finding:
    code: str
    driver: str
    row: int  # index of the sample (in sample order) where it was found
    message: str


@dataclass
class DriverResiduals:
    samples: int = 0
    resets_found: int = 0
    # largest unexplained |residual| between consecutive samples, away from a crossing (MJ)
    step_max_abs_mj: float = 0.0
    # the same at the crossing intervals, with the bound from one unobservable field step
    crossing_max_abs_mj: float = 0.0
    crossing_bound_mj: float = 0.0
    # per counter-lap closure (E change vs lap-counter changes, spill added back), worst lap
    lap_max_abs_mj: float = 0.0
    laps: list[dict[str, float]] = field(default_factory=list)
    # whole race closure on the session counters, and what it may be
    race_abs_mj: float = 0.0
    race_allowed_mj: float = 0.0
    spilled_mj: float = 0.0
    crossing_spilled_mj: float = 0.0  # the part of spilled_mj estimated at line crossings
    spill_max_step_mj: float = 0.0
    max_lap_deploy_mj: float = 0.0
    max_lap_harvest_mj: float = 0.0
    deploy_power_integral_over_session: float | None = None
    harvest_power_integral_over_session: float | None = None


@dataclass
class ReconcileReport:
    settings: ReconcileSettings
    counting_point: str = ""
    drivers: dict[str, DriverResiduals] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    def maxima(self) -> dict[str, float]:
        d = self.drivers.values()
        return {
            "per_step_mj": max((r.step_max_abs_mj for r in d), default=0.0),
            "per_lap_mj": max((r.lap_max_abs_mj for r in d), default=0.0),
            "per_race_mj": max((r.race_abs_mj for r in d), default=0.0),
            "crossing_mj": max((r.crossing_max_abs_mj for r in d), default=0.0),
        }


def _parameters(manifest: Mapping[str, Any]) -> tuple[dict[str, float], str]:
    try:
        params = manifest["replay"]["world_parameters"]
    except (KeyError, TypeError) as exc:
        raise ValueError("manifest has no replay.world_parameters") from exc
    point = params.get("energy_counting_point") if isinstance(params, Mapping) else None
    if point not in _COUNTING_POINTS:
        raise ValueError(
            f"manifest world_parameters.energy_counting_point is {point!r}; it must be one of "
            f"{sorted(_COUNTING_POINTS)}"
        )
    version = manifest.get("conventions_version")
    if version is not None and version != _COUNTING_POINTS[point]:
        raise ValueError(
            f"conventions_version {version!r} does not match energy_counting_point {point!r} "
            f"(conventions {_COUNTING_POINTS[point]})"
        )
    out: dict[str, float] = {}
    for name in sorted(_PARAMETERS | (_BUS_PARAMETERS if point == "dc_bus" else set())):
        v = params.get(name) if isinstance(params, Mapping) else None
        if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
            raise ValueError(
                f"manifest world_parameters.{name} is missing or not a positive number"
            )
        out[name] = float(v)
    return out, point


def reconcile_energy(
    manifest: Mapping[str, Any], traces: Iterable[Mapping[str, Any]], settings: ReconcileSettings
) -> ReconcileReport:
    """Check every driver's energy channels. Rows are contract trace rows (channels nested under `channels`)."""
    p, point = _parameters(manifest)
    by_driver: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in traces:
        by_driver[row["driver_id"]].append(row)
    report = ReconcileReport(settings, counting_point=point)
    for driver in sorted(by_driver):
        rows = sorted(by_driver[driver], key=lambda r: r["sample_index"])
        report.drivers[driver] = _driver(driver, rows, p, point, settings, report.findings)
    return report


def _driver(
    driver: str,
    rows: Sequence[Mapping[str, Any]],
    p: Mapping[str, float],
    point: str,
    s: ReconcileSettings,
    findings: list[Finding],
) -> DriverResiduals:
    tol = s.step_residual_tolerance_mj
    out = DriverResiduals(samples=len(rows))

    def add(code: str, i: int, message: str) -> None:
        findings.append(Finding(code, driver, i, message))

    n = len(rows)
    if n < 2:
        add("too_few_samples", 0, f"{n} sample(s)")
        return out
    E = [float(r["energy_store_mj"]) for r in rows]
    ch = {c: [float(r["channels"][c]) for r in rows] for c in _CHANNELS}
    D, H, SD, SH = (
        ch["lap_deploy_mj"],
        ch["lap_harvest_mj"],
        ch["session_deploy_mj"],
        ch["session_harvest_mj"],
    )
    lap = [int(r["lap_number"]) for r in rows]
    t = [float(r["elapsed_time_s"]) for r in rows]
    cap, allow_d, allow_h = (
        p["ers_store_capacity_mj"],
        p["ers_deploy_allowance_per_lap_mj"],
        p["ers_harvest_allowance_per_lap_mj"],
    )
    field_step = p["field_update_step_s"]
    # How a counter change maps to a store change: harvest_to_store x harvest counter change, deploy_to_store x deploy
    # counter change; and how a shaft power maps to a counter change (for the one-step slack and the power cross-check)
    if point == "dc_bus":
        harvest_to_store = p["ers_store_harvest_efficiency_fraction"]
        deploy_to_store = 1.0 / p["ers_store_deploy_efficiency_fraction"]
        deploy_per_shaft = 1.0 / p["ers_motor_deploy_efficiency_fraction"]
        harvest_per_shaft = p["ers_motor_harvest_efficiency_fraction"]
    else:
        harvest_to_store = deploy_to_store = 1.0
        deploy_per_shaft = 1.0 / p["ers_deploy_efficiency_fraction"]
        harvest_per_shaft = p["ers_harvest_efficiency_fraction"]
    hf, df = harvest_to_store, deploy_to_store
    extra = (
        [float(r["channels"].get("ers_overtake_extra_mj") or 0.0) for r in rows]
        if point == "dc_bus"
        else [0.0] * n
    )

    for i, e in enumerate(E):
        if not (-tol <= e <= cap + tol):
            add("store_outside_window", i, f"store {e} MJ outside [0, {cap}]")
    for name, series in ch.items():
        low = min(series)
        if low < -tol:
            add("counter_negative", series.index(low), f"{name} reaches {low}")

    # --- line crossings: where the per-lap counters fall, against where the lap number changes
    resets = [i for i in range(1, n) if D[i] < D[i - 1] - tol or H[i] < H[i - 1] - tol]
    changes = [i for i in range(1, n) if lap[i] != lap[i - 1]]
    # The car's centre crosses the timing line once, a few metres after lights out, before the race clock's lap 1
    # (which starts on the grid, behind the line) is over: the World resets its counters there too
    dist = [r.get("distance_m") for r in rows]
    if dist[0] is not None and float(dist[0]) < 0:
        start_cross = next(
            (i for i in range(1, n) if dist[i] is not None and float(dist[i]) >= 0), None
        )
        if start_cross is not None:
            changes = sorted({*changes, start_cross})
    out.resets_found = len(resets)
    interval = sorted(t[i] - t[i - 1] for i in range(1, n))[(n - 1) // 2]
    lag = (
        max(1, math.ceil(s.crossing_field_steps * field_step / interval - 1e-9))
        if interval > 0
        else 1
    )
    for j in changes:
        # a reset is invisible when both counters were still zero just before the change (no deployment or harvest yet)
        if D[j - 1] <= tol and H[j - 1] <= tol:
            continue
        if not any(abs(i - j) <= lag for i in resets):
            add(
                "reset_missing",
                j,
                f"lap number changes at sample {j} with no counter reset within {lag} sample(s)",
            )
    for i in resets:
        if not any(abs(i - j) <= lag for j in changes):
            add(
                "reset_misplaced",
                i,
                f"counter reset at sample {i} with no lap-number change within {lag} sample(s)",
            )
    crossing = set(resets)

    # --- one sample's worth, from the data, and the unobservable part of one field step at a crossing
    inc_d = max((D[i] - D[i - 1] for i in range(1, n) if i not in crossing), default=0.0)
    inc_h = max((H[i] - H[i - 1] for i in range(1, n) if i not in crossing), default=0.0)
    dep_kw = [r.get("ers_deploy_kw") for r in rows]
    har_kw = [r.get("ers_harvest_kw") for r in rows]
    eta_d, eta_h = p["ers_deploy_efficiency_fraction"], p["ers_harvest_efficiency_fraction"]
    if all(v is not None for v in dep_kw) and all(v is not None for v in har_kw):
        slack_d = field_step * max(float(v) for v in dep_kw) / eta_d / 1000.0
        slack_h = field_step * max(float(v) for v in har_kw) * eta_h / 1000.0
    else:  # no power channel: the largest increment rate seen, over one field step
        slack_d, slack_h = inc_d * field_step / interval, inc_h * field_step / interval
    slack = s.crossing_field_steps * max(slack_d, slack_h)
    out.crossing_bound_mj = slack
    # the same unobservable step in counter terms (bus or store energy), for what a counter can hold just after a reset
    if all(v is not None for v in dep_kw) and all(v is not None for v in har_kw):
        slack_counter = s.crossing_field_steps * max(
            field_step * max(float(v) for v in dep_kw) * deploy_per_shaft / 1000.0,
            field_step * max(float(v) for v in har_kw) * harvest_per_shaft / 1000.0,
        )
    else:
        slack_counter = slack

    # --- consecutive samples
    spill_at: dict[int, float] = {}
    for i in range(1, n):
        dE = E[i] - E[i - 1]
        dSh, dSd = SH[i] - SH[i - 1], SD[i] - SD[i - 1]
        if dSh < -tol or dSd < -tol:
            add("session_decreased", i, f"session counters change by {dSh} / {dSd} MJ")
        r = dE - (dSh * hf - dSd * df)
        if i in crossing:
            # the pre-reset part of one field step is unobservable: harvest or deploy may be missing from the counters
            out.crossing_max_abs_mj = max(out.crossing_max_abs_mj, abs(r))
            if r > tol + s.crossing_field_steps * slack_h or r < -(
                dSh * hf + s.crossing_field_steps * (slack_h + slack_d) + tol
            ):
                add(
                    "crossing_residual",
                    i,
                    f"residual {r} MJ at a line crossing exceeds one unobservable field step ({slack} MJ)",
                )
            elif r < -tol and E[i - 1] + dSh * hf >= cap - tol and E[i] + dSd * df >= cap - tol:
                # a spill at the line: the best estimate is the whole shortfall (it can include the unobservable step)
                out.crossing_spilled_mj += -r
                out.spilled_mj += -r
            continue
        if abs((D[i] - D[i - 1]) - dSd) > tol or abs((H[i] - H[i - 1]) - dSh) > tol:
            add(
                "session_mismatch",
                i,
                "session counters differ from the lap counters' change away from a crossing",
            )
        if r > tol:
            out.step_max_abs_mj = max(out.step_max_abs_mj, r)
            add("energy_created", i, f"store gains {r} MJ more than the counters give")
        elif r < -tol:
            spill = -r
            contact = E[i - 1] + dSh * hf >= cap - tol and E[i] + dSd * df >= cap - tol
            if spill <= dSh * hf + tol and contact:
                spill_at[i] = spill
                out.spilled_mj += spill
                out.spill_max_step_mj = max(out.spill_max_step_mj, spill)
            else:
                out.step_max_abs_mj = max(out.step_max_abs_mj, spill)
                add(
                    "unexplained_loss",
                    i,
                    f"store loses {spill} MJ more than the counters give and could not have been clamped at {cap} MJ",
                )
        else:
            out.step_max_abs_mj = max(out.step_max_abs_mj, abs(r))

    # --- per counter-lap (between resets): closure on the lap counters, and the allowances
    edges = [0, *resets, n]
    for a, b_next in zip(edges, edges[1:], strict=False):
        b = b_next - 1
        if b <= a:
            continue
        spill_seg = sum(v for i, v in spill_at.items() if a < i <= b)
        res = (E[b] - E[a]) - ((H[b] - H[a]) * hf - (D[b] - D[a]) * df) + spill_seg
        out.lap_max_abs_mj = max(out.lap_max_abs_mj, abs(res))
        out.laps.append(
            {
                "first_sample": float(a),
                "last_sample": float(b),
                "residual_mj": res,
                "max_lap_deploy_mj": max(D[a : b + 1]),
                "max_lap_harvest_mj": max(H[a : b + 1]),
            }
        )
        if abs(res) > tol:
            add(
                "lap_not_closed",
                b,
                f"lap counters leave {res} MJ unexplained between samples {a} and {b}",
            )
        if max(D[a : b + 1]) > allow_d + inc_d + tol:
            add(
                "allowance_exceeded",
                b,
                f"lap deploy counter {max(D[a : b + 1])} MJ above {allow_d} MJ + one sample ({inc_d} MJ)",
            )
        extra_seg = max(extra[a : b + 1])
        if max(H[a : b + 1]) > allow_h + extra_seg + inc_h + tol:
            add(
                "allowance_exceeded",
                b,
                f"lap harvest counter {max(H[a : b + 1])} MJ above {allow_h} MJ + extra {extra_seg} MJ + one sample ({inc_h} MJ)",
            )
    out.max_lap_deploy_mj, out.max_lap_harvest_mj = max(D), max(H)
    for i in (
        resets
    ):  # a counter that has just reset holds one sample (plus the unobservable step) at most
        if D[i] > inc_d + slack_counter + tol or H[i] > inc_h + slack_counter + tol:
            add("reset_not_to_zero", i, f"counters {D[i]} / {H[i]} MJ right after a reset")

    # --- the whole race on the session counters
    race = (E[-1] - E[0]) - ((SH[-1] - SH[0]) * hf - (SD[-1] - SD[0]) * df) + out.spilled_mj
    out.race_abs_mj = abs(race)
    out.race_allowed_mj = s.total_residual_tolerance_mj + len(resets) * slack
    if out.race_abs_mj > out.race_allowed_mj:
        add(
            "race_total_not_closed",
            n - 1,
            f"race residual {race} MJ exceeds {out.race_allowed_mj} MJ",
        )

    # information only: the sampled power integrated against the session counters (efficiency cross-check)
    if all(v is not None for v in dep_kw) and all(v is not None for v in har_kw):
        dt = [t[i] - t[i - 1] for i in range(1, n)]
        deployed = (
            sum(float(dep_kw[i]) * dt[i - 1] for i in range(1, n)) / 1000.0 * deploy_per_shaft
        )
        harvested = (
            sum(float(har_kw[i]) * dt[i - 1] for i in range(1, n)) / 1000.0 * harvest_per_shaft
        )
        if SD[-1] - SD[0] > 0:
            out.deploy_power_integral_over_session = deployed / (SD[-1] - SD[0])
        if SH[-1] - SH[0] > 0:
            out.harvest_power_integral_over_session = harvested / (SH[-1] - SH[0])
    return out
