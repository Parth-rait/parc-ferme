"""Write config/world/rules_compiled.json and its sha256 from the rules bundle (W2 T3).

Usage: python3 scripts/rules/compile_rules.py --on 2026-10-19 [--event ID] [--bundle P] [--out P] [--hash-out P]
       python3 scripts/rules/compile_rules.py --on 2026-10-19 --event ID --only-run-inputs --run-inputs-out P
The date is an input (no clock is read). Same inputs, same bytes.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from parc.lab.rules_compile import (  # noqa: E402
    compile_open_candidates,
    compile_run_inputs,
    compile_rules,
    compiled_sha256,
    render_compiled,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=str(REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"))
    ap.add_argument("--on", required=True, help="date the rules are in force, YYYY-MM-DD")
    ap.add_argument("--event", default=None)
    ap.add_argument("--out", default=str(REPO / "config/world/rules_compiled.json"))
    ap.add_argument("--hash-out", default=str(REPO / "config/world/rules_compiled.sha256"))
    ap.add_argument(
        "--candidates-out", default=None, help="also write the OPEN-candidates file here"
    )
    ap.add_argument(
        "--run-inputs-out",
        default=None,
        help="also write the owner assumptions and the --event file as run inputs for the World here",
    )
    ap.add_argument(
        "--only-run-inputs",
        action="store_true",
        help="write only the --run-inputs-out file (leave rules_compiled.json and its hash alone)",
    )
    ap.add_argument("--assumptions", default=str(REPO / "config/rules/2026/assumptions.yaml"))
    a = ap.parse_args()
    if not a.only_run_inputs:
        text = render_compiled(compile_rules(a.bundle, on=date.fromisoformat(a.on), event=a.event))
        out, hout = Path(a.out), Path(a.hash_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        hout.write_text(f"{compiled_sha256(text)}  {out.name}\n", encoding="utf-8")
        print(f"{compiled_sha256(text)}  {out}")
    if a.run_inputs_out:
        if not a.event:
            ap.error("--run-inputs-out needs --event")
        event_file = Path(a.bundle).parent / "events" / f"{a.event}.yaml"
        itext = render_compiled(
            compile_run_inputs(
                a.bundle, a.assumptions, event_file, on=date.fromisoformat(a.on), event=a.event
            )
        )
        Path(a.run_inputs_out).write_text(itext, encoding="utf-8")
        print(f"{compiled_sha256(itext)}  {a.run_inputs_out}")
    if a.candidates_out:
        ctext = render_compiled(compile_open_candidates(a.bundle, on=date.fromisoformat(a.on)))
        Path(a.candidates_out).write_text(ctext, encoding="utf-8")
        print(f"{compiled_sha256(ctext)}  {a.candidates_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
