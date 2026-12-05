"""The coverage run: build or refuse every race of 2022 to 2024 from the cache.

    python -m parc.data.coverage            (make coverage)

Every race ends as `built`, `refused` (with a code) or `error`; only `error` is unaccounted for.
Each verdict is compared with the person-written eval/eligibility_expectations.yaml (H5).
Seasons outside the build years are never opened: 2025 is the holdout, opened only after
docs/FREEZE.md exists (D48), and anything else is OUT_OF_SCOPE_V1.

Each built race also runs the cut leak check (`leak_check_race`): at three cuts no cut-scoped table
holds a row after the cut moment, results and the outline stay hidden until they are known, and a
later cut only adds rows. A failed check makes the race an `error` and moves its clean folder to
`data/quarantine/<id>/` (marked with quarantine.json), so the store, the API and the publication
bundle never open it. For every race the report lists
the sessions the eligibility check excluded and the long-run stints per compound. A refused race
also gets data/eligibility/<id>.json, so the catalogue answers its code without the report (D73).
No accuracy is graded here and nothing is tuned on it.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

import yaml

from parc.core import Cut, RefusalCode
from parc.data.eligibility import eligibility
from parc.data.models import EligibilityParams, RaceConfig, RawWeekend
from parc.data.sessions import circuit_for, load_circuits, load_race_configs

BUILD_YEARS = (2022, 2023, 2024)
HOLDOUT_YEARS = (2025,)  # scored only by the holdout path below, after docs/FREEZE.md exists (D48)
QUARANTINE = "quarantine"  # beside data/clean: races built but failing the leak check
QUARANTINE_FILE = "quarantine.json"  # the mark on a quarantined race folder


def load_expectations(path: Path) -> dict[tuple[int, int], str]:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {(int(r["year"]), int(r["round"])): r["expect"] for r in doc["races"]}


def load_eligibility_params(params_path: Path) -> EligibilityParams:
    doc = yaml.safe_load(Path(params_path).read_text(encoding="utf-8"))
    return EligibilityParams(**doc.get("eligibility", {}))


def leak_check_race(clean_root: Path, race_id: str) -> None:
    """Raise AssertionError if the built race lets the future through a cut.

    Structural: at cuts at a quarter, half and three quarters of the distance, every cut-scoped
    table is read through `RaceStore.table`; no time-keyed row is later than the cut moment, a
    (driver, lap) keyed row belongs to a lap shown at the cut, results and the outline are hidden
    until they are known, weekend rows never appear, and a later cut only adds rows."""
    leak_check_dir(Path(clean_root) / race_id)


def leak_check_dir(d: Path) -> None:
    """`leak_check_race` on one clean race folder."""
    from parc.data.store import STATIC_TABLES, WEEKEND_ONLY, RaceStore

    store = RaceStore(d)
    race_id = store.race_id
    total = store.total_laps
    cuts = sorted({max(1, total // 4), max(1, total // 2), max(1, (3 * total) // 4)})
    names = sorted(
        p.stem
        for p in d.glob("*.parquet")
        if p.stem not in WEEKEND_ONLY | STATIC_TABLES | {"quality_counts", "features"}
    )
    previous: dict[str, int] = {}
    if store.table("laps", Cut(race_id=race_id, lap=0)).shape[0] != 0:
        raise AssertionError(f"{race_id}: laps visible at cut 0")
    for lap in cuts:
        cut = Cut(race_id=race_id, lap=lap)
        t_cut = store.cut_moment_s(cut)
        shown = store.table("laps", cut)
        pairs = set(zip(shown["driver"], shown["lap"].astype(int), strict=True))
        for name in names:
            df = store.table(name, cut)
            if "role" in df.columns and (df["role"] != "race").any():
                raise AssertionError(f"{race_id}: {name} shows a weekend row at lap {lap}")
            for col in ("lap_end_s", "session_time_s", "time_s"):
                if col in df.columns:
                    late = df[col].dropna() > t_cut
                    if late.any():
                        raise AssertionError(f"{race_id}: {name}.{col} passes the cut at lap {lap}")
                    break
            else:
                if {"driver", "lap"} <= set(df.columns) and name != "laps":
                    got = set(zip(df["driver"], df["lap"].astype(int), strict=True))
                    if not got <= pairs:
                        raise AssertionError(f"{race_id}: {name} shows a lap after cut {lap}")
            if name == "results" and len(df):
                raise AssertionError(f"{race_id}: results visible at lap {lap} of {total}")
            if name in previous and len(df) < previous[name]:
                raise AssertionError(f"{race_id}: {name} lost rows between cuts")
            previous[name] = len(df)


def quarantine_race(
    clean_root: Path, race_id: str, reason: str, quarantine_root: Path | None = None
) -> Path | None:
    """Move a built race that failed its leak check out of the clean folder, so the store, the API
    and the bundle cannot open it, and mark it with QUARANTINE_FILE (the bundle also refuses any
    folder holding that file). The default place is `quarantine/` beside the clean folder; an
    older quarantined copy is replaced. Returns the new folder, or None when nothing was built."""
    src = Path(clean_root) / race_id
    if not src.is_dir():
        return None
    root = Path(quarantine_root) if quarantine_root is not None else src.parent.parent / QUARANTINE
    dst = root / race_id
    if dst.exists():
        shutil.rmtree(dst)
    root.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    doc = {"race_id": race_id, "reason": reason, "check": "parc.data.coverage.leak_check_race"}
    (dst / QUARANTINE_FILE).write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return dst


def _long_run_coverage(clean_root: Path, race_id: str, params_path: Path) -> dict[str, int] | None:
    """Long-run stints per compound for a built race, or None when there is no weekend table."""
    import pandas as pd

    from parc.features import LongRunParams, long_runs

    wl = Path(clean_root) / race_id / "weekend_laps.parquet"
    if not wl.is_file() or not Path(params_path).is_file():
        return None
    cfg = (yaml.safe_load(Path(params_path).read_text(encoding="utf-8")) or {}).get("long_runs", {})
    laps = pd.read_parquet(wl)
    if laps.empty:  # every weekend session excluded (e.g. 2023_spa): no stints, not an error
        return {}
    runs = long_runs(laps, LongRunParams(**cfg))
    return {str(k): int(v) for k, v in runs.groupby("compound").size().items()}


def run_coverage(
    *,
    cache_dir: Path,
    config_dir: Path,
    circuits_path: Path,
    expectations_path: Path,
    params: EligibilityParams,
    clean_out: Path,
    report_path: Path,
    years: tuple[int, ...] = BUILD_YEARS,
    loader: Callable[[Path, RaceConfig], RawWeekend] | None = None,
    builder: Callable | None = None,
    leak_check: Callable[[Path, str], None] | None = None,
    eligibility_out: Path | None = None,
    params_path: Path | None = None,
    quarantine_out: Path | None = None,
    holdout: bool = False,
    freeze_path: Path | None = None,
) -> dict:
    if loader is None:
        from parc.data.ingest import load_weekend as loader
    if builder is None:
        from parc.data.clean import build_clean as builder
    if leak_check is None:
        leak_check = leak_check_race
    if holdout:
        # The 2025 holdout: only after the freeze file exists (D48). eval-holdout checks the hashes
        # before its steps run; this checks the file is there, so a manual run cannot open 2025 early.
        if freeze_path is None or not Path(freeze_path).is_file():
            raise ValueError("the 2025 holdout is refused: docs/FREEZE.md does not exist (D48)")
        if tuple(years) != HOLDOUT_YEARS:
            raise ValueError(f"the holdout scores {HOLDOUT_YEARS} only, not {tuple(years)}")
    else:
        bad = [y for y in years if y not in BUILD_YEARS]
        if bad:
            raise ValueError(
                f"years {bad} are outside {BUILD_YEARS}: {RefusalCode.OUT_OF_SCOPE_V1.value}"
            )

    races = sorted(
        (r for r in load_race_configs(config_dir).values() if r.year in years),
        key=lambda r: (r.year, r.round),
    )
    circuits = load_circuits(circuits_path)
    expected = load_expectations(expectations_path)
    rows = []
    for race in races:
        row = {
            "race_id": race.race_id,
            "year": race.year,
            "round": race.round,
            "expected": expected.get((race.year, race.round)),
        }
        try:
            raw = loader(cache_dir, race)
            verdict = eligibility(raw, params)
            row["reasons"] = verdict.reasons
            row["excluded_sessions"] = {
                k: verdict.session_reasons.get(k, "excluded")
                for k, v in verdict.sessions.items()
                if v == "excluded"
            }
            row["long_run_coverage"] = None
            if verdict.race == "ok":
                builder(raw, race, circuit_for(race, circuits), clean_out, params=params)
                try:
                    leak_check(clean_out, race.race_id)
                except Exception as e:  # noqa: BLE001 - quarantined, then reported as an error
                    row["leak_check"] = "failed"
                    moved = quarantine_race(
                        clean_out, race.race_id, f"{type(e).__name__}: {e}", quarantine_out
                    )
                    row["quarantined"] = None if moved is None else str(moved)
                    raise
                row["leak_check"] = "passed"
                if params_path is not None:
                    row["long_run_coverage"] = _long_run_coverage(
                        clean_out, race.race_id, params_path
                    )
                row.update(status="built", code="ok")
            else:
                row.update(status="refused", code=str(verdict.race.value))
                if eligibility_out is not None:  # the catalogue answers this code (D73)
                    out = Path(eligibility_out) / f"{race.race_id}.json"
                    out.parent.mkdir(parents=True, exist_ok=True)
                    doc = {"race_id": race.race_id, **verdict.model_dump(mode="json")}
                    out.write_text(
                        json.dumps(doc, indent=2, sort_keys=True, default=str), encoding="utf-8"
                    )
        except Exception as e:  # noqa: BLE001 - one bad race must not hide the others
            row.update(status="error", code=None, error=f"{type(e).__name__}: {e}")
        row["verdict"] = row["status"]
        row["agrees"] = row["code"] is not None and row["code"] == row["expected"]
        rows.append(row)

    n = len(rows)
    summary = {
        "races": n,
        "built": sum(r["status"] == "built" for r in rows),
        "refused": sum(r["status"] == "refused" for r in rows),
        "errors": sum(r["status"] == "error" for r in rows),
        "leak_checks_passed": sum(r.get("leak_check") == "passed" for r in rows),
        "accounted_pct": 100.0 * sum(r["status"] != "error" for r in rows) / n if n else 0.0,
        "expectations_missing": sum(r["expected"] is None for r in rows),
        "agreement_pct": 100.0 * sum(r["agrees"] for r in rows) / n if n else 0.0,
        "disagreements": [r["race_id"] for r in rows if not r["agrees"]],
    }
    report = {"years": list(years), "summary": summary, "races": rows}
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(__file__).resolve().parents[3]
    if args == ["--holdout"]:
        # The 2025 holdout, run as a step of `make eval-holdout` after the freeze. Per race and pooled.
        report = run_coverage(
            cache_dir=root / "data" / "fastf1_cache",
            config_dir=root / "config" / "races",
            circuits_path=root / "config" / "circuits.yaml",
            expectations_path=root / "eval" / "eligibility_expectations.yaml",
            params=load_eligibility_params(root / "params.yaml"),
            clean_out=root / "data" / "clean",
            report_path=root / "reports" / "holdout_coverage.json",
            years=HOLDOUT_YEARS,
            eligibility_out=root / "data" / "eligibility",
            params_path=root / "params.yaml",
            quarantine_out=root / "data" / QUARANTINE,
            holdout=True,
            freeze_path=root / "docs" / "FREEZE.md",
        )
        print(json.dumps(report["summary"], indent=2))
        return 0 if report["summary"]["errors"] == 0 else 1
    if args:
        print("usage: python -m parc.data.coverage [--holdout]", file=sys.stderr)
        return 2
    report = run_coverage(
        cache_dir=root / "data" / "fastf1_cache",
        config_dir=root / "config" / "races",
        circuits_path=root / "config" / "circuits.yaml",
        expectations_path=root / "eval" / "eligibility_expectations.yaml",
        params=load_eligibility_params(root / "params.yaml"),
        clean_out=root / "data" / "clean",
        report_path=root / "reports" / "coverage.json",
        eligibility_out=root / "data" / "eligibility",
        params_path=root / "params.yaml",
        quarantine_out=root / "data" / QUARANTINE,
    )
    print(json.dumps(report["summary"], indent=2))
    s = report["summary"]
    return 0 if s["errors"] == 0 and s["agreement_pct"] == 100.0 else 1


if __name__ == "__main__":
    sys.exit(main())
