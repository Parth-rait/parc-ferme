"""Data-quality monitors over the clean tables (PLAN_TRACK_A.md A1, "Quality").

Reads only `<clean_root>/<race_id>/` on disk. Metrics, per team x race x session (percentages):

* throttle_104_pct: share of raw car-data samples whose throttle read 104 (cleaned to NaN).
* frozen_span_pct: share of raw samples inside a frozen span (dropped by clean).
* gap_gt_1s_pct: share of raw samples lost to a gap over 1 s (dropped by clean).
* closure_error_pct: |lap distance before rescaling - official length| / official length * 100,
  averaged over the team's laps.
* misaligned_laps, repaired_stints: counts from raw_quality.json (per session).

Car data exists for the race session only, so the sample metrics and closure are NaN for other
sessions. Exact numbers come from `quality_counts.parquet` (written by clean.py; columns driver,
lap, n_samples_raw, n_throttle_104, n_frozen, n_gap, closure_error_pct). Without that file a
documented fallback estimates from `car_data_clean.parquet`: throttle NaN share, `frozen` column
share, and samples missing across gaps over 1 s (inferred from t_lap_s steps); closure is NaN
(the clean table is already rescaled, so it cannot show it).

Alerts: `act` above the act threshold, `look` above the look threshold, else `always_so`. A row's
alert is the worst of its metrics. A metric with no threshold in params.yaml never raises one. A race also carries `flags` (the
`rain_on_slicks` reason from eligibility: rain recorded, every car on slicks), and any flag lifts the
race's alert to at least `look`.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel

from parc.features import LongRunParams, long_runs

_ORDER = {"always_so": 0, "look": 1, "act": 2}
_METRICS = ["throttle_104_pct", "frozen_span_pct", "gap_gt_1s_pct", "closure_error_pct"]


class QualityParams(BaseModel):
    trace_unusable_share: float = 0.15
    throttle_104_look_pct: float | None = None
    throttle_104_act_pct: float | None = None
    frozen_span_look_pct: float | None = None
    frozen_span_act_pct: float | None = None
    gap_gt_1s_look_pct: float | None = None
    gap_gt_1s_act_pct: float | None = None
    closure_error_look_pct: float | None = None
    closure_error_act_pct: float | None = None
    repaired_stints_look: int | None = None
    repaired_stints_act: int | None = None
    misaligned_laps_look: int | None = None
    misaligned_laps_act: int | None = None

    def classify(self, metric: str, value) -> str:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return "always_so"
        if metric.endswith("_pct"):
            act = getattr(self, f"{metric[:-4]}_act_pct", None)
            look = getattr(self, f"{metric[:-4]}_look_pct", None)
        else:
            act = getattr(self, f"{metric}_act", None)
            look = getattr(self, f"{metric}_look", None)
        if act is not None and value > act:
            return "act"
        if look is not None and value > look:
            return "look"
        return "always_so"


def load_quality_params(path: Path) -> QualityParams:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return QualityParams(**(data.get("quality") or {}))


def _worst(alerts) -> str:
    return max(alerts, key=_ORDER.__getitem__, default="always_so")


@dataclass
class RaceQuality:
    race_id: str
    eligibility: str
    reasons: list[str]
    excluded_sessions: dict[str, str]
    long_run_coverage: (
        dict[str, int] | None
    )  # stints per compound; None if there is no weekend table
    flags: list[str] = field(default_factory=list)  # e.g. "rain_on_slicks": a `look` for the race
    alert: str = "always_so"


@dataclass
class QualityReport:
    metrics: pd.DataFrame
    races: dict[str, RaceQuality]
    lap_corruption: pd.DataFrame = field(default_factory=pd.DataFrame)
    params: QualityParams = field(default_factory=QualityParams)

    def trace_usable(self, driver: str, lap: int, race_id: str | None = None) -> bool:
        """False when frozen plus gap samples exceed `trace_unusable_share` of the lap's raw
        samples, or when there is no car data for that lap (the dashboard then uses sectors)."""
        lc = self.lap_corruption
        if race_id is None:
            if len(lc) and lc["race_id"].nunique() > 1:
                raise ValueError("several races loaded: pass race_id")
        else:
            lc = lc[lc.race_id == race_id]
        hit = lc[(lc.driver == driver) & (lc.lap == lap)]
        if hit.empty:
            return False
        return bool(hit["share"].iloc[0] <= self.params.trace_unusable_share)


def _find_params(clean_root: Path) -> Path | None:
    """The params.yaml beside the clean root: the first one found walking up from the clean root,
    then walking up from this module's own repository. Never the process working directory, which
    is wherever the caller happened to start and can hold another project's params.yaml."""
    root = Path(clean_root).resolve()
    for base in (root, *root.parents, *Path(__file__).resolve().parents):
        if (base / "params.yaml").is_file():
            return base / "params.yaml"
    return None


def _counts(race_dir: Path) -> pd.DataFrame | None:
    """Per driver-lap raw counts, from quality_counts.parquet or the documented fallback."""
    qc = race_dir / "quality_counts.parquet"
    if qc.is_file():
        return pd.read_parquet(qc)
    cd_path = race_dir / "car_data_clean.parquet"
    if not cd_path.is_file():
        return None
    cd = pd.read_parquet(cd_path)
    rows = []
    for (drv, lap), g in cd.groupby(["driver", "lap"]):
        steps = np.diff(g["t_lap_s"].to_numpy())
        step = float(np.median(steps)) if len(steps) else 0.0
        missing = 0
        if step > 0:
            missing = int(np.sum(np.round(steps[steps > 1.0] / step) - 1))
        rows.append(
            {
                "driver": drv,
                "lap": int(lap),
                "n_samples_raw": len(g) + missing,
                "n_throttle_104": int(g["throttle"].isna().sum()),
                "n_frozen": int(g["frozen"].sum()) if "frozen" in g else 0,
                "n_gap": missing,
                "closure_error_pct": np.nan,
            }
        )
    return pd.DataFrame(rows)


