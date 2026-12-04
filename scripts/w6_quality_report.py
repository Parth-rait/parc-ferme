#!/usr/bin/env python3
"""W6 corpus quality report and dataset manifest. Runs on the HPC only (it reads the traces in scratch).

  python scripts/w6_quality_report.py --raw SCRATCH/runs --repro SCRATCH/repro --home outputs/w6/corpus \
      --plan outputs/w6/corpus/shards/plan_full.jsonl

Reads the planned run list, every run directory in --raw (w6_run.json, export/, traces) and the two repro runs in
--repro. Writes quality_report.json and quality_report.txt into --home. Never changes a run directory.
Every figure from the corpus is MODELLED (World simulation of fictional drivers; never pooled with OpenF1).
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
from pathlib import Path

FAIL_RATE_ESCALATE = 0.10
UNSTABLE_NOTE = "unstable = more than 2 retired cars (ASSUMED W3 criterion, not accepted by the owner)"


def load(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cell_key(cell: dict) -> str:
    return json.dumps(cell, sort_keys=True)


def check_traces(run_dir: Path) -> dict:
    out = {"files": 0, "invalid_json": [], "empty": [], "ragged_rows": [], "null_values": 0, "gz_mismatch": []}
    trace_dir = run_dir / "export" / "traces"
    for f in sorted(trace_dir.glob("*.json")) if trace_dir.is_dir() else []:
        out["files"] += 1
        rows = load(f)
        if rows is None:
            out["invalid_json"].append(f.name)
            continue
        if not rows:
            out["empty"].append(f.name)
            continue
        if isinstance(rows, list) and rows and isinstance(rows[0], list):
            widths = {len(r) for r in rows}
            if len(widths) > 1:
                out["ragged_rows"].append(f.name)
            out["null_values"] += sum(1 for r in rows for v in r if v is None)
    gz = run_dir / "trace_verify.txt"
    if gz.exists():
        for line in gz.read_text().splitlines():
            if "gz_roundtrip=OK" not in line:
                out["gz_mismatch"].append(line.split()[-2] if line.strip() else "?")
    else:
        out["gz_mismatch"].append("trace_verify.txt missing")
    return out


def race_checks(race: dict, n_cars: int, laps: int) -> dict:
    cars = race.get("cars", [])
    nulls: collections.Counter = collections.Counter()
    short_laps = []
    for car in cars:
        for k, v in car.items():
            if v is None:
                nulls[k] += 1
        lt = car.get("lap_times_ms")
        if lt is None:
            short_laps.append(car.get("code", "?") + ":no_lap_times")
        elif not car.get("retired") and len(lt) != laps:
            short_laps.append(f"{car.get('code', '?')}:{len(lt)}/{laps}")
        for v in (car.get("lap_times_ms") or []):
            if not isinstance(v, (int, float)) or (isinstance(v, float) and math.isnan(v)):
                nulls["lap_times_ms(non-numeric)"] += 1
    return {
        "cars_found": len(cars),
        "cars_expected": n_cars,
        "car_count_ok": len(cars) == n_cars,
        "null_fields": dict(nulls),
        "lap_count_mismatch": short_laps,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--repro", required=True)
    ap.add_argument("--home", required=True)
    ap.add_argument("--plan", required=True)
    args = ap.parse_args()
    raw, repro, home = Path(args.raw), Path(args.repro), Path(args.home)
    plan = [json.loads(line) for line in Path(args.plan).read_text().splitlines() if line.strip()]
    planned = {r["run_id"]: r for r in plan}

    ids = [r["run_id"] for r in plan]
    dup_plan = [k for k, v in collections.Counter(ids).items() if v > 1]
    dup_cells = [k for k, v in collections.Counter((r["circuit"], r["seed"], cell_key(r["cell"])) for r in plan).items() if v > 1]

    rows, status_counts, telemetry = [], collections.Counter(), collections.Counter()
    null_fields: collections.Counter = collections.Counter()
    lap_mismatch, invalid_traces, gz_bad, ragged = [], [], [], []
    partial_dirs = sorted(p.name for p in raw.glob("*.partial")) if raw.exists() else []
    for rid in ids:
        r = planned[rid]
        d = raw / rid
        manifest = load(d / "w6_run.json") if d.is_dir() else None
        if not d.is_dir():
            st = "missing"
        elif manifest is None:
            st = "partial"
        elif manifest.get("status") == "finished" and manifest.get("exit_code") == 0:
            st = "finished"
        else:
            st = "failed"
        status_counts[st] += 1
        row = {"run_id": rid, "circuit": r["circuit"], "seed": r["seed"], "role": r["role"], "cell": r["cell"],
               "laps": r["laps"], "cars": r["cars"], "status": st}
        if manifest:
            row["unstable"] = bool(manifest.get("unstable"))
            row["n_retired"] = manifest.get("crash", {}).get("n_retired")
            row["world_commit"] = manifest.get("export_manifest", {}).get("world_commit")
            row["w6_run_sha256"] = sha(d / "w6_run.json")
        if st == "finished":
            race = load(d / "export" / "race.json")
            if race is None:
                row["race_json"] = "missing"
            else:
                chk = race_checks(race, r["cars"], r["laps"])
                row["checks"] = {k: chk[k] for k in ("car_count_ok", "cars_found")}
                for k, v in chk["null_fields"].items():
                    null_fields[k] += v
                lap_mismatch += [f"{rid} {x}" for x in chk["lap_count_mismatch"]]
            tc = check_traces(d)
            row["traces"] = {"files": tc["files"], "null_values": tc["null_values"]}
            invalid_traces += [f"{rid} {x}" for x in tc["invalid_json"] + tc["empty"]]
            ragged += [f"{rid} {x}" for x in tc["ragged_rows"]]
            gz_bad += [f"{rid} {x}" for x in tc["gz_mismatch"]]
        rows.append(row)

    # Run directories not in the current plan: earlier-config runs (reduced damage on 12 cars, before option A).
    # Kept, flagged, and never mixed silently into the damage-off analysis.
    older = []
    if raw.exists():
        for d in sorted(raw.glob("w6-*")):
            if not d.is_dir() or d.name in planned:
                continue
            m = load(d / "w6_run.json")
            st = "partial" if m is None else ("finished" if m.get("status") == "finished" and m.get("exit_code") == 0 else "failed")
            older.append({
                "run_id": d.name,
                "status": st,
                "config": "older: 12-car damage reduced (before owner option A, 2026-12-04)" if m is None or m.get("damage", "reduced") == "reduced" else "unknown",
                "damage": (m or {}).get("damage", "reduced"),
                "circuit": (m or {}).get("circuit"),
                "seed": (m or {}).get("seed"),
                "cars": (m or {}).get("cars"),
                "n_retired": ((m or {}).get("crash") or {}).get("n_retired"),
                "unstable": bool((m or {}).get("unstable")),
                "flag": "OLDER_CONFIG_NOT_IN_PLAN",
            })

    finished = [x for x in rows if x["status"] == "finished"]
    attempted = [x for x in rows if x["status"] in ("finished", "failed")]
    fail_rate = (status_counts["failed"] / len(attempted)) if attempted else 0.0
    retirements = collections.Counter(x.get("n_retired") for x in finished)
    unstable = [x["run_id"] for x in finished if x.get("unstable")]

    coverage = {}
    for factor in ("compound", "timing", "events", "cars", "driver_error"):
        levels = collections.Counter(str(x["cell"].get(factor)) for x in finished)
        coverage[factor] = dict(sorted(levels.items()))
    circuit_seed = collections.Counter((x["circuit"], x["seed"]) for x in rows)
    per_circuit = collections.Counter(x["circuit"] for x in rows)

    repro_res = []
    for rdir in sorted(p for p in repro.glob("w6-*") if p.is_dir()) if repro.exists() else []:
        orig = raw / rdir.name
        comp = {"run_id": rdir.name, "original_present": orig.is_dir(), "files": {}, "manifest_keys_differ": []}
        if orig.is_dir():
            for f in sorted((rdir / "export").glob("*.json")):
                other = orig / "export" / f.name
                comp["files"][f.name] = "match" if other.exists() and sha(other) == sha(f) else "DIFFER"
            tdir, odir = rdir / "export" / "traces", orig / "export" / "traces"
            for f in sorted(tdir.glob("*.json")) if tdir.is_dir() else []:
                other = odir / f.name
                comp["files"]["traces/" + f.name] = "match" if other.exists() and sha(other) == sha(f) else "DIFFER"
            a, b = load(rdir / "w6_run.json") or {}, load(orig / "w6_run.json") or {}
            comp["manifest_keys_differ"] = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        comp["all_match"] = bool(comp["files"]) and all(v == "match" for v in comp["files"].values())
        repro_res.append(comp)

    ok_repro = bool(repro_res) and all(c["all_match"] for c in repro_res)
    escalate = fail_rate > FAIL_RATE_ESCALATE
    report = {
        "schema": "parc.w6-quality/1",
        "corpus_id": plan[0]["corpus_id"] if plan else None,
        "provenance": "MODELLED. World simulation of fictional drivers; ASSUMED distance, seeds and driver settings. Never pooled with OpenF1.",
        "planned_runs": len(plan),
        "completeness": dict(status_counts),
        "fail_rate_of_attempted": round(fail_rate, 4),
        "escalate_fail_rate_over_10pct": escalate,
        "partial_dirs_moved_aside": partial_dirs,
        "older_config_runs": older,
        "duplicates": {"run_ids": dup_plan, "same_circuit_seed_cell": dup_cells},
        "missing_values": {"null_fields_in_race_json": dict(null_fields), "note": "counts over finished runs"},
        "inconsistent_telemetry": {
            "lap_count_mismatch": lap_mismatch[:200],
            "lap_count_mismatch_total": len(lap_mismatch),
            "invalid_or_empty_traces": invalid_traces[:200],
            "ragged_trace_rows": ragged[:200],
            "gz_roundtrip_problems": gz_bad[:200],
            "traces_null_values_total": sum(x.get("traces", {}).get("null_values", 0) for x in finished),
        },
        "retirements": {
            "retired_cars_histogram": {str(k): v for k, v in sorted(retirements.items(), key=lambda kv: str(kv[0]))},
            "unstable_runs": unstable,
            "unstable_rule": UNSTABLE_NOTE,
            "downstream_note": "any fit reports with and without unstable runs; laps after a retirement are not imputed",
        },
        "event_coverage_per_factor": coverage,
        "circuit_counts": dict(per_circuit),
        "circuit_seed_counts": {f"{c}|{s}": n for (c, s), n in sorted(circuit_seed.items())},
        "reproducibility": {"pairs": repro_res, "all_match": ok_repro},
        "variable_labels": {
            "MEASURED": [],
            "MODELLED": ["all race, lap, pit, tyre, fuel and energy outputs (World simulation)"],
            "ASSUMED": ["race distance 300 km", "seeds (train 101-104, validation 201-202, test 301-302, pilot 9001)",
                        "driver consistency levels (+/-0.05 bias)", "field_2026 driver settings (fictional)",
                        "damage reduced", "pit plans and race events per cell", "unstable threshold (2 retirements)"],
        },
        "dataset_manifest": {
            "corpus_id": plan[0]["corpus_id"] if plan else None,
            "spec": "config/lab/w6_corpus_spec.json (PROPOSED, not frozen, owner_signature null)",
            "split": "config/lab/w6_split_PROPOSED.json (PROPOSED, not frozen)",
            "trace_storage": "scratch raw + lossless gzip beside each trace",
            "runs": rows,
        },
    }
    home.mkdir(parents=True, exist_ok=True)
    (home / "quality_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    lines = [
        "W6 corpus quality report (MODELLED World output; ASSUMED distance and seeds)",
        f"planned {len(plan)} | finished {status_counts['finished']} | failed {status_counts['failed']} | "
        f"partial {status_counts['partial']} | missing {status_counts['missing']}",
        f"fail rate of attempted: {fail_rate:.1%}" + ("  ESCALATE: above 10%" if escalate else ""),
        f"duplicates: run_ids {len(dup_plan)}, same circuit/seed/cell {len(dup_cells)}",
        f"null fields in race.json: {dict(null_fields) or 'none'}",
        f"lap-count mismatches: {len(lap_mismatch)} | invalid/empty traces: {len(invalid_traces)} | "
        f"ragged trace rows: {len(ragged)} | gz round-trip problems: {len(gz_bad)}",
        f"retired-car histogram: {report['retirements']['retired_cars_histogram']}",
        f"unstable runs (>2 retired, ASSUMED rule): {len(unstable)}",
        f"event coverage: {coverage}",
        f"reproducibility: {'all match' if ok_repro else ('no pairs' if not repro_res else 'MISMATCH, see json')}",
        "variables: MEASURED none; MODELLED all simulator outputs; ASSUMED distance, seeds, driver settings, pit plans.",
    ]
    (home / "quality_report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
