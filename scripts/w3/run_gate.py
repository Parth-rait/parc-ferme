"""W3 exit gate: run every audit on a race-export directory and write the JSON verdict.

  uv run --extra lab --extra optim python scripts/w3/run_gate.py EXPORT_DIR VERDICT.json [--cars 12]

Exit 0 on PASS, 1 on FAIL. Refuses to overwrite an existing verdict file."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from parc.world.w3_gate import run_gate


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("export_dir", type=Path)
    ap.add_argument("verdict", type=Path)
    ap.add_argument("--cars", type=int, default=12)
    ap.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="where the parquet conversion goes (default: a temp dir)",
    )
    a = ap.parse_args()
    if a.verdict.exists():
        print(f"{a.verdict} exists; this script never overwrites", file=sys.stderr)
        return 2
    verdict = run_gate(a.export_dir, cars=a.cars, work_dir=a.work_dir)
    a.verdict.write_text(json.dumps(verdict, indent=1) + "\n", encoding="utf-8")
    for c in verdict["checks"]:
        print(f"{c['status']:8s} {c['id']}: {c['detail'][:150]}")
    print(verdict["verdict"])
    return 0 if verdict["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
