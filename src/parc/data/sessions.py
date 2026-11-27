"""Session roles, race configuration files and circuit layout resolution.

Nothing here names a circuit, driver or lap count: venues come from config/circuit_aliases.yaml,
config/circuits.yaml and the schedule it is given.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pandas as pd
import yaml

from parc.data.models import (
    CircuitConfig,
    CircuitLengthMissing,
    RaceConfig,
    SessionRole,
    UnknownFormat,
)


class UnknownCircuit(LookupError):
    """A venue or circuit key that no config file lists. Never guessed."""

    def __str__(self) -> str:  # LookupError would show the message in quotes
        return str(self.args[0]) if self.args else ""


# Role of each session by position, per FastF1 EventFormat. The session list must have exactly this
# many entries, so a weekend that does not fit its format is refused rather than guessed at.
_ROLES_BY_FORMAT: dict[str, tuple[SessionRole, ...]] = {
    "conventional": ("practice", "practice", "practice", "qualifying", "race"),
    "sprint": ("practice", "qualifying", "practice", "sprint", "race"),  # 2021 and 2022
    "sprint_shootout": ("practice", "qualifying", "sprint_qualifying", "sprint", "race"),  # 2023
    "sprint_qualifying": (
        "practice",
        "sprint_qualifying",
        "sprint",
        "qualifying",
        "race",
    ),  # 2024 on
}


# FastF1's own session names, used only to catch a weekend whose list does not fit the format it was
# given (for example a conventional list labelled sprint_qualifying). They never decide a role.
_NAMES: dict[str, tuple[str, ...]] = {
    "practice": ("Practice",),
    "qualifying": ("Qualifying",),
    "sprint_qualifying": ("Sprint Qualifying", "Sprint Shootout"),
    "sprint": ("Sprint",),
    "race": ("Race",),
}


def session_roles(event_format: str, sessions: list[str]) -> dict[str, SessionRole]:
    """Role of each session, from the event format and its position, never from its name alone.

    The position gives the role. The name is then only checked against it, so a session list that
    does not fit its format raises UnknownFormat instead of being mislabelled.
    """
    template = _ROLES_BY_FORMAT.get(event_format)
    if template is None:
        raise UnknownFormat(f"{event_format!r} is not a race weekend format")
    if len(sessions) != len(template):
        raise UnknownFormat(
            f"a {event_format!r} weekend has {len(template)} sessions, got {len(sessions)}: {sessions}"
        )
    for name, role in zip(sessions, template, strict=True):
        wanted = _NAMES[role]
        ok = name.startswith(wanted[0]) if role == "practice" else name in wanted
        if not ok:
            raise UnknownFormat(
                f"{name!r} cannot be the {role} session of a {event_format!r} weekend: {sessions}"
            )
    return dict(zip(sessions, template, strict=True))


# ---------------------------------------------------------------------------------------------
# Race configuration


def load_circuit_aliases(path: Path) -> dict[str, str]:
    """FastF1 event Location -> circuit_key, from config/circuit_aliases.yaml."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return dict(data.get("locations", {}))


def _event_sessions(row: Mapping) -> list[str]:
    names = [row.get(f"Session{i}") for i in range(1, 6)]
    return [str(n) for n in names if n is not None and not pd.isna(n) and str(n).strip()]


