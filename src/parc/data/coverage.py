"""The coverage run: build or refuse every race of 2022 to 2024 from the cache.

    python -m parc.data.coverage            (make coverage)

Every race ends as `built`, `refused` (with a code) or `error`; only `error` is unaccounted for.
Each verdict is compared with the person-written eval/eligibility_expectations.yaml (H5).
Seasons outside the build years are never opened: 2025 is the holdout, opened only after
docs/FREEZE.md exists (D48), and anything else is OUT_OF_SCOPE_V1.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

import yaml

from parc.core import RefusalCode
from parc.data.eligibility import eligibility
from parc.data.models import EligibilityParams, RaceConfig, RawWeekend
from parc.data.sessions import circuit_for, load_circuits, load_race_configs

BUILD_YEARS = (2022, 2023, 2024)


def load_expectations(path: Path) -> dict[tuple[int, int], str]:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {(int(r["year"]), int(r["round"])): r["expect"] for r in doc["races"]}


def load_eligibility_params(params_path: Path) -> EligibilityParams:
    doc = yaml.safe_load(Path(params_path).read_text(encoding="utf-8"))
    return EligibilityParams(**doc.get("eligibility", {}))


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
) -> dict:
    if loader is None:
        from parc.data.ingest import load_weekend as loader
    if builder is None:
        from parc.data.clean import build_clean as builder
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
            if verdict.race == "ok":
                builder(raw, race, circuit_for(race, circuits), clean_out, params=params)
                row.update(status="built", code="ok")
            else:
                row.update(status="refused", code=str(verdict.race.value))
        except Exception as e:  # noqa: BLE001 - one bad race must not hide the others
            row.update(status="error", code=None, error=f"{type(e).__name__}: {e}")
        row["agrees"] = row["code"] is not None and row["code"] == row["expected"]
        rows.append(row)

    n = len(rows)
    summary = {
        "races": n,
        "built": sum(r["status"] == "built" for r in rows),
        "refused": sum(r["status"] == "refused" for r in rows),
        "errors": sum(r["status"] == "error" for r in rows),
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


def main() -> int:
    root = Path(__file__).resolve().parents[3]
    report = run_coverage(
        cache_dir=root / "data" / "fastf1_cache",
        config_dir=root / "config" / "races",
        circuits_path=root / "config" / "circuits.yaml",
        expectations_path=root / "eval" / "eligibility_expectations.yaml",
        params=load_eligibility_params(root / "params.yaml"),
        clean_out=root / "data" / "clean",
        report_path=root / "reports" / "coverage.json",
    )
    print(json.dumps(report["summary"], indent=2))
    s = report["summary"]
    return 0 if s["errors"] == 0 and s["agreement_pct"] == 100.0 else 1


if __name__ == "__main__":
    sys.exit(main())
