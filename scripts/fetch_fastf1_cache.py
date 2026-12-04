"""Build Track A's FastF1 cache, by a person, with the network on (PLAN_TRACK_A.md H2).

This is the only Track A code that uses the network. It is never imported by src/, never run by
make test, make data or CI, and the build itself reads the cache with offline_mode(True).

    uv run --with fastf1 python scripts/fetch_fastf1_cache.py                          # Monza and Miami 2024
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --race 2024_monza
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --season 2023            # every Grand Prix of 2023
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --season 2022 2023 2024 --wait   # overnight
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --year 2022 --event "Bahrain Grand Prix"
    uv run --with fastf1 python scripts/fetch_fastf1_cache.py --holdout --wait         # all of 2025, after the freeze

What it fetches for each Grand Prix: every session in FastF1's event schedule (practice, qualifying,
sprint qualifying or shootout, sprint, race), whatever the weekend format of that year. The race is
loaded with car and position data and its circuit information (for derived zones); every other
session is loaded without car and position data, which keeps a weekend small. Wet and red-flagged
races are fetched like any other: the pipeline's eligibility check refuses them, not this script.

Rules it enforces (D45):
- seasons 2022 to 2024 only; 2025 needs --holdout AND a valid docs/FREEZE.md (its recorded gate.yaml
  and COMPARISON_RULE.md hashes match the files); anything else is refused;
- pre-season testing is never fetched;
- a MANIFEST.json beside the cache with the FastF1 version, every session fetched so far, the
  failures of this run and a SHA-256 for every file. It is written when the run ends, also after
  a rate limit, an error or Ctrl+C.

FastF1 allows 500 API calls per hour, about five or six weekends. Without --wait the run stops at
the limit; run the same command again later, and cached sessions load without the network. With
--wait it waits an hour at the limit and carries on by itself.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import freeze_lib  # noqa: E402  (standard library only; the freeze check shared with the holdout run)

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "fastf1_cache"
FREEZE = ROOT / "docs" / "FREEZE.md"

BUILD_YEARS = range(2022, 2025)  # 2022 to 2024: build and choose (D45)
HOLDOUT_YEAR = 2025
WAIT_S = 62 * 60                 # FastF1's limiter (fastf1/req.py) records every attempt, refused ones too,
                                 # so retrying sooner only refills its window; wait out the hour, plus margin
MAX_WAITS = 30                   # enough for three seasons; a run that needs more is stuck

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


class RateLimited(Exception):
    """Raised when the rate limit is hit and --wait is off, or --wait has run out of waits."""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest_key(year: int, event_name: str) -> str:
    return f"{year} {event_name}"


def normalise_keys(sessions: dict[str, list[str]]) -> dict[str, list[str]]:
    """Map the first script's keys ("2024_monza") onto the current ones ("2024 Italian Grand Prix")."""
    out: dict[str, list[str]] = {}
    for key, names in sessions.items():
        new = manifest_key(*DEV_RACES[key]) if key in DEV_RACES else key
        known = out.get(new, [])
        out[new] = known + [n for n in names if n not in known]
    return out


def write_manifest(fastf1_version: str, fetched: dict[str, list[str]], failures: list[str]) -> Path:
    out = CACHE / "MANIFEST.json"
    sessions: dict[str, list[str]] = {}
    if out.is_file():
        old = json.loads(out.read_text(encoding="utf-8"))
        sessions = normalise_keys(old.get("sessions", old.get("sessions_fetched_this_run", {})))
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


