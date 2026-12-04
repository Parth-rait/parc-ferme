"""W4: collect the per-circuit results table from the generated packs and the race outputs under outputs/w4/.

  .venv/bin/python scripts/w4/summarise.py          (after: python -m parc.world.track_gen; pytest tests/world/test_w4_*.py)

Writes outputs/w4/w4_results.json. Reads only; the checks themselves are the tests.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from tests.world.test_w4_tracks import centreline, closed_length, load, segments_cross  # noqa: E402

CONFIG = json.loads((REPO / "config/world/w4_circuits.json").read_text(encoding="utf-8"))
NODE = ["node", "--disable-warning=THREE_CJS_DEPRECATED", "--import", "tsx"]


def main() -> None:
    rows = []
    for cfg in CONFIG["circuits"] + CONFIG["reference_circuits"]:
        tid = cfg["id"]
        doc = load(tid)
        xz = centreline(doc)
        measured = closed_length(xz)
        official = cfg["official_length_m"]
        alt = {str(a): round((measured - a) / a * 100, 2) for a in cfg.get("alternative_official_lengths_m", [])}
        w = np.array([s["w"] for s in doc["samples"]])
        pit = doc["pitLane"]
        proc = subprocess.run(
            [*NODE, "scripts/parc/verify-track-pack.ts", tid, str(official)],
            cwd=REPO / "world",
            capture_output=True,
            text=True,
            timeout=300,
        )
        ver = json.loads([ln for ln in proc.stdout.splitlines() if ln.startswith("{")][-1])
        laps = {}
        for car in ("lc26", "f12026-car"):
            p = REPO / f"outputs/w4/{tid}_{car}/race.json"
            if p.exists():
                c = json.loads(p.read_text())["cars"][0]
                laps[car] = {
                    "lap_times_s": [x / 1000 for x in c["lap_times_ms"]],
                    "incidents": c["incidents"],
                    "retired": c["retired"],
                    "clean": c["retired"] is False and not any(
                        c["incidents"][k] for k in ("off_tracks", "barrier_hits", "contacts", "spins", "stuck_recoveries", "marshal_recoveries", "mistakes")
                    ),
                }
        gen = tid != "rwanda_official_short"
        rows.append(
            {
                "id": tid,
                "generated": gen,
                "measured_length_m": round(measured, 1),
                "official_length_m": official,
                "official_status": cfg["official_status"],
                "length_diff_pct": round((measured - official) / official * 100, 2),
                "length_diff_pct_vs_alternative_official": alt,
                "built_spline_length_m": ver["splineLengthM"],
                "samples": len(xz),
                "closed": True,
                "self_intersections": len(segments_cross(xz)),
                "width_m_min_median_max": [round(float(w.min()), 1), round(float(np.median(w)), 1), round(float(w.max()), 1)],
                "share_of_lap_narrower_than_12m_pct": round(float((w < 12).mean() * 100), 1),
                "turns": len(doc["turns"]),
                "pit_entry_s": pit["entryS"],
                "pit_exit_s": pit["exitS"],
                "pit_bypass_m": round(doc["metadata"]["lengthMeters"] - pit["entryS"] + pit["exitS"], 1),
                "pit_lane_length_m": pit.get("laneLengthM"),
                "pit_speed_limit_kph": pit.get("speedLimit", {}).get("kph"),
                "world_checks_ok": ver["ok"],
                "world_checks_failed": [c["name"] for c in ver["checks"] if not c["ok"]],
                "clean_lap": laps,
                "licence": "LGPL-3.0 (TUMFTM data, notice kept, generated, not committed)" if gen else cfg["licence"],
            }
        )
    out = REPO / "outputs/w4/w4_results.json"
    out.write_text(json.dumps({"schema": "parc.w4-results/1", "circuits": rows}, indent=1) + "\n", encoding="utf-8")
    for r in rows:
        print(r["id"], r["measured_length_m"], r["length_diff_pct"], r["self_intersections"], r["width_m_min_median_max"], r["share_of_lap_narrower_than_12m_pct"], {k: v["clean"] for k, v in r["clean_lap"].items()})


if __name__ == "__main__":
    main()
