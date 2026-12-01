"""Compile the rules bundle for the World (W2 T3): canonical JSON, deterministic, hashed.

The World never parses YAML. It reads config/world/rules_compiled.json, whose sha256 goes into the export
manifest's config_hashes.rules. OPEN values stay null in the compiled file; they are never filled from
candidates. The file records the date and event it was compiled for, because rules are dated.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from parc.lab.rules_bundle import (
    RACE_SCOPES,
    _candidate,
    _in_force,
    _load_event,
    load_bundle_entries,
    load_owner_assumptions,
)

COMPILED_SCHEMA = "parc.rules-compiled/1"


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def compile_rules(
    path: str | Path, *, on: date, event: str | None = None, events_dir: str | Path | None = None
) -> dict[str, Any]:
    path = Path(path)
    event_doc = _load_event(event, Path(events_dir) if events_dir else path.parent / "events")
    chosen: dict[str, list[dict[str, Any]]] = {}
    for e in load_bundle_entries(path):
        if _in_force(e, on):
            chosen.setdefault(e["rule_id"], []).append(e)
    if event_doc:
        for e in event_doc.get("entries") or []:
            if _in_force(e, on):
                chosen[e["rule_id"]] = [e]
    rules: dict[str, Any] = {}
    for rid in sorted(chosen):
        found = chosen[rid]
        if len(found) > 1:
            raise ValueError(f"rule {rid}: {len(found)} entries in force on {on.isoformat()}")
        e = found[0]
        rules[rid] = {
            "article": e.get("article"),
            "effective_from": None if e.get("effective_from") is None else str(e["effective_from"]),
            "effective_to": None if e.get("effective_to") is None else str(e["effective_to"]),
            "pdf_page": (e.get("source") or {}).get("pdf_page"),
            "scope": e.get("scope"),
            "source_sha256": (e.get("source") or {}).get("sha256"),
            "status": e["status"],
            "value": e.get("value") if e["status"] != "OPEN" else None,
        }
    open_ids = sorted(r for r, v in rules.items() if v["status"] == "OPEN")
    assumed = sorted(r for r, v in rules.items() if v["status"] == "ASSUMED")
    return {
        "assumed_rule_ids": assumed,
        "bundle_sha256": _sha(path.read_bytes()),
        "event": event,
        "on": on.isoformat(),
        "open_rule_ids": open_ids,
        "rule_correct": not open_ids and not assumed,
        "rules": rules,
        "scopes_used": list(RACE_SCOPES),
        "schema": COMPILED_SCHEMA,
    }


def render_compiled(doc: dict[str, Any]) -> str:
    """Canonical text: sorted keys, no whitespace, UTF-8, one trailing newline."""
    return (
        json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        + "\n"
    )


def compiled_sha256(text: str) -> str:
    return _sha(text.encode("utf-8"))


def compile_open_candidates(path: str | Path, *, on: date) -> dict[str, Any]:
    """FIA text candidates of the OPEN entries in force, for allow-open World runs only.

    These are NOT rules: an OPEN rule is not decided. A run that uses one is not rule-correct. The file is
    separate from rules_compiled.json so that the rules file never holds an OPEN value.
    """
    path = Path(path)
    candidates: dict[str, Any] = {}
    for e in load_bundle_entries(path):
        if _in_force(e, on) and e["status"] == "OPEN":
            cand = _candidate(e)
            if cand is not None:
                candidates[e["rule_id"]] = cand
    return {
        "bundle_sha256": _sha(path.read_bytes()),
        "candidates": dict(sorted(candidates.items())),
        "on": on.isoformat(),
        "schema": "parc.rules-open-candidates/1",
        "warning": "NOT RULES: candidates read from FIA text for rules that are still OPEN; any run using one is not rule-correct",
    }


RUN_INPUTS_SCHEMA = "parc.rules-run-inputs/1"
_KEPT = ("article", "decided_by", "decided_on", "reason", "scope", "status", "value")


def _plain(value: Any) -> Any:
    """YAML dates become ISO strings so the document is plain JSON."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def compile_run_inputs(
    bundle_path: str | Path,
    assumptions_path: str | Path,
    event_path: str | Path,
    *,
    on: date,
    event: str | None = None,
) -> dict[str, Any]:
    """The owner's assumptions and one event file as plain JSON for a rules-on World run.

    Every entry here is ASSUMED. The sha256 of each YAML source is recorded so the World can refuse the JSON when a
    source has changed since (it never parses YAML). `event` is the id the caller expects; the file must carry it."""
    bundle_path, assumptions_path, event_path = (
        Path(bundle_path),
        Path(assumptions_path),
        Path(event_path),
    )
    doc = yaml.safe_load(event_path.read_text(encoding="utf-8"))
    event_id = doc.get("event_id") if isinstance(doc, dict) else None
    if not isinstance(event_id, str) or (event is not None and event_id != event):
        raise ValueError(f"{event_path}: event_id {event_id!r} is not {event!r}")
    event_entries: dict[str, Any] = {}
    for e in doc.get("entries") or []:
        if not _in_force(e, on):
            continue
        rid = e["rule_id"]
        if rid in event_entries:
            raise ValueError(
                f"{event_path}: {rid} appears more than once in force on {on.isoformat()}"
            )
        if e.get("status") != "ASSUMED" or e.get("value") is None:
            raise ValueError(f"{event_path}: {rid} must be ASSUMED with a value")
        event_entries[rid] = {k: _plain(e[k]) for k in _KEPT if k in e}
    owner = load_owner_assumptions(assumptions_path)
    return {
        "applies_reduced_recharge": bool(doc.get("applies_reduced_recharge")),
        "assumptions": {
            rid: {k: _plain(v[k]) for k in _KEPT if k in v} for rid, v in sorted(owner.items())
        },
        "event": event_id,
        "event_entries": dict(sorted(event_entries.items())),
        "on": on.isoformat(),
        "schema": RUN_INPUTS_SCHEMA,
        "sources": {
            "assumptions_sha256": _sha(assumptions_path.read_bytes()),
            "bundle_sha256": _sha(bundle_path.read_bytes()),
            "event_sha256": _sha(event_path.read_bytes()),
        },
    }
