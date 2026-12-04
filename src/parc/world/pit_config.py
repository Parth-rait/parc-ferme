"""Defaults of the abstract pit stop and the tyre-set rules, from config/world/pit_defaults.yaml (W3 stream 2).

Same scheme as race_control_config: the World never parses YAML; `canonical_json` gives the JSON the TypeScript reads,
with the YAML's sha256 inside, and a test pins the committed file to it."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

SCHEMA = "parc.pit-defaults/1"
STATUSES = {"ASSUMED", "SOURCED_UNVERIFIED"}
_SPEC: dict[str, tuple[type, float, float]] = {
    "stationary_s": (float, 0.0, 60.0),
    "stationary_spread_s": (float, 0.0, 10.0),
    "merge_headway_s": (float, 0.0, 10.0),
    "merge_exit_accel_mps2": (float, 1.0, 30.0),
    "max_merge_hold_s": (float, 0.0, 600.0),
    "service_box_lane_fraction": (float, 0.0, 1.0),
    "hard_sets": (int, 0, 20),
    "medium_sets": (int, 0, 20),
    "soft_sets": (int, 0, 20),
    "max_dry_sets_used": (int, 1, 40),
    "min_distinct_dry_specs": (int, 1, 3),
}
DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "world" / "pit_defaults.yaml"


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
        if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
            raise ValueError(f"{path}: {name} must be a finite number")
        if kind is int and v != int(v):
            raise ValueError(f"{path}: {name} must be a whole number")
        if not lo <= v <= hi:
            raise ValueError(f"{path}: {name} = {v} is outside [{lo}, {hi}]")
    return raw


def load_defaults(path: str | Path | None = None) -> dict[str, float | int]:
    raw = _read(Path(path) if path is not None else DEFAULT_PATH)
    return {k: raw["entries"][k]["value"] for k in sorted(raw["entries"])}


def canonical_json(path: str | Path | None = None) -> str:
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
