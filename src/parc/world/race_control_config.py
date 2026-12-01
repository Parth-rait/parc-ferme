"""The defaults of the World's race-control state machine, from config/world/race_control_defaults.yaml (W3 stream 1).

The World never parses YAML. `canonical_json` turns the YAML into the JSON the TypeScript reads (sorted keys, the sha256 of
the YAML inside), and a test pins the committed file to it. Every value must carry a status (ASSUMED or SOURCED_UNVERIFIED),
a source and a reason: the FIA gives no minimum time for a safety car or VSC, so those speed factors are labelled priors."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

SCHEMA = "parc.race-control-defaults/1"
STATUSES = {"ASSUMED", "SOURCED_UNVERIFIED"}
# name -> (kind, low, high); the range is inclusive and refuses a value that cannot mean what the name says
_SPEC: dict[str, tuple[type, float, float]] = {
    "vsc_speed_factor": (float, 0.0, 1.0),
    "sc_speed_factor": (float, 0.0, 1.0),
    "vsc_hold_laps": (int, 1, 20),
    "sc_hold_laps": (int, 1, 20),
    "vsc_end_delay_s": (float, 10.0, 15.0),  # FIA B5.12.4
    "vsc_green_lights_off_s": (float, 0.0, 300.0),
    "sc_max_gap_car_lengths": (int, 1, 100),
    "pit_lane_speed_limit_kph": (float, 1.0, 400.0),
    "race_distance_floor_km": (float, 1.0, 1000.0),
    "overtake_mode_disabled_in_sc": (bool, 0, 1),
    "random_vsc_start_probability_per_lap": (float, 0.0, 1.0),
    "random_sc_start_probability_per_lap": (float, 0.0, 1.0),
    "car_length_m": (float, 1.0, 10.0),
    "sc_target_gap_m": (float, 1.0, 100.0),
    "sc_min_gap_m": (float, 0.5, 100.0),
    "sc_gap_gain_per_s": (float, 0.0, 10.0),
    "sc_comfort_brake_mps2": (float, 0.1, 60.0),
    "sc_max_decel_mps2": (float, 0.1, 60.0),
    "sc_initial_gap_m": (float, 1.0, 500.0),
    "vsc_target_margin_s": (float, 0.0, 5.0),
}
DEFAULT_PATH = (
    Path(__file__).resolve().parents[3] / "config" / "world" / "race_control_defaults.yaml"
)


def _read(path: Path) -> Mapping[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping) or raw.get("schema") != SCHEMA:
        raise ValueError(f"{path}: schema must be {SCHEMA}")
    if raw.get("decided_by") != "owner" or not raw.get("decided_on"):
        raise ValueError(f"{path}: decided_by must be owner, with decided_on")
    entries = raw.get("entries")
    if not isinstance(entries, Mapping):
        raise ValueError(f"{path}: no entries mapping")
    unknown, missing = sorted(set(entries) - set(_SPEC)), sorted(set(_SPEC) - set(entries))
    if unknown or missing:
        raise ValueError(f"{path}: unknown entries {unknown}, missing entries {missing}")
    for name, e in entries.items():
        kind, lo, hi = _SPEC[name]
        if not isinstance(e, Mapping) or e.get("status") not in STATUSES:
            raise ValueError(f"{path}: {name} needs status ASSUMED or SOURCED_UNVERIFIED")
        for key in ("source", "reason", "unit"):
            if not isinstance(e.get(key), str) or not e[key].strip():
                raise ValueError(f"{path}: {name} needs a {key}")
        v = e.get("value")
        if kind is bool:
            if not isinstance(v, bool):
                raise ValueError(f"{path}: {name} must be true or false")
            continue
        if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
            raise ValueError(f"{path}: {name} must be a finite number")
        if kind is int and v != int(v):
            raise ValueError(f"{path}: {name} must be a whole number")
        if not lo <= v <= hi or (name.endswith("_speed_factor") and v <= 0):
            raise ValueError(f"{path}: {name} = {v} is outside [{lo}, {hi}]")
    return raw


def load_defaults(path: str | Path | None = None) -> dict[str, float | int | bool]:
    """The values by name, validated."""
    raw = _read(Path(path) if path is not None else DEFAULT_PATH)
    return {k: raw["entries"][k]["value"] for k in sorted(raw["entries"])}


def canonical_json(path: str | Path | None = None) -> str:
    """The JSON the World reads: sorted keys, compact, a trailing newline, the YAML's sha256 inside."""
    source = Path(path) if path is not None else DEFAULT_PATH
    raw = _read(source)
    doc = {
        "schema": SCHEMA,
        "yaml_sha256": "sha256:" + hashlib.sha256(source.read_bytes()).hexdigest(),
        "decided_by": raw["decided_by"],
        "decided_on": str(raw["decided_on"]),
        "defaults": {k: raw["entries"][k]["value"] for k in sorted(raw["entries"])},
        "entries": {
            k: {"status": raw["entries"][k]["status"], "source": raw["entries"][k]["source"]}
            for k in sorted(raw["entries"])
        },
    }
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def race_laps(distance_floor_km: float, track_length_m: float) -> int:
    """The least number of complete laps that EXCEED the floor distance (FIA B2.5.2): equal does not exceed."""
    if not (distance_floor_km > 0 and track_length_m > 0):
        raise ValueError("distance floor and track length must be positive")
    return math.floor(distance_floor_km * 1000.0 / track_length_m) + 1
