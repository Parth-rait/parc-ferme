"""Build Track A's FastF1 cache, by a person, with the network on (PLAN_TRACK_A.md H2).

This is the only Track A code that uses the network. It is never imported by src/, never run by
make test, make data or CI, and the build itself reads the cache with offline_mode(True).

    uv run --with fastf1 python scripts/fetch_fastf1_cache.py                    # Monza and Miami 2024
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --race 2024_monza
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --season 2023      # every Grand Prix of 2023
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --year 2022 --event "Bahrain Grand Prix"
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --holdout          # all of 2025, only after the freeze

What it fetches for each Grand Prix: every session in FastF1's event schedule (practice, qualifying,
sprint qualifying or shootout, sprint, race), whatever the weekend format of that year. The race is
loaded with car and position data and its circuit information (for derived zones); every other
session is loaded without car and position data, which keeps a weekend small. Wet and red-flagged
races are fetched like any other: the pipeline's eligibility check refuses them, not this script.

Rules it enforces (D45):
- seasons 2022 to 2024 only; 2025 needs --holdout AND docs/FREEZE.md; anything else is refused;
- pre-season testing is never fetched;
- a MANIFEST.json beside the cache with the FastF1 version, every session fetched so far, the
  failures of this run and a SHA-256 for every file.

Already-cached sessions load from the cache without the network, so an interrupted run (for
example, after a rate limit) is resumed by running the same command again.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "fastf1_cache"
FREEZE = ROOT / "docs" / "FREEZE.md"

BUILD_YEARS = range(2022, 2025)  # 2022 to 2024: build and choose (D45)
HOLDOUT_YEAR = 2025

# Named dev races: race_id -> (year, event name)
DEV_RACES = {
    "2024_monza": (2024, "Italian Grand Prix"),
    "2024_miami": (2024, "Miami Grand Prix"),
}

# Facts from PLAN_TRACK_A.md "Fixture expectations", checked after loading.
EXPECTED_RACE_LAPS = {(2024, "Italian Grand Prix"): 53, (2024, "Miami Grand Prix"): 57}
EXPECTED_SESSIONS = {
    (2024, "Italian Grand Prix"): ["Practice 1", "Practice 2", "Practice 3", "Qualifying", "Race"],
    (2024, "Miami Grand Prix"): ["Practice 1", "Sprint Qualifying", "Sprint", "Qualifying", "Race"],
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(fastf1_version: str, fetched: dict[str, list[str]], failures: list[str]) -> Path:
    out = CACHE / "MANIFEST.json"
    sessions: dict[str, list[str]] = {}
    if out.is_file():
        old = json.loads(out.read_text(encoding="utf-8"))
        sessions = old.get("sessions", old.get("sessions_fetched_this_run", {}))
    for key, names in fetched.items():
        known = sessions.get(key, [])
        sessions[key] = known + [n for n in names if n not in known]
    files = sorted(p for p in CACHE.rglob("*") if p.is_file() and p.name != "MANIFEST.json")
    manifest = {
        "written_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fastf1_version": fastf1_version,
        "sessions": dict(sorted(sessions.items())),
        "failures_this_run": failures,
        "files": {p.relative_to(CACHE).as_posix(): sha256(p) for p in files},
    }
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return out


def weekend_sessions(event) -> list[str]:
    """Every session of the event in schedule order (Session1 to Session5)."""
    return [str(event[f"Session{i}"]) for i in range(1, 6) if str(event.get(f"Session{i}", "") or "").strip()]


def requested_events(fastf1, args) -> list[tuple[int, str]]:
    if args.holdout:
        years = [HOLDOUT_YEAR]
    elif args.season is not None:
        years = [args.season]
    else:
        years = []
    events: list[tuple[int, str]] = []
    for year in years:
        schedule = fastf1.get_event_schedule(year, include_testing=False)
        events += [(year, str(name)) for name in schedule["EventName"]]
    if args.year is not None:
        events.append((args.year, args.event))
    if args.race:
        events += [DEV_RACES[r] for r in args.race]
    if not (args.holdout or args.season is not None or args.year is not None or args.race):
        events = list(DEV_RACES.values())
    return events


def check_years(args) -> str | None:
    """Return a refusal message, or None. Runs before FastF1 is imported, so nothing is fetched."""
    if args.holdout:
        if not FREEZE.is_file():
            return "REFUSED: the 2025 holdout stays unopened until docs/FREEZE.md exists."
        if args.season is not None or args.year is not None or args.race:
            return "REFUSED: --holdout fetches the 2025 season on its own; do not combine it with other options."
        return None
    for year in [y for y in (args.season, args.year) if y is not None]:
        if year == HOLDOUT_YEAR:
            return "REFUSED: 2025 is the holdout; fetch it only with --holdout, after the freeze."
        if year not in BUILD_YEARS:
            return f"REFUSED: {year} is outside Track A's seasons (2022 to 2024 to build, 2025 as the holdout)."
    if (args.year is None) != (args.event is None):
        return "REFUSED: --year and --event go together."
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--race", choices=sorted(DEV_RACES), action="append", help="a named dev race (repeatable)")
    ap.add_argument("--season", type=int, help="every Grand Prix of one season, 2022 to 2024")
    ap.add_argument("--year", type=int, help="with --event: one Grand Prix")
    ap.add_argument("--event", help='with --year: the event name, for example "Bahrain Grand Prix"')
    ap.add_argument("--holdout", action="store_true", help="all of 2025; refused unless docs/FREEZE.md exists")
    args = ap.parse_args()

    refusal = check_years(args)
    if refusal:
        print(refusal)
        return 2

    import fastf1  # only needed here; the build pins its own version in pyproject.toml
    from fastf1.req import RateLimitExceededError

    CACHE.mkdir(parents=True, exist_ok=True)
    fastf1.Cache.enable_cache(str(CACHE))

    fetched: dict[str, list[str]] = {}
    failures: list[str] = []
    warnings = 0
    try:
        events = requested_events(fastf1, args)
        for year, name in events:
            event = fastf1.get_event(year, name)
            if event.is_testing():
                print(f"SKIPPED: {year} {name} is a testing event.")
                continue
            names = weekend_sessions(event)
            key = f"{year} {event['EventName']}"
            print(f"{key} ({event['EventFormat']}): {', '.join(names)}")
            expected = EXPECTED_SESSIONS.get((year, str(event["EventName"])))
            if expected and names != expected:
                print(f"  WARNING: expected sessions {expected}; the schedule says {names}.")
                warnings += 1
            fetched.setdefault(key, [])
            for s in names:
                is_race = s == "Race"
                try:
                    session = fastf1.get_session(year, name, s)
                    session.load(laps=True, telemetry=is_race, weather=True, messages=True)
                    if is_race:
                        session.get_circuit_info()
                except RateLimitExceededError:
                    raise
                except Exception as exc:  # recorded and reported; the run goes on
                    failures.append(f"{key} {s}: {type(exc).__name__}: {exc}")
                    print(f"    FAILED {s}: {type(exc).__name__}: {exc}")
                    warnings += 1
                    continue
                laps = session.laps
                n_laps = int(laps["LapNumber"].max()) if len(laps) else 0
                compounds = ", ".join(sorted(str(c) for c in laps["Compound"].dropna().unique())) if len(laps) else "-"
                print(f"    {s}: {len(laps)} laps timed, max lap {n_laps}, "
                      f"{laps['Driver'].nunique() if len(laps) else 0} drivers, compounds: {compounds}")
                exp_laps = EXPECTED_RACE_LAPS.get((year, str(event["EventName"])))
                if is_race and exp_laps and n_laps != exp_laps:
                    print(f"    WARNING: expected {exp_laps} race laps (PLAN_TRACK_A.md); check the cache.")
                    warnings += 1
                if len(laps) == 0:
                    print(f"    WARNING: {s} returned no laps.")
                    warnings += 1
                fetched[key].append(s)
    except RateLimitExceededError as exc:
        failures.append(f"rate limit: {exc}")
        print(f"STOPPED: FastF1 rate limit reached ({exc}). Run the same command again later; cached sessions are kept.")
        warnings += 1

    out = write_manifest(fastf1.__version__, fetched, failures)
    print(f"Cache: {CACHE}\nManifest: {out} (FastF1 {fastf1.__version__})")
    print(f"{warnings} warning(s)." if warnings else "No warnings.")
    return 1 if warnings else 0


if __name__ == "__main__":
    sys.exit(main())