def check_years(args) -> str | None:
    """Return a refusal message, or None. Runs before FastF1 is imported, so nothing is fetched."""
    if args.holdout:
        refusal = freeze_lib.check_freeze(ROOT)  # FREEZE.md exists and its recorded hashes match (D48)
        if refusal:
            return refusal
        if args.season or args.year is not None or args.race:
            return "REFUSED: --holdout fetches the 2025 season on its own; do not combine it with other options."
        return None
    for year in [*(args.season or []), *([args.year] if args.year is not None else [])]:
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
    ap.add_argument("--season", type=int, nargs="+", help="every Grand Prix of one or more seasons, 2022 to 2024")
    ap.add_argument("--year", type=int, help="with --event: one Grand Prix")
    ap.add_argument("--event", help='with --year: the event name, for example "Bahrain Grand Prix"')
    ap.add_argument("--holdout", action="store_true", help="all of 2025; refused unless docs/FREEZE.md exists and its hashes match")
    ap.add_argument("--wait", action="store_true",
                    help="at FastF1's rate limit, sleep until it clears and carry on, instead of stopping")
    args = ap.parse_args()

    refusal = check_years(args)
    if refusal:
        print(refusal)
        return 2

    import fastf1  # only needed here; the build pins its own version in pyproject.toml
    from fastf1.req import RateLimitExceededError

    CACHE.mkdir(parents=True, exist_ok=True)
    fastf1.Cache.enable_cache(str(CACHE))

    waits = 0

    def call(fn, *a, **kw):
        """Run one FastF1 call; at the rate limit, wait and retry (--wait) or stop."""
        nonlocal waits
        while True:
            try:
                return fn(*a, **kw)
            except RateLimitExceededError as exc:
                if not args.wait or waits >= MAX_WAITS:
                    raise RateLimited(str(exc)) from exc
                waits += 1
                resume = datetime.now() + timedelta(seconds=WAIT_S)
                print(f"  RATE LIMIT ({exc}). Waiting until {resume:%H:%M} (wait {waits} of {MAX_WAITS}); "
                      "Ctrl+C stops and keeps everything cached.", flush=True)
                time.sleep(WAIT_S)

    def requested_events() -> list[tuple[int, str]]:
        years = [HOLDOUT_YEAR] if args.holdout else list(args.season or [])
        events: list[tuple[int, str]] = []
        for year in years:
            schedule = call(fastf1.get_event_schedule, year, include_testing=False)
            events += [(year, str(name)) for name in schedule["EventName"]]
        if args.year is not None:
            events.append((args.year, args.event))
        if args.race:
            events += [DEV_RACES[r] for r in args.race]
        if not (args.holdout or args.season or args.year is not None or args.race):
            events = list(DEV_RACES.values())
        return events

    fetched: dict[str, list[str]] = {}
    failures: list[str] = []
    warnings = 0
    started = time.monotonic()
    try:
        events = requested_events()
        print(f"{len(events)} Grand Prix weekend(s) to fetch.", flush=True)
        for n, (year, name) in enumerate(events, start=1):
            event = call(fastf1.get_event, year, name)
            if event.is_testing():
                print(f"SKIPPED: {year} {name} is a testing event.")
                continue
            names = weekend_sessions(event)
            key = manifest_key(year, str(event["EventName"]))
            print(f"[{n}/{len(events)}] {key} ({event['EventFormat']}): {', '.join(names)}", flush=True)
            expected = EXPECTED_SESSIONS.get((year, str(event["EventName"])))
            if expected and names != expected:
                print(f"  WARNING: expected sessions {expected}; the schedule says {names}.")
                warnings += 1
            fetched.setdefault(key, [])
            for s in names:
                is_race = s == "Race"
                try:
                    session = call(fastf1.get_session, year, name, s)
                    call(session.load, laps=True, telemetry=is_race, weather=True, messages=True)
                    if is_race:
                        call(session.get_circuit_info)
                except RateLimited:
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
                      f"{laps['Driver'].nunique() if len(laps) else 0} drivers, compounds: {compounds}", flush=True)
                exp_laps = EXPECTED_RACE_LAPS.get((year, str(event["EventName"])))
                if is_race and exp_laps and n_laps != exp_laps:
                    print(f"    WARNING: expected {exp_laps} race laps (PLAN_TRACK_A.md); check the cache.")
                    warnings += 1
                if len(laps) == 0:
                    print(f"    WARNING: {s} returned no laps.")
                    warnings += 1
                fetched[key].append(s)
    except RateLimited as exc:
        failures.append(f"rate limit: {exc}")
        hint = "add --wait to carry on by itself" if not args.wait else f"stopped after {MAX_WAITS} waits"
        print(f"STOPPED at FastF1's rate limit ({exc}); {hint}. Run the same command again; cached sessions are kept.")
        warnings += 1
    except KeyboardInterrupt:
        failures.append("interrupted by the user")
        print("\nINTERRUPTED. Writing the manifest; cached sessions are kept.")
        warnings += 1
    finally:
        print("Hashing the cache for the manifest ...", flush=True)
        out = write_manifest(fastf1.__version__, fetched, failures)
        minutes = (time.monotonic() - started) / 60
        print(f"Cache: {CACHE}\nManifest: {out} (FastF1 {fastf1.__version__}); {minutes:.0f} min, {waits} wait(s)")
        print(f"{warnings} warning(s)." if warnings else "No warnings.")
    return 1 if warnings else 0


if __name__ == "__main__":
    sys.exit(main())
