"""Write config/events/race_starts.yaml from the offline FastF1 cache (a person runs this).

Key '<year>' is the season's first race; '<year>_<event>' is each event's race start. Seasons
2022 to 2024; 2025 only if docs/FREEZE.md exists (D48), else add 2025 by hand and say so.
Run: uv run --extra track-a python scripts/make_race_starts.py
"""

from __future__ import annotations

from pathlib import Path

import yaml

from parc.data.schedule import DEFAULT_FREEZE, race_starts

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "config" / "events" / "race_starts.yaml"


def build(seasons: tuple[int, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    for year in seasons:
        starts = race_starts(
            year,
            ROOT / "data" / "fastf1_cache",
            overrides_path=ROOT / "config" / "events" / "event_slugs.yaml",
            freeze_path=ROOT / "docs" / "FREEZE.md",
        )
        out[str(year)] = min(starts.values(), key=lambda d: d.astimezone(None)).isoformat()
        for event_id, start in sorted(starts.items()):
            out[event_id] = start.isoformat()
    return out


def main() -> None:
    seasons = (2022, 2023, 2024) + ((2025,) if DEFAULT_FREEZE.is_file() else ())
    table = build(seasons)
    header = "# Written by scripts/make_race_starts.py from the FastF1 cache; do not edit by hand\n"
    OUT.write_text(header + yaml.safe_dump({"starts": table}, sort_keys=True), encoding="utf-8")
    print(f"wrote {OUT}: {len(table)} keys")


if __name__ == "__main__":
    main()
