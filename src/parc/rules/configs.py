"""Season and event rule files, and the one way to mark a rule CITED (A3; CLAUDE.md invariants 1, 8).

A rule file is `config/events/<year>/season.yaml` or `config/events/<year>/<event>.yaml`, holding
`items: {name: RuleItem}`. Every item starts `ASSUMED`. Only `parc.rules.approval.approve`, run by
a person from the command line, makes one `CITED`, and it writes an audit line to
`config/events/approvals.log`. `load_rule_config` refuses a CITED item with no such line, so a
hand-edited file cannot reach CITED. `parc.rules` imports only `parc.core`; this module needs
nothing from it yet.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

DEFAULT_ROOT = Path("config/events")


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def parse_when(text: str) -> date | datetime:
    """An ISO date (`2024-07-31`, start of that day UTC) or an ISO date-time with an offset."""
    text = text.strip()
    if len(text) == 10:
        return date.fromisoformat(text)
    return datetime.fromisoformat(text)


def instant(when: date | datetime) -> datetime:
    """The moment a date or date-time means: a date is 00:00 UTC; a date-time must carry an offset."""
    if isinstance(when, datetime):
        if when.tzinfo is None or when.utcoffset() is None:
            raise ValueError(f"{when.isoformat()} has no time zone: give an offset such as +00:00")
        return when
    return datetime(when.year, when.month, when.day, tzinfo=UTC)


class RuleCitation(_Frozen):
    doc: str
    article: str
    issue: int | str
    effective_date: datetime | date

    @field_validator("effective_date", mode="before")
    @classmethod
    def _parse_effective(cls, v):
        return parse_when(v) if isinstance(v, str) else v

    @field_validator("effective_date", mode="after")
    @classmethod
    def _effective_is_aware(cls, v):
        instant(v)  # a naive date-time raises
        return v


class RuleItem(_Frozen):
    value: int | float | str
    unit: str
    status: Literal["ASSUMED", "CITED"]
    citation: RuleCitation | None = None
    source_hint: str | None = None
    approved_by: str | None = None
    approved_on: date | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _cited_has_a_person_and_citation(self) -> RuleItem:
        if self.status == "CITED":
            if not (self.approved_by and self.approved_by.strip()):
                raise ValueError("a CITED rule names the person who approved it")
            if not (self.note and self.note.strip()):
                raise ValueError("a CITED rule carries the approver's note")
            if self.approved_on is None:
                raise ValueError("a CITED rule carries its approval date")
            if self.citation is None:
                raise ValueError("a CITED rule carries its citation (doc, article, issue, date)")
        return self


class RuleItems(_Frozen):
    items: dict[str, RuleItem]


def read_items(path: Path) -> dict[str, RuleItem]:
    """Parse one rule file with no audit check (used by `approve`, which makes the audit line)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return RuleItems.model_validate(data).items


def approval_key(root: Path, path: Path) -> str:
    """The path as the audit log records it: relative to the config root, with forward slashes."""
    return Path(path).relative_to(Path(root)).as_posix()


def item_hash(item: RuleItem) -> str:
    """sha256 of the canonical JSON of the approved fields: value, unit, citation, approver,
    approval date and note. The audit line stores it, so a later hand edit of any of them fails."""
    body = {
        "value": item.value,
        "unit": item.unit,
        "citation": item.citation.model_dump(mode="json") if item.citation else None,
        "approved_by": item.approved_by,
        "approved_on": item.approved_on.isoformat() if item.approved_on else None,
        "note": item.note,
    }
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _logged_approvals(root: Path) -> dict[tuple[str, str], str | None]:
    """(path key, item) -> the hash on the LATEST log line for it (None if that line has none)."""
    log = Path(root) / "approvals.log"
    if not log.is_file():
        return {}
    latest: dict[tuple[str, str], str | None] = {}
    for line in log.read_text(encoding="utf-8").splitlines():
        cols = line.split("\t")
        if len(cols) >= 3:
            latest[(cols[1], cols[2])] = cols[5] if len(cols) >= 6 else None
    return latest


def _read_checked(path: Path, root: Path) -> dict[str, RuleItem]:
    items = read_items(path)
    cited = [name for name, it in items.items() if it.status == "CITED"]
    if cited:
        logged = _logged_approvals(root)
        key = approval_key(root, path)
        for name in cited:
            if (key, name) in logged and logged[(key, name)] != item_hash(items[name]):
                raise ValueError(
                    f"{name!r} in {path} does not match its latest approval line in "
                    f"{Path(root) / 'approvals.log'}: it was changed after approval; approve it "
                    "again with python -m parc.rules.approval, do not edit the file by hand"
                )
            if (key, name) not in logged:
                raise ValueError(
                    f"{name!r} in {path} is CITED but {Path(root) / 'approvals.log'} has no "
                    f"approval line for {key} {name}: approve it with python -m "
                    "parc.rules.approval, do not edit the file by hand"
                )
    return items


def load_rule_config(year: int, event: str | None, root: Path = DEFAULT_ROOT) -> RuleItems:
    """The season file overlaid with the event file where one exists (an event item replaces the
    season item of the same name). A missing season file is an error."""
    season_path = Path(root) / str(year) / "season.yaml"
    if not season_path.is_file():
        raise FileNotFoundError(f"no season rule file for {year}: expected {season_path}")
    items = _read_checked(season_path, root)
    if event is not None:
        event_path = Path(root) / str(year) / f"{event}.yaml"
        if event_path.is_file():
            items = {**items, **_read_checked(event_path, root)}
    return RuleItems(items=items)
