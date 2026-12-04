"""Race start instants from the offline FastF1 cache, with no FastF1 import.

Each cached session folder holds `session_info.ff1pkl`, a plain pickle of `{"version", "data"}`
where `data` is the F1 live-timing SessionInfo: `StartDate` (the session's local wall-clock start,
naive), `GmtOffset` (the circuit's UTC offset that day), `Meeting.Location` and `Type`. The race
start is `StartDate` with `GmtOffset` attached, so the circuit's offset is kept. Nothing is fetched.

2025 is the holdout (D48): it is refused unless docs/FREEZE.md exists.
"""

from __future__ import annotations

import hashlib
import pickle
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import yaml

HOLDOUT_SEASON = 2025
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OVERRIDES = REPO_ROOT / "config" / "events" / "event_slugs.yaml"
DEFAULT_FREEZE = REPO_ROOT / "docs" / "FREEZE.md"
_GATE_HASH = re.compile(r"gate\.yaml[^\n]*?\b([0-9a-fA-F]{64})\b")


class ScheduleError(Exception):
    """A race start cannot be read from the cache, or the season is not open."""


def _check_freeze(freeze_path: Path) -> None:
    """D48: the holdout opens only once docs/FREEZE.md exists and, where it records a SHA-256 of
    config/gate.yaml, that file still matches. (D48 and the plan do not fix FREEZE.md's layout
    beyond 'the SHA-256 of the gate file'; a line naming gate.yaml followed by 64 hex digits is
    read as that record. Missing record: only existence is checked.)"""
    freeze_path = Path(freeze_path)
    if not freeze_path.is_file():
        raise ScheduleError(
            f"{HOLDOUT_SEASON} is the holdout; it opens only after docs/FREEZE.md (D48)"
        )
    found = _GATE_HASH.search(freeze_path.read_text(encoding="utf-8"))
    if found:
        gate = freeze_path.parent.parent / "config" / "gate.yaml"
        if (
            not gate.is_file()
            or hashlib.sha256(gate.read_bytes()).hexdigest() != found.group(1).lower()
        ):
            raise ScheduleError(
                f"{HOLDOUT_SEASON} is the holdout; config/gate.yaml does not match the SHA-256 "
                "recorded in docs/FREEZE.md (D48)"
            )


def _default_slug(location: str) -> str:
    folded = unicodedata.normalize("NFKD", location).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", folded.lower()).strip("_")


def _load_overrides(path: Path) -> dict[str, str]:
    path = Path(path)
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(k): str(v) for k, v in (data.get("slugs") or {}).items()}


def event_slug(location: str, overrides_path: Path = DEFAULT_OVERRIDES) -> str:
    """Lowercase FastF1 Location (accents folded, other characters to underscores), unless the
    explicit table in config/events/event_slugs.yaml (keyed by that default slug) renames it."""
    default = _default_slug(location)
    return _load_overrides(overrides_path).get(default, default)


def _race_info(season_dir: Path) -> list[dict]:
    infos = []
    for path in sorted(season_dir.glob("*/*/session_info.ff1pkl")):
        with open(path, "rb") as fh:
            data = pickle.load(fh).get("data", {})  # noqa: S301 (our own FastF1 cache)
        if data.get("Type") == "Race" and data.get("Name") == "Race":
            infos.append(data)
    return infos


def race_starts(
    season: int,
    cache_root: Path = Path("data/fastf1_cache"),
    *,
    overrides_path: Path = DEFAULT_OVERRIDES,
    freeze_path: Path = DEFAULT_FREEZE,
) -> dict[str, datetime]:
    """Event id 'YYYY_slug' -> race start as a timezone-aware datetime at the circuit's offset."""
    if season == HOLDOUT_SEASON:
        _check_freeze(freeze_path)
    season_dir = Path(cache_root) / str(season)
    if not season_dir.is_dir():
        raise ScheduleError(f"no cached season folder {season_dir}")
    overrides = _load_overrides(overrides_path)
    out: dict[str, datetime] = {}
    for info in _race_info(season_dir):
        start, offset = info.get("StartDate"), info.get("GmtOffset")
        if start is None or offset is None:
            raise ScheduleError(f"session_info of {season} {info.get('Meeting')} lacks a start")
        default = _default_slug(info["Meeting"]["Location"])
        event_id = f"{season}_{overrides.get(default, default)}"
        if event_id in out:
            raise ScheduleError(f"two races map to {event_id}")
        out[event_id] = start.replace(tzinfo=timezone(offset))
    if not out:
        raise ScheduleError(f"no cached race sessions under {season_dir}")
    return out