def _long_run_coverage(race_dir: Path, params_path: Path | None) -> dict[str, int] | None:
    """Long-run stints per compound, or None when there is no weekend table or no params file.

    An empty table (every weekend session excluded, e.g. 2023_spa) has no stints: {}, not an error.
    A malformed non-empty table or params file is a real error and propagates.
    """
    wl = race_dir / "weekend_laps.parquet"
    if not wl.is_file() or params_path is None:
        return None
    cfg = yaml.safe_load(params_path.read_text(encoding="utf-8"))["long_runs"]
    laps = pd.read_parquet(wl)
    if laps.empty:
        return {}
    runs = long_runs(laps, LongRunParams(**cfg))
    return {str(k): int(v) for k, v in runs.groupby("compound").size().items()}


# Reasons in eligibility.json that are quality flags on an eligible race, not refusals.
_RACE_FLAGS = ("rain_on_slicks",)


def quality_report(clean_root: Path, races: list[str]) -> QualityReport:
    clean_root = Path(clean_root)
    params_path = _find_params(clean_root)
    params = load_quality_params(params_path) if params_path else QualityParams()
    rows: list[dict] = []
    lap_rows: list[pd.DataFrame] = []
    race_info: dict[str, RaceQuality] = {}
    for rid in races:
        d = clean_root / rid
        elig = json.loads((d / "eligibility.json").read_text(encoding="utf-8"))
        sessions = list(elig.get("sessions", {}))
        race_session = sessions[-1] if sessions else "Race"  # schedule order: the race is last
        results = pd.read_parquet(d / "results.parquet")
        team_of = dict(zip(results["driver"], results["team"], strict=True))
        teams = sorted(set(team_of.values()))
        raw_q = {}
        if (d / "raw_quality.json").is_file():
            raw_q = json.loads((d / "raw_quality.json").read_text(encoding="utf-8"))
        counts = _counts(d)
        if counts is not None:
            counts = counts.assign(team=counts["driver"].map(team_of))
            share = (counts.n_frozen + counts.n_gap) / counts.n_samples_raw.clip(lower=1)
            lap_rows.append(
                pd.DataFrame(
                    {"race_id": rid, "driver": counts.driver, "lap": counts.lap, "share": share}
                )
            )
        for s in sorted(set(sessions) | set(raw_q) | {race_session}):
            rq = raw_q.get(s, {})
            for team in teams:
                drivers = [k for k, v in team_of.items() if v == team]
                row = {"race_id": rid, "session": s, "team": team}
                row.update({m: np.nan for m in _METRICS})
                if s == race_session and counts is not None:
                    c = counts[counts.team == team]
                    n = max(int(c.n_samples_raw.sum()), 1)
                    row["throttle_104_pct"] = 100.0 * c.n_throttle_104.sum() / n
                    row["frozen_span_pct"] = 100.0 * c.n_frozen.sum() / n
                    row["gap_gt_1s_pct"] = 100.0 * c.n_gap.sum() / n
                    if c.closure_error_pct.notna().any():
                        row["closure_error_pct"] = float(c.closure_error_pct.mean())
                row["misaligned_laps"] = int(
                    sum(rq.get("misaligned", {}).get(x, 0) for x in drivers)
                )
                row["repaired_stints"] = int(
                    sum(rq.get("repaired_stints", {}).get(x, 0) for x in drivers)
                )
                alerts = [params.classify(m, row[m]) for m in _METRICS]
                alerts.append(params.classify("repaired_stints", row["repaired_stints"]))
                alerts.append(params.classify("misaligned_laps", row["misaligned_laps"]))
                row["alert"] = _worst(alerts)
                rows.append(row)
        excluded = {
            k: elig.get("session_reasons", {}).get(k, "excluded")
            for k, v in elig.get("sessions", {}).items()
            if v == "excluded"
        }
        reasons = list(elig.get("reasons", []))
        race_info[rid] = RaceQuality(
            race_id=rid,
            eligibility=elig.get("race", "ok"),
            reasons=reasons,
            flags=[f for f in _RACE_FLAGS if f in reasons],
            excluded_sessions=excluded,
            long_run_coverage=_long_run_coverage(d, params_path),
        )
    metrics = pd.DataFrame(
        rows,
        columns=[
            "race_id",
            "session",
            "team",
            *_METRICS,
            "misaligned_laps",
            "repaired_stints",
            "alert",
        ],
    )
    for rid, rq in race_info.items():
        alerts = list(metrics.loc[metrics.race_id == rid, "alert"])
        if rq.flags:  # rain recorded with every car on slicks: the race is flagged for a look
            alerts.append("look")
        rq.alert = _worst(alerts)
    lap_corruption = (
        pd.concat(lap_rows, ignore_index=True)
        if lap_rows
        else pd.DataFrame(columns=["race_id", "driver", "lap", "share"])
    )
    return QualityReport(
        metrics=metrics, races=race_info, lap_corruption=lap_corruption, params=params
    )
