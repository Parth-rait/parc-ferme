"""The one way to mark a rule CITED: `python -m parc.rules.approval approve ...` (invariant 8).

A person runs this from the command line. Nothing else in `src/` may import it (an import-linter
contract and an AST test in tests/rules/test_approval.py enforce that), so no tool or agent can
reach it.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

from parc.rules.configs import (
    RuleCitation,
    RuleItem,
    approval_key,
    instant,
    item_hash,
    parse_when,
    read_items,
)


def approve(
    path: Path,
    item: str,
    approver: str,
    note: str,
    citation: RuleCitation,
    *,
    in_force_by: datetime,
) -> None:
    """Mark one `ASSUMED` item `CITED`, for a person to run (never exposed to an agent or tool).
    Rewrites the file with the other items unchanged and appends an audit line to the
    `approvals.log` beside the config tree (`<root>/approvals.log`, root = the path's grandparent).
    The audit line is written before the rewritten file replaces the original, so a failure
    cannot leave a CITED item without a log line. The `citation` is required and is stored on the
    item. `in_force_by` (an aware date-time) is the race start the rule must hold at: the season's first
    race for a season file, that event's race start for an event file. A citation whose effective
    date is later was not in force then, and is refused. A date means 00:00 UTC. The audit line
    ends with the sha256 of the approved item (`item_hash`)."""
    path = Path(path)
    started = instant(in_force_by)
    if instant(citation.effective_date) > started:
        raise ValueError(
            f"issue {citation.issue} of {citation.doc!r} took effect "
            f"{citation.effective_date.isoformat()}, after the race start "
            f"{started.isoformat()}: it was not in force then, so it cannot be cited for this "
            "rule"
        )
    if not approver.strip() or not note.strip():
        raise ValueError("approval needs an approver and a note")
    for field, text in (("approver", approver), ("note", note)):
        if "\t" in text or "\n" in text or "\r" in text:
            raise ValueError(f"the {field} must not contain a tab or a newline")
    items = read_items(path)
    if item not in items:
        raise KeyError(f"{item!r} is not a rule in {path}")
    current = items[item]
    if current.status == "CITED":
        raise ValueError(f"{item!r} in {path} is already CITED")
    now = datetime.now(UTC)
    items[item] = current.model_copy(
        update={
            "status": "CITED",
            "approved_by": approver.strip(),
            "approved_on": now.date(),
            "note": note.strip(),
            "citation": citation,
        }
    )
    RuleItem.model_validate(items[item].model_dump())  # the approved item must itself be valid
    out = {"items": {k: v.model_dump(mode="json") for k, v in items.items()}}
    root = path.parent.parent
    line = "\t".join(
        [
            now.isoformat(timespec="seconds"),
            approval_key(root, path),
            item,
            approver.strip(),
            note.strip(),
            item_hash(items[item]),
        ]
    )
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(yaml.safe_dump(out, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with (root / "approvals.log").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def race_start_for(path: Path) -> datetime:
    """The race start a rule file must be in force by, from `<root>/race_starts.yaml` (written by
    scripts/make_race_starts.py): key '<year>' for a season file, '<year>_<event>' for an event
    file. A missing key is refused (2025 is added by hand, by a person, after the freeze)."""
    path = Path(path)
    year, name = path.parent.name, path.stem
    key = year if name == "season" else f"{year}_{name}"
    table = path.parent.parent / "race_starts.yaml"
    if not table.is_file():
        raise FileNotFoundError(f"no race start table {table}: run scripts/make_race_starts.py")
    data = (yaml.safe_load(table.read_text(encoding="utf-8")) or {}).get("starts") or {}
    if key not in data:
        raise ValueError(f"no race start for {key!r} in {table}: add it by hand and say so")
    raw = data[key]
    when = raw if isinstance(raw, datetime) else parse_when(str(raw))
    return instant(when)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m parc.rules.approval")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ap = sub.add_parser("approve", help="mark an ASSUMED rule CITED (a person's decision)")
    ap.add_argument("path", type=Path)
    ap.add_argument("item")
    ap.add_argument("--approver", required=True)
    ap.add_argument("--note", required=True)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--article", required=True)
    ap.add_argument("--issue", required=True)
    ap.add_argument("--effective-date", dest="effective_date", required=True)
    args = parser.parse_args(argv)
    try:
        citation = RuleCitation(
            doc=args.doc,
            article=args.article,
            issue=int(args.issue) if args.issue.isdigit() else args.issue,
            effective_date=parse_when(args.effective_date),
        )
        in_force_by = race_start_for(args.path)
        approve(
            args.path,
            args.item,
            approver=args.approver,
            note=args.note,
            citation=citation,
            in_force_by=in_force_by,
        )
    except (KeyError, ValueError, FileNotFoundError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    print(f"{args.item} in {args.path} is now CITED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
