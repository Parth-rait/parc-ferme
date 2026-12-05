#!/usr/bin/env python3
"""W6 World corpus generator: plan the races of a spec, or run them through the World's exporter.

  python scripts/w6_make_corpus.py plan --phase pilot|full [--spec config/lab/w6_corpus_spec.json]
  python scripts/w6_make_corpus.py run  --phase pilot|full --outdir DIR [--only RUN_ID] [--limit N] [--dry-run]

`run` writes each race to DIR/<run_id>/ : inputs/ (pit plan, events, field, request), export/ (the exporter's files),
timing.json (wall clock and the exporter's progress lines) and w6_run.json (the run manifest, written last).
A run directory with w6_run.json is complete and is never touched again (it is skipped). A partial directory is moved
aside to <run_id>.partial, never deleted. DIR/index.jsonl is appended to, never rewritten.

Runs on the HPC only (scripts/hpc/w6_pilot_job.sbatch, scripts/hpc/w6_corpus_job.sbatch). CLAUDE.md invariant 6: every
figure from a run is MODELLED.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from parc.runs.w6_corpus import (  # noqa: E402
    build_race_args,
    crash_summary,
    load_json,
    make_run_plan,
    prepare_run_dir,
    write_run_inputs,
)

SPEC_DEFAULT = REPO / "config" / "lab" / "w6_corpus_spec.json"
FIELD_DEFAULT = REPO / "config" / "world" / "field_2026.json"
NODE = ["node", "--disable-warning=THREE_CJS_DEPRECATED", "--import", "tsx", "scripts/parc/race-export.ts"]


def sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def cmd_plan(args: argparse.Namespace) -> int:
    spec = load_json(args.spec)
    for run in make_run_plan(spec, args.phase):
        print(json.dumps(run, sort_keys=True))
    return 0


def run_one(run: dict, spec: dict, field: dict, outdir: Path, dry_run: bool) -> str:
    run_dir = outdir / run["run_id"]
    state = prepare_run_dir(run_dir)
    if state == "complete":
        return "skipped (complete)"
    if dry_run:
        return "would run"
    run_dir.mkdir(parents=True, exist_ok=False)
    paths = write_run_inputs(run, spec, run_dir, field)
    argv = NODE + build_race_args(run, paths)
    env = dict(os.environ, OMP_NUM_THREADS="1")
    start = time.monotonic()
    progress: list[list] = []
    with open(run_dir / "race_export.stdout.txt", "w") as log:
        proc = subprocess.Popen(argv, cwd=REPO / "world", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        assert proc.stdout is not None
        for line in proc.stdout:
            log.write(line)
            if "lap" in line.lower():
                progress.append([round(time.monotonic() - start, 2), line.strip()[:120]])
        code = proc.wait()
    wall = round(time.monotonic() - start, 2)
    (run_dir / "timing.json").write_text(json.dumps({"wall_s": wall, "exit_code": code, "progress": progress}, indent=2) + "\n")

    export = run_dir / "export"
    manifest: dict = {"run_id": run["run_id"], "status": "failed" if code != 0 else "finished"}
    if code == 0 and (export / "race.json").exists():
        race = load_json(export / "race.json")
        exp_manifest = load_json(export / "manifest.json")
        manifest["crash"] = crash_summary(race, spec["crash_handling"]["unstable_if_retired_over"])
        manifest["unstable"] = manifest["crash"]["unstable"]
        manifest["export_manifest"] = {
            k: exp_manifest.get(k) for k in ("world_commit", "world_manifest_hash", "config_hashes", "seed", "exporter", "track_id")
        }
        manifest["export_files"] = {p.name: sha256_file(p) for p in sorted(export.glob("*.json"))}
        manifest["input_files"] = {p.name: sha256_file(p) for p in sorted((run_dir / "inputs").glob("*.json"))}
    manifest.update(
        {
            "schema": "parc.w6-run/1",
            "corpus_id": run["corpus_id"],
            "phase": run["phase"],
            "role": run["role"],
            "circuit": run["circuit"],
            "laps": run["laps"],
            "cars": run["cars"],
            "seed": run["seed"],
            "cell": run["cell"],
            "damage": run["damage"],
            "origin": "world",
            "provenance": "MODELLED",
            "caveat": "World simulation of fictional drivers (ASSUMED driver and tyre settings). Not real data; never pooled with OpenF1.",
            "exit_code": code,
            "argv": argv,
            "timing_file": "timing.json",
        }
    )
    (run_dir / "w6_run.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    with open(outdir / "index.jsonl", "a") as idx:
        idx.write(json.dumps({"run_id": run["run_id"], "status": manifest["status"], "circuit": run["circuit"], "seed": run["seed"], "cell": run["cell"], "unstable": manifest.get("unstable")}, sort_keys=True) + "\n")
    return f"{manifest['status']} in {wall} s"


def cmd_run(args: argparse.Namespace) -> int:
    spec = load_json(args.spec)
    field = load_json(args.field)
    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    runs = make_run_plan(spec, args.phase)
    if args.only:
        runs = [r for r in runs if r["run_id"] == args.only]
    if args.limit is not None:
        runs = runs[: args.limit]
    failures = 0
    for run in runs:
        result = run_one(run, spec, field, outdir, args.dry_run)
        print(f"{run['run_id']}  {run['circuit']:<20} laps {run['laps']:>3} seed {run['seed']}  {result}", flush=True)
        if result.startswith("failed"):
            failures += 1
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run"):
        p = sub.add_parser(name)
        p.add_argument("--phase", choices=["pilot", "full"], required=True)
        p.add_argument("--spec", default=str(SPEC_DEFAULT))
        if name == "run":
            p.add_argument("--field", default=str(FIELD_DEFAULT))
            p.add_argument("--outdir", required=True)
            p.add_argument("--only", default=None)
            p.add_argument("--limit", type=int, default=None)
            p.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    return cmd_plan(args) if args.cmd == "plan" else cmd_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
