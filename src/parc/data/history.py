"""Circuit history: pit-lane losses and neutralisation counts of earlier eligible races.

The pool is the earlier races at the same circuit, with the same layout_id as the race being modelled
and in the same rule era (D54, CLAUDE.md invariant 5). A layout change ends the pool because the
layout_id stops matching. Races are ordered by race date, and a race that does not start strictly
before `race` is never read, so no later race can reach a recommendation (invariant 3).

Nothing here names a circuit or a driver. The era ranges are rule-era facts, passed in as data.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, ConfigDict

from parc.data.models import RaceConfig
from parc.data.sessions import circuit_for

# Season ranges of one rule era each. 2022 to 2025 is one era; 2026 starts another (D45).
ERA_RANGES: tuple[tuple[int, int], ...] = ((2022, 2025), (2026, 2026))

# Track status codes for a neutralisation: 4 SC, 5 red flag, 6 VSC, 7 VSC ending.
NEUTRALISED_STATUS = "4567"


class CircuitHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    race_ids: list[str]  # earlier eligible races, ordered by race date
    pit_lane_losses: list[float]  # pit_lane_s of each earlier pit-in, in race order
    neutralisation_counts: dict[str, int]  # race_id -> laps under a neutralisation

    @property
    def median_pit_loss_s(self) -> float | None:
        if not self.pit_lane_losses:
            return None
        return float(pd.Series(self.pit_lane_losses).median())


def _season(race_id: str) -> int:
    """The season is the year prefix of the race id (<year>_<circuit_key>, as RaceConfig states)."""
    return int(race_id.split("_", 1)[0])


def _era(season: int, eras: tuple[tuple[int, int], ...]) -> int | None:
    return next((i for i, (lo, hi) in enumerate(eras) if lo <= season <= hi), None)


def _race_layout(clean_root: Path, race: RaceConfig, circuits: Mapping[str, dict] | None) -> str:
    own = clean_root / race.race_id / "meta.json"
    if own.is_file():
        return json.loads(own.read_text(encoding="utf-8"))["layout_id"]
    if circuits is not None:
        return circuit_for(race, circuits).layout_id
    raise ValueError(
        f"layout of {race.race_id} is unknown: no meta.json in {clean_root} and no circuits given"
    )


def _read_meta(folder: Path) -> dict | None:
    meta_path, elig_path = folder / "meta.json", folder / "eligibility.json"
    if not (meta_path.is_file() and elig_path.is_file()):
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    eligible = json.loads(elig_path.read_text(encoding="utf-8")).get("race") == "ok"
    return {**meta, "eligible": eligible}


def circuit_history(
    clean_root: Path,
    race: RaceConfig,
    *,
    circuits: Mapping[str, dict] | None = None,
    eras: tuple[tuple[int, int], ...] = ERA_RANGES,
) -> CircuitHistory:
    """History of `race`'s circuit from earlier eligible races in `clean_root`.

    The race's layout comes from its own meta.json when present, else from `circuits`
    (config/circuits.yaml's mapping) through circuit_for.
    """
    if race.race_date is None:
        raise ValueError(f"{race.race_id} has no race date; history needs one to order races")
    clean_root = Path(clean_root)
    layout_id = _race_layout(clean_root, race, circuits)
    race_era = _era(race.year, eras)

    pool: list[tuple[date, str, Path]] = []
    for folder in sorted(p for p in clean_root.iterdir() if p.is_dir()):
        meta = _read_meta(folder)
        if meta is None or not meta["eligible"]:
            continue
        if meta["race_id"] == race.race_id:
            continue
        if meta["circuit_key"] != race.circuit_key or meta["layout_id"] != layout_id:
            continue
        if _era(_season(meta["race_id"]), eras) != race_era:
            continue
        when = date.fromisoformat(meta["race_date"])
        if when >= race.race_date:
            continue
        pool.append((when, meta["race_id"], folder))

    pool.sort(key=lambda item: (item[0], item[1]))
    losses: list[float] = []
    neutralisations: dict[str, int] = {}
    for _, race_id, folder in pool:
        laps = pd.read_parquet(
            folder / "laps.parquet", columns=["lap", "pit_in", "pit_lane_s", "track_status"]
        )
        pit_in = laps["pit_in"].fillna(False).astype(bool)
        losses.extend(
            laps.loc[pit_in & laps["pit_lane_s"].notna(), "pit_lane_s"].astype(float).tolist()
        )
        status = laps["track_status"].fillna("").astype(str)
        neutral = status.str.contains(f"[{NEUTRALISED_STATUS}]", regex=True)
        neutralisations[race_id] = int(laps.loc[neutral, "lap"].nunique())

    return CircuitHistory(
        race_ids=[race_id for _, race_id, _ in pool],
        pit_lane_losses=losses,
        neutralisation_counts=neutralisations,
    )
