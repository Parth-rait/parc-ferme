"""Build config/rules/2026/fia-2026-rules-bundle.yaml from the rule inventory (W2 T1, plan section 1).

Reads the audited inventory (config/rules/2026/sources/rule_inventory_v1.json) and the local FIA
SOURCES.json (references/fia/, gitignored), and writes one entry per inventory row.

Status mapping (plan section 1.2):
- inventory status MATCH or DISAGREE (a value was found in the FIA text): SOURCED_UNVERIFIED, value set.
- inventory status OPEN or NOT_FOUND: OPEN, value null, open_question set. The text value, when there is
  one, goes into notes and is not used.
- Nothing is emitted as SOURCED (only the owner promotes) or ASSUMED (no inventory row is an assumption).

Every source sha256 and issue date comes from SOURCES.json at run time, never typed here. The output is
sorted by rule_id and written with fixed formatting, so the same inputs give the same bytes.

Usage: python3 scripts/rules/build_bundle.py [--inventory P] [--sources P] [--out P]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
DEFAULT_INVENTORY = REPO / "config/rules/2026/sources/rule_inventory_v1.json"
DEFAULT_SOURCES = REPO / "references/fia/SOURCES.json"
DEFAULT_OUT = REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"
DEFAULT_CORRECTIONS = REPO / "config/rules/2026/sources/inventory_corrections_v1.json"
ALLOWED_CHANGES = {
    "bundle_status",
    "values",
    "pdf_page",
    "conditions_scope",
    "scope",
    "note",
    "question",
    "application_question",
    "append_note",
}

EFFECTIVE_FROM = "2026-01-01"
EFFECTIVE_NOTE = (
    f"effective_from {EFFECTIVE_FROM} is a GUESS (the LLD 6 example date); "
    "the documents do not state an effective date"
)
QUALIFYING_ONLY = {"RECHARGE_QUALIFYING_FLOOR", "MASS_DISTRIBUTION_QUALIFYING"}
SOURCED_STATUSES = {"MATCH", "DISAGREE"}
OPEN_STATUSES = {"OPEN", "NOT_FOUND"}
MAX_QUOTE_WORDS = 24  # strictly under 25


def load_sources(path: Path) -> dict[str, dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {d["file"]: d for d in doc["documents"]}


def values_map(values: list[dict]) -> dict:
    """Flatten inventory values to {name: value-or-dict}, dropping the name key."""
    out: dict = {}
    for item in values:
        body = {k: v for k, v in item.items() if k != "name"}
        out[item["name"]] = body["value"] if set(body) == {"value"} else body
    return out


def normal_curve() -> dict:
    # C5.2.8(i): 1800 - 5v below 340 km/h, 6900 - 20v from 340 to 345, 0 from 345 (kW, v in km/h).
    return {
        "pieces": [
            {"until_kph": 340, "intercept_kw": 1800, "slope_kw_per_kph": -5},
            {"until_kph": 345, "intercept_kw": 6900, "slope_kw_per_kph": -20},
        ],
        "zero_from_kph": 345,
        "cap_kw": 350,
    }


def overtake_curve() -> dict:
    # C5.2.8(ii): 7100 - 20v below 355 km/h, 0 from 355. The 350 kW ceiling of C5.2.7 is separate.
    return {
        "pieces": [{"until_kph": 355, "intercept_kw": 7100, "slope_kw_per_kph": -20}],
        "zero_from_kph": 355,
        "cap_kw": 350,
    }


CURVES = {"ERSK_CAP_NORMAL": normal_curve, "ERSK_CAP_OVERTAKE": overtake_curve}


def word_count(quote: str) -> int:
    return len(quote.split())


def apply_corrections(rows: list[dict], records: list[dict]) -> list[dict]:
    """Return copies of the inventory rows with the corrections overlay applied; the inventory is not changed.

    A record targets one rule_id, or every row whose article starts with article_prefix. ``append_note``
    adds a note; ``bundle_status`` overrides the status the inventory row would map to.
    """
    out = [dict(r) for r in rows]
    by_id = {r["rule_id"]: r for r in out}
    for rec in records:
        bad = set(rec["changes"]) - ALLOWED_CHANGES
        if bad:
            raise SystemExit(f"{rec['id']}: unknown change field(s) {sorted(bad)}")
        if "rule_id" in rec:
            if rec["rule_id"] not in by_id:
                raise SystemExit(f"{rec['id']}: rule_id {rec['rule_id']} is not in the inventory")
            targets = [by_id[rec["rule_id"]]]
        else:
            targets = [r for r in out if r["article"].startswith(rec["article_prefix"])]
        for row in targets:
            for key, val in rec["changes"].items():
                if key == "append_note":
                    row["_append_notes"] = [*row.get("_append_notes", []), val]
                else:
                    row[key] = val
    return out


def build_entry(row: dict, sources: dict[str, dict]) -> dict:
    rule_id = row["rule_id"]
    doc_path = row["document"]
    name = Path(doc_path).name
    if name not in sources:
        raise SystemExit(f"{rule_id}: {name} is not listed in SOURCES.json")
    meta = sources[name]
    if row.get("document_sha256") != meta["sha256"]:
        raise SystemExit(f"{rule_id}: inventory sha256 differs from SOURCES.json for {name}")

    quote = row.get("quote") or ""
    if word_count(quote) > MAX_QUOTE_WORDS:
        raise SystemExit(f"{rule_id}: quote has {word_count(quote)} words (limit 24)")

    inv_status = row["status"]
    notes: list[str] = []
    if row.get("note"):
        notes.append(str(row["note"]))
    if row.get("quote_note"):
        notes.append(str(row["quote_note"]))
    notes.extend(row.get("_append_notes", []))

    bundle_status = row.get("bundle_status")
    if bundle_status is None:
        bundle_status = "SOURCED_UNVERIFIED" if inv_status in SOURCED_STATUSES else "OPEN"
    application_question = row.get("application_question")

    if bundle_status == "SOURCED_UNVERIFIED":
        status = "SOURCED_UNVERIFIED"
        if rule_id in CURVES:
            value = CURVES[rule_id]()
        else:
            value = values_map(row.get("values", []))
        open_question = None
        world = (row.get("comparisons") or {}).get("world") or {}
        if world.get("value") is not None:
            notes.append(f"World: {world['value']} [{world.get('status', '')}]")
    elif bundle_status == "OPEN":
        status = "OPEN"
        value = None
        open_question = (row.get("question") or "").strip()
        if not open_question:
            # The inventory left the question empty: say so, do not invent one.
            open_question = (
                f"The inventory records no question for {row['article']}; the value is not "
                "transcribed. Owner to decide the value and its use before any run relies on it."
            )
        candidate = [
            v for v in row.get("values", []) if any(k != "name" and v[k] is not None for k in v)
        ]
        if candidate:
            notes.append(
                "FIA text candidate, not used while OPEN: "
                + json.dumps(candidate, sort_keys=True, ensure_ascii=False)
            )
    else:
        raise SystemExit(f"{rule_id}: unknown bundle status {bundle_status!r}")

    notes.append(EFFECTIVE_NOTE)
    return {
        "rule_id": rule_id,
        "article": row["article"],
        "source": {
            "file": doc_path,
            "sha256": meta["sha256"],
            "issue": meta["issue"],
            "issue_date": meta["date"],
            "pdf_page": int(row["pdf_page"]),
        },
        "quote": quote,
        "effective_from": EFFECTIVE_FROM,
        "effective_to": None,
        "scope": row.get("scope") or ("qualifying" if rule_id in QUALIFYING_ONLY else "all"),
        "conditions": {"text": row.get("conditions_scope") or ""},
        "value": value,
        "status": status,
        "open_question": open_question,
        "application_question": application_question,
        "notes": notes,
    }


def build(inventory: Path, sources_path: Path, corrections: Path | None = None) -> list[dict]:
    rows = json.loads(inventory.read_text(encoding="utf-8"))["entries"]
    if corrections is not None:
        rows = apply_corrections(rows, json.loads(corrections.read_text(encoding="utf-8")))
    sources = load_sources(sources_path)
    entries = [build_entry(row, sources) for row in sorted(rows, key=lambda r: r["rule_id"])]
    ids = [e["rule_id"] for e in entries]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate rule_id in the inventory")
    return entries


def render(entries: list[dict]) -> str:
    header = (
        "# 2026 FIA rules bundle (W2). Generated by scripts/rules/build_bundle.py from\n"
        "# config/rules/2026/sources/rule_inventory_v1.json and references/fia/SOURCES.json.\n"
        "# Do not edit by hand. Status: SOURCED_UNVERIFIED until the owner checks it; OPEN values are null.\n"
    )
    body = yaml.safe_dump(
        entries,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=10000,
        indent=2,
    )
    return header + body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--inventory", type=Path, default=DEFAULT_INVENTORY)
    parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--corrections", type=Path, default=DEFAULT_CORRECTIONS)
    args = parser.parse_args(argv)
    entries = build(args.inventory, args.sources, args.corrections)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(entries), encoding="utf-8")
    print(f"wrote {len(entries)} entries to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
