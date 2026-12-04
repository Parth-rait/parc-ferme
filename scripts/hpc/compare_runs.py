"""Same-seed replay check: are two World race exports of the same inputs identical?

Every export file except manifest.json must be byte-identical (sha256). In manifest.json only the run-specific
provenance (wall-clock, host, job) may differ; every other key must be equal. Prints one line per file and
exits 0 when the runs are identical, 1 otherwise. Run it on the machine that holds both folders.

Usage: python3 scripts/hpc/compare_runs.py RUN_A RUN_B [--report OUT.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

# manifest keys that legitimately differ between two runs of the same inputs (when and where it ran)
RUN_SPECIFIC = {"provenance", "exporter", "run_linkage"}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def first_diff(a: Path, b: Path) -> str:
    with a.open("rb") as fa, b.open("rb") as fb:
        off = 0
        while True:
            ca, cb = fa.read(1 << 16), fb.read(1 << 16)
            if ca != cb:
                i = next(
                    (k for k in range(min(len(ca), len(cb))) if ca[k] != cb[k]),
                    min(len(ca), len(cb)),
                )
                return f"first byte difference at offset {off + i}: {ca[max(0, i - 60) : i + 60]!r}"
            if not ca:
                return "identical"
            off += len(ca)


def compare(a: Path, b: Path) -> dict:
    fa = {p.relative_to(a).as_posix() for p in a.rglob("*") if p.is_file()}
    fb = {p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file()}
    rows: dict[str, str] = {}
    for rel in sorted(fa | fb):
        if rel not in fa or rel not in fb:
            rows[rel] = "missing in " + ("A" if rel not in fa else "B")
        elif rel == "manifest.json":
            ma, mb = (json.loads((x / rel).read_text()) for x in (a, b))
            diff = sorted(
                k for k in set(ma) | set(mb) if k not in RUN_SPECIFIC and ma.get(k) != mb.get(k)
            )
            rows[rel] = (
                "identical (run-specific keys ignored)" if not diff else f"differs in {diff}"
            )
        elif sha(a / rel) == sha(b / rel):
            rows[rel] = "identical"
        else:
            rows[rel] = first_diff(a / rel, b / rel)
    ok = all(v.startswith("identical") for v in rows.values())
    return {"run_a": str(a), "run_b": str(b), "identical": ok, "files": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_a", type=Path)
    ap.add_argument("run_b", type=Path)
    ap.add_argument("--report", type=Path)
    a = ap.parse_args()
    rep = compare(a.run_a, a.run_b)
    for k, v in rep["files"].items():
        print(f"{k:32s} {v}")
    print("REPLAY IDENTICAL" if rep["identical"] else "REPLAY DIFFERS")
    if a.report:
        a.report.write_text(json.dumps(rep, indent=1))
    return 0 if rep["identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
