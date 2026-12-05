#!/usr/bin/env python
"""Track A per-race build for the 2022 to 2024 races whose FastF1 data is already in the cache.

For each race in config/races: ingest, eligibility, clean, features, one `python -m parc.data.pipeline` subprocess per
stage. Offline only: Track A's ingest reads the cache with offline_mode(True), so nothing is downloaded. A race whose
ingest finds a missing cache item is `missing` and is not retried. A race whose features status already exists is
reused, not rebuilt. New races stop starting after --stop-after-s, and everything stops when the home directory passes
--home-cap-gb. The driver always exits 0 and writes OUT/build_summary.json, so the dependent learn job still runs.

    PYTHONPATH=src python scripts/hpc/trackA_build.py --out outputs/learn/trackA_build_2026-12-04/<jobid>
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BUILD_YEARS = (2022, 2023, 2024)
STAGES = ("ingest", "eligibility", "clean", "features")
MISSING_MARKERS = ("CacheMiss", "not in the cache", "missing cache item", "cache holds no laps")
LOCK_MARKERS = ("database is locked",)
HARD_STOP_S = 13800  # 3 h 50 min: no subprocess may run past this, the job limit is 4 h


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def home_bytes() -> int:
    out = subprocess.run(["du", "-sb", os.path.expanduser("~")], capture_output=True, text=True).stdout
    return int(out.split()[0]) if out.strip() else 0


def run_stage(py: str, stage: str, rid: str, deadline: float) -> tuple[str, str]:
    """('ok' | 'missing' | 'error', detail). One retry after a lock; never past the hard deadline."""
    for attempt in (1, 2):
        timeout = max(60, min(1200, deadline - time.time()))
        if deadline - time.time() < 60:
            return "error", "hard deadline reached before this stage"
        try:
            p = subprocess.run([py, "-m", "parc.data.pipeline", stage, rid],
                               capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return "error", f"{stage}: timeout after {int(timeout)} s"
        if p.returncode == 0:
            return "ok", ""
        err = p.stderr or ""
        if attempt == 1 and any(m in err for m in LOCK_MARKERS):
            time.sleep(90)
            continue
        if any(m in err for m in MISSING_MARKERS):
            return "missing", err.strip().splitlines()[-1][:300] if err.strip() else "missing"
        return "error", f"{stage}: {err.strip()[-300:] or p.stdout.strip()[-300:]}"
    return "error", f"{stage}: database locked twice"


def classify(root: Path, rid: str) -> dict:
    d = root / "data" / "clean"
    cs = _read(d / f"{rid}.status.json") or {}
    fs = _read(d / f"{rid}.features.status.json") or {}
    if cs.get("status") == "refused":
        return {"race_id": rid, "outcome": "refused", "code": cs.get("code")}
    if cs.get("status") == "built" and fs.get("status") == "built":
        return {"race_id": rid, "outcome": "built", "code": "ok"}
    return {"race_id": rid, "outcome": "error", "detail": f"status {cs.get('status')} / features {fs.get('status')}"}


def build_race(py: str, root: Path, rid: str, deadline: float) -> dict:
    if (root / "data" / "clean" / f"{rid}.features.status.json").exists():
        return {**classify(root, rid), "reused": True}
    for stage in STAGES:
        res, detail = run_stage(py, stage, rid, deadline)
        if res != "ok":
            return {"race_id": rid, "outcome": res, "stage": stage, "detail": detail}
    return {**classify(root, rid), "reused": False}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--stop-after-s", type=int, default=12600)
    ap.add_argument("--home-cap-gb", type=float, default=13.0)
    args = ap.parse_args(argv)

    root = Path.cwd()
    out = args.out
    if out.exists() and any(out.iterdir()):
        print(f"refusing to overwrite {out}")
        return 0
    out.mkdir(parents=True, exist_ok=True)

    from parc.data.sessions import load_race_configs

    races = sorted((r for r in load_race_configs(root / "config" / "races").values() if r.year in BUILD_YEARS),
                   key=lambda r: (r.year, r.round))
    ids = [r.race_id for r in races]
    py = os.environ.get("PY") or sys.executable
    t0 = time.time()
    deadline = t0 + HARD_STOP_S
    stop_new = t0 + args.stop_after_s
    cap = args.home_cap_gb * 1e9
    progress = (out / "progress.jsonl").open("a", encoding="utf-8")

    def task(rid: str) -> dict:
        if time.time() > stop_new:
            row = {"race_id": rid, "outcome": "not_started", "detail": "time budget"}
        elif home_bytes() > cap:
            row = {"race_id": rid, "outcome": "not_started", "detail": "home cap reached"}
        else:
            row = build_race(py, root, rid, deadline)
        progress.write(json.dumps(row) + "\n")
        progress.flush()
        return row

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        rows = list(ex.map(task, ids))

    counts = Counter(r["outcome"] for r in rows)
    summary = {
        "races_listed": len(ids),
        "built": counts["built"],
        "refused": counts["refused"],
        "missing": counts["missing"],
        "error": counts["error"],
        "not_started": counts["not_started"],
        "reused_existing": sum(1 for r in rows if r.get("reused")),
        "home_gb_at_end": round(home_bytes() / 1e9, 2),
        "elapsed_min": round((time.time() - t0) / 60, 1),
        "races": rows,
    }
    (out / "build_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "races"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
