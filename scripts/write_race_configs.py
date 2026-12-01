"""Write config/races/<year>.yaml from the cached FastF1 event schedules. Offline only.

    uv run --extra track-a python scripts/write_race_configs.py 2022 2023 2024

Reads the schedules through the FastF1 cache in offline mode; nothing is fetched. A venue that is
not in config/circuit_aliases.yaml stops the write and is listed; add it there by hand.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str]) -> int:
    import fastf1

    from parc.data.sessions import write_race_config

    years = [int(a) for a in argv] or [2022, 2023, 2024]
    fastf1.Cache.enable_cache(str(ROOT / "data" / "fastf1_cache"))
    fastf1.Cache.offline_mode(True)
    for year in years:
        schedule = fastf1.get_event_schedule(year, include_testing=False)
        out = write_race_config(schedule, year, ROOT / "config" / "races" / f"{year}.yaml")
        print(f"{year}: {len(schedule)} events -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