def write_race_config(
    schedule: pd.DataFrame,
    year: int,
    out: Path,
    *,
    aliases: Mapping[str, str] | None = None,
) -> Path:
    """Write the Grand Prix entries of one season to `out` (config/races/<year>.yaml).

    `schedule` is a FastF1 event schedule (RoundNumber, Location, EventName, EventFormat, EventDate,
    Session1..Session5). Testing events are never written. A Location with no alias raises
    UnknownCircuit naming every such Location, and nothing is written. `aliases` defaults to
    circuit_aliases.yaml beside the folder `out` sits in.
    """
    out = Path(out)
    if aliases is None:
        aliases = load_circuit_aliases(out.parent.parent / "circuit_aliases.yaml")
    entries: list[dict] = []
    unknown: list[str] = []
    for _, row in schedule.iterrows():
        fmt = str(row["EventFormat"])
        if fmt == "testing" or int(row["RoundNumber"]) == 0:
            continue
        location = str(row["Location"])
        if location not in aliases:
            unknown.append(f"{location!r} ({row['EventName']})")
            continue
        sessions = _event_sessions(row)
        session_roles(fmt, sessions)  # validates the format and the session list
        key = aliases[location]
        entries.append(
            {
                "race_id": f"{year}_{key}",
                "year": int(year),
                "round": int(row["RoundNumber"]),
                "event_name": str(row["EventName"]),
                "circuit_key": key,
                "event_format": fmt,
                "sessions": sessions,
                "race_date": pd.Timestamp(row["EventDate"]).date(),
            }
        )
    if unknown:
        raise UnknownCircuit(
            "no circuit_key in config/circuit_aliases.yaml for Location(s): " + ", ".join(unknown)
        )
    ids = [e["race_id"] for e in entries]
    if len(set(ids)) != len(ids):
        raise ValueError(
            f"duplicate race_id in the {year} schedule: {sorted(set(i for i in ids if ids.count(i) > 1))}"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"# Grand Prix of {year}, written by parc.data.sessions.write_race_config from the cached\n"
        "# FastF1 schedule. Do not edit by hand: change config/circuit_aliases.yaml and write it again.\n"
    )
    body = yaml.safe_dump({"races": entries}, sort_keys=False, allow_unicode=True)
    out.write_text(header + body, encoding="utf-8")
    return out


def load_race_configs(config_dir: Path) -> dict[str, RaceConfig]:
    """Every entry of every *.yaml in `config_dir`, keyed by race_id.

    `config_dir` is the folder of year files (config/races), or the config folder holding `races/`.
    """
    config_dir = Path(config_dir)
    if (config_dir / "races").is_dir():
        config_dir = config_dir / "races"
    races: dict[str, RaceConfig] = {}
    for path in sorted(config_dir.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for entry in data.get("races", []):
            race = RaceConfig(**entry)
            if race.race_id in races:
                raise ValueError(
                    f"race_id {race.race_id} appears twice (second time in {path.name})"
                )
            races[race.race_id] = race
    return races


# ---------------------------------------------------------------------------------------------
# Circuit layouts


def load_circuits(path: Path) -> dict[str, dict]:
    """The `circuits` mapping of config/circuits.yaml: circuit_key -> {name, layouts: [...]}."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return dict(data.get("circuits", {}))


def circuit_for(race: RaceConfig, circuits: Mapping[str, dict]) -> CircuitConfig:
    """The circuit layout in use in the race's season.

    Raises UnknownCircuit for a circuit or season no layout covers, and CircuitLengthMissing when
    the layout in use has no official length entered.
    """
    entry = circuits.get(race.circuit_key)
    if entry is None:
        raise UnknownCircuit(f"circuit {race.circuit_key!r} is not in config/circuits.yaml")
    for layout in entry.get("layouts", []):
        first, last = layout["from"], layout.get("to")
        if first <= race.year and (last is None or race.year <= last):
            break
    else:
        raise UnknownCircuit(f"circuit {race.circuit_key!r} has no layout for {race.year}")
    length = layout.get("official_length_m")
    layout_id = f"{race.circuit_key}@{first}"
    if length is None:
        raise CircuitLengthMissing(
            f"{layout_id} ({entry.get('name', race.circuit_key)}) has no official_length_m entered "
            "in config/circuits.yaml"
        )
    return CircuitConfig(
        circuit_key=race.circuit_key,
        name=entry.get("name", race.circuit_key),
        layout_id=layout_id,
        official_length_m=float(length),
        sector_bounds_m=layout.get("sector_bounds_m"),
        zones=layout.get("zones"),
    )
