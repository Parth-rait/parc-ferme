"""Watch HPC World races for stalls, then write one compact report.

Every --interval seconds it reads a progress signature for each run (job state, newest sample time and lap
across the run's trace files). Only the previous signature is kept, in memory; nothing intermediate is written.
If a RUNNING job's signature is unchanged on two consecutive checks, it prints STALL and exits 2.
When every job has left the queue, it writes the compact report (verdict checks, finishing order, laps,
pit stops, stuck_car findings) to --report and prints it.

Usage:
  python3 scripts/hpc/watch_progress.py --jobs 18800,18801 --names w3gate_hpc2_s1,w3gate_hpc2_s2 \
      --report outputs/w3_gate/hpc2_report.json [--interval 600]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

HOST = "parth.rait.pg26@10.1.45.201"
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", HOST]

# Runs on the login node (light: reads file tails and small JSON only)
PROBE = r"""
import glob, json, os, re, subprocess, sys
jobs, names = sys.argv[1].split(","), sys.argv[2].split(",")
q = subprocess.run(["squeue", "-h", "-j", ",".join(jobs), "-o", "%i %T"], capture_output=True, text=True).stdout
states = dict(l.split() for l in q.splitlines() if l.strip())
out = {"states": states, "runs": {}}
for n in names:
    d = os.path.expanduser(f"~/f1/outputs/{n}")
    sig = []
    for f in sorted(glob.glob(d + "/traces/*.json*")):
        with open(f, "rb") as fh:
            fh.seek(max(0, os.path.getsize(f) - 6000)); tail = fh.read().decode("utf-8", "replace")
        m = re.findall(r'\["w-[^"]*","([A-Z0-9]+)",(\d+),([0-9.]+),(\d+)', tail)
        if m: sig.append((m[-1][0], m[-1][2], m[-1][3]))
    out["runs"][n] = {"signature": sig, "done": os.path.exists(d + "/manifest.json"),
                      "verdict": os.path.exists(d + ".verdict.json")}
print(json.dumps(out))
"""

REPORT = r"""
import collections, json, os, sys
rep = {}
for n in sys.argv[1].split(","):
    d = os.path.expanduser(f"~/f1/outputs/{n}"); r = {}
    v = d + ".verdict.json"
    if os.path.exists(v):
        vd = json.load(open(v)); r["verdict"] = vd.get("verdict")
        r["checks"] = {c["id"]: [c["status"], c["detail"][:160]] for c in vd.get("checks", [])}
    lp = d + "/laps.json"
    if os.path.exists(lp):
        laps = json.load(open(lp)); last = {}
        for x in laps:
            if x["lap_number"] >= last.get(x["driver_id"], {}).get("lap_number", -1): last[x["driver_id"]] = x
        order = sorted(last.values(), key=lambda x: (-x["lap_number"], x.get("lap_end_time_s") or x.get("elapsed_time_s") or 0))
        r["classification"] = [[x["driver_id"], x["lap_number"]] for x in order]
        r["stops"] = {k: [x["lap_number"] for x in laps if x["driver_id"] == k and x.get("pit_in")] for k in last}
    ps = d + "/pit_stops.json"
    if os.path.exists(ps):
        doc = json.load(open(ps)); stops = doc.get("stops") or doc.get("pit_stops") or []
        losses = [s.get("loss_s") or (s.get("loss") or {}).get("total_s") for s in stops]
        r["pit_loss_s"] = [round(x, 2) for x in losses if isinstance(x, (int, float))]
    sc = os.path.join(d, "stuck_cars.json")
    if os.path.exists(sc):
        r["stuck_cars"] = json.load(open(sc))
    rep[n] = r
print(json.dumps(rep))
"""


def remote(script: str, *args: str) -> dict:
    res = subprocess.run(
        [*SSH, "python3", "-", *args], input=script, capture_output=True, text=True, timeout=300
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip()[-400:])
    return json.loads(res.stdout.strip().splitlines()[-1])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--names", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--interval", type=int, default=600)
    a = ap.parse_args()
    prev: dict | None = None
    unchanged = 0
    while True:
        try:
            p = remote(PROBE, a.jobs, a.names)
        except Exception as exc:  # a network blip is not a stall; try again next interval
            print(f"probe failed: {exc}", flush=True)
            time.sleep(a.interval)
            continue
        running = [j for j, s in p["states"].items() if s == "RUNNING"]
        if not p["states"]:
            break
        sig = {n: r["signature"] for n, r in p["runs"].items()}
        if running and prev is not None and sig == prev:
            unchanged += 1
            if unchanged >= 2:
                print(
                    f"STALL: no progress in two checks ({2 * a.interval} s); states {p['states']}; last {sig}",
                    flush=True,
                )
                return 2
        else:
            unchanged = 0
        prev = sig
        time.sleep(a.interval)
    rep = remote(REPORT, a.names)
    with open(a.report, "w") as fh:
        json.dump(rep, fh, indent=1)
    print(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
