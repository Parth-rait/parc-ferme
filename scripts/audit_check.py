"""Judge a dependency audit (PLAN_TRACK_A.md A7, "CI gate"): a known vulnerability in a running
dependency fails the build unless docs/DECISIONS.md accepts it, with a reason.

    pip-audit -r requirements.txt --no-deps --disable-pip -f json -o pip.json
    python scripts/audit_check.py pip pip.json
    (cd ui && npm audit --omit=dev --json > ../npm.json)      # npm exits 1 on findings; the JSON is what is read
    python scripts/audit_check.py npm npm.json

An acceptance is one line of docs/DECISIONS.md, which a person writes after reading the advisory:

    ACCEPTED-VULN: GHSA-xxxx-xxxx-xxxx  why this does not reach a running path, and when to revisit

The ID may be the advisory's GHSA, CVE or PYSEC id. A line with no reason after the id does not count.
Exit 0: nothing found, or every finding accepted. Exit 1: at least one finding not accepted.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_ACCEPT = re.compile(r"^[ \t>*-]*ACCEPTED-VULN:[ \t]*(\S+)[ \t]+(\S.*)$", re.M)


def accepted_ids(decisions: Path) -> set[str]:
    if not Path(decisions).is_file():
        return set()
    return {
        m.group(1).upper() for m in _ACCEPT.finditer(Path(decisions).read_text(encoding="utf-8"))
    }


def pip_findings(doc: dict) -> list[tuple[str, set[str]]]:
    """[(label, {ids})] for every vulnerability pip-audit lists."""
    out = []
    for dep in doc.get("dependencies", []):
        for v in dep.get("vulns", []):
            ids = {str(v["id"]).upper(), *(str(a).upper() for a in v.get("aliases", []))}
            out.append((f"{dep['name']} {dep.get('version', '?')}: {v['id']}", ids))
    return out


def npm_findings(doc: dict) -> list[tuple[str, set[str]]]:
    out = []
    for name, vuln in (doc.get("vulnerabilities") or {}).items():
        for via in vuln.get("via", []):
            if not isinstance(via, dict):  # a string names another package's entry: derivative
                continue
            url = str(via.get("url", ""))
            ids = {url.rstrip("/").rsplit("/", 1)[-1].upper()} if url else set()
            if via.get("source") is not None:
                ids.add(str(via["source"]).upper())
            out.append((f"{name}: {via.get('title', url)} ({vuln.get('severity', '?')})", ids))
    return out


def judge(findings: list[tuple[str, set[str]]], accepted: set[str]) -> list[str]:
    return [label for label, ids in findings if not (ids & accepted)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("kind", choices=["pip", "npm"])
    ap.add_argument("report", type=Path, help="the audit's JSON output")
    ap.add_argument("--decisions", type=Path, default=ROOT / "docs" / "DECISIONS.md")
    args = ap.parse_args(argv)
    try:
        doc = json.loads(args.report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"AUDIT REFUSED: cannot read {args.report}: {exc}")
        return 2
    findings = (pip_findings if args.kind == "pip" else npm_findings)(doc)
    bad = judge(findings, accepted_ids(args.decisions))
    print(
        f"{args.kind} audit: {len(findings)} finding(s), {len(findings) - len(bad)} accepted in {args.decisions.name}"
    )
    for label in bad:
        print(f"  NOT ACCEPTED: {label}")
    if bad:
        print("Add `ACCEPTED-VULN: <id> <reason>` to docs/DECISIONS.md, or update the dependency.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
