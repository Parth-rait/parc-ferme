"""W6 World experiment corpus: planner, control files, race arguments, crash flags and never-overwrite run directories.

Pure functions and file writes only; the race itself is run by scripts/w6_make_corpus.py through the World's exporter
(world/scripts/parc/race-export.ts). Standard library only. Every number a corpus run produces is MODELLED (CLAUDE.md
invariant 6). Fictional drivers only (invariant 11).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# Engine constants. tests/runs/test_w6_corpus.py checks each against config/lab/w6_corpus_spec.json.
CAR = "f12026-car"
RULES_PROFILE = "rules_2026_v1"
DAMAGE = "reduced"
TRACE_HZ = 10
PROGRESS_LAPS = 1
FIXED_OFF = {
    "wreck_recovery": "off",
    "pit_repair": "off",
    "blue_flags": "off",
    "racecraft": "off",
    "traffic_safety": "off",
}

# Compound codes: (start set, stop set). Set ids are H1..H2, M1..M3, S1..S8 (world/scripts/parc/pit-plan.ts).
COMPOUNDS: dict[str, tuple[str, str]] = {"SH": ("S1", "H1"), "MH": ("M1", "H1"), "HM": ("H1", "M1")}

DRIVER_ERROR_SHIFT = {"base": 0.0, "consistent": 0.05, "inconsistent": -0.05}
BIAS_RANGE = 0.1  # the exporter refuses a consistencyBias outside [-0.1, 0.1] (race-export.ts:560)

_TIMINGS = (0.3, 0.5, 0.7)


def laps_for(track_length_m: float, target_distance_m: float) -> int:
    """laps = floor(target / length + 0.5); the rule in the spec's race_length block."""
    if track_length_m <= 0:
        raise ValueError("track length must be positive")
    return math.floor(target_distance_m / track_length_m + 0.5)


def stop_lap(timing: float, laps: int) -> int:
    """The stop lap for a timing fraction, clamped to the legal range 2..laps-1 (pit-plan.ts:38)."""
    return min(max(math.floor(timing * laps + 0.5), 2), laps - 1)


def cell_pit_plan(compound: str, stop: int, codes: list[str]) -> dict[str, Any]:
    """A pit plan (parc.pit-plan/1) with an explicit entry for every driver code and no default entry."""
    start_set, stop_set = COMPOUNDS[compound]
    entry = {"start": start_set, "stops": [{"lap": stop, "set": stop_set}]}
    return {
        "schema": "parc.pit-plan/1",
        "note": f"W6 corpus plan: {compound}, one stop on lap {stop}; the same plan for every car, written per car",
        "cars": {code: copy.deepcopy(entry) for code in codes},
    }


def events_doc(key: str, laps: int) -> dict[str, Any] | None:
    """The scripted race-events file for an event key; None for 'random' (the exporter draws it from its own stream)."""
    if key == "random":
        return None
    if key == "none":
        events: list[dict[str, Any]] = []
    elif key == "sc_0.3_h3":
        events = [{"kind": "sc", "atLap": 1 + math.floor(0.3 * laps), "atLapFraction": 0.3, "holdLaps": 3, "note": "W6"}]
    elif key == "vsc_0.5_h2":
        events = [{"kind": "vsc", "atLap": 1 + math.floor(0.5 * laps), "atLapFraction": 0.5, "holdLaps": 2, "note": "W6"}]
    else:
        raise ValueError(f"unknown events key {key!r}")
    return {"schema": "parc.race-events/1", "note": f"W6 corpus events: {key}", "events": events}


def field_doc_with_error(field: Mapping[str, Any], shift: float) -> dict[str, Any]:
    """A copy of a field file with each consistencyBias moved by `shift`, clamped to the exporter's range."""
    out = copy.deepcopy(dict(field))
    for d in out["drivers"]:
        v = float(d.get("consistencyBias", 0.0)) + shift
        d["consistencyBias"] = round(min(max(v, -BIAS_RANGE), BIAS_RANGE), 6)
    return out


def full_cells() -> list[dict[str, Any]]:
    """The 21 cells per (circuit, seed) of the spec: C1 (9), C2 (6), random (1), 6 cars (1), error (2), C3 (2)."""
    cells: list[dict[str, Any]] = []

    def cell(compound: str, timing: float, events: str, cars: int, error: str) -> dict[str, Any]:
        return {"compound": compound, "timing": timing, "events": events, "cars": cars, "driver_error": error}

    for compound in ("SH", "MH", "HM"):  # C1
        for timing in _TIMINGS:
            cells.append(cell(compound, timing, "none", 12, "base"))
    for events in ("sc_0.3_h3", "vsc_0.5_h2"):  # C2
        for timing in _TIMINGS:
            cells.append(cell("MH", timing, events, 12, "base"))
    cells.append(cell("MH", 0.5, "random", 12, "base"))  # one-factor random race control
    cells.append(cell("MH", 0.5, "none", 6, "base"))  # one-factor traffic
    for error in ("consistent", "inconsistent"):  # one-factor driver error
        cells.append(cell("MH", 0.5, "none", 12, error))
    for error in ("consistent", "inconsistent"):  # C3
        cells.append(cell("MH", 0.5, "none", 6, error))
    return cells


def damage_for(cars: int) -> str:
    """Owner decision 2026-12-04 (option A): 12-car runs have damage off, so contact retirements do not swamp the strategy
    data; the crash problem is handled separately by the crash learner. 6-car runs keep the exporter default."""
    return "off" if cars == 12 else DAMAGE


def run_id(
    corpus_id: str, phase: str, circuit: str, laps: int, cars: int, seed: int, cell: Mapping[str, Any], damage: str = DAMAGE
) -> str:
    """Deterministic id: 'w6-' plus 16 hex digits of sha256 of the canonical request. Damage enters the hash only when it
    is not the reduced default, so runs with reduced damage keep their earlier ids."""
    body = {"corpus_id": corpus_id, "phase": phase, "circuit": circuit, "laps": laps, "cars": cars, "seed": seed, "cell": dict(cell)}
    if damage != DAMAGE:
        body["damage"] = damage
    text = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return "w6-" + hashlib.sha256(text.encode()).hexdigest()[:16]


def load_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text())


def make_run_plan(spec: Mapping[str, Any], phase: str) -> list[dict[str, Any]]:
    """The races of a phase: 'pilot' (one short race per circuit) or 'full' (every role's circuits and seeds x 21 cells)."""
    corpus_id = spec["corpus_id"]
    target = spec["race_length"]["target_distance_m"]
    plan: list[dict[str, Any]] = []
    if phase == "pilot":
        seed = spec["seeds"]["pilot"][0]
        laps_pilot = spec["race_length"]["pilot_laps"]
        cell = dict(spec["pilot"]["cell"])
        for c in spec["circuits"]:
            plan.append(_run(corpus_id, phase, c, laps_pilot, cell, seed, "pilot"))
        return plan
    if phase != "full":
        raise ValueError(f"unknown phase {phase!r}")
    for c in spec["circuits"]:
        laps = laps_for(c["length_m"], target)
        for seed in spec["seeds"][c["role"]]:
            for cell in full_cells():
                plan.append(_run(corpus_id, phase, c, laps, cell, seed, c["role"]))
    return plan


def _run(corpus_id: str, phase: str, circuit: Mapping[str, Any], laps: int, cell: Mapping[str, Any], seed: int, role: str) -> dict[str, Any]:
    cars = int(cell["cars"])
    damage = damage_for(cars)
    return {
        "run_id": run_id(corpus_id, phase, circuit["id"], laps, cars, seed, cell, damage),
        "damage": damage,
        "phase": phase,
        "corpus_id": corpus_id,
        "circuit": circuit["id"],
        "track_length_m": circuit["length_m"],
        "laps": laps,
        "cars": cars,
        "seed": seed,
        "role": role,
        "cell": dict(cell),
    }


def build_race_args(run: Mapping[str, Any], paths: Mapping[str, str | None]) -> list[str]:
    """Command-line arguments for race-export.ts. `paths` holds plan, events (None for random), field and out."""
    cell = run["cell"]
    args = [
        "--track", run["circuit"],
        "--car", CAR,
        "--laps", str(run["laps"]),
        "--cars", str(run["cars"]),
        "--seed", str(run["seed"]),
        "--rules-profile", RULES_PROFILE,
        "--damage", run.get("damage") or damage_for(int(run["cars"])),
        "--trace-hz", str(TRACE_HZ),
        "--progress-laps", str(PROGRESS_LAPS),
    ]
    for flag, value in FIXED_OFF.items():
        args += [f"--{flag.replace('_', '-')}", value]
    if cell["events"] == "random":
        args += ["--race-events", "random"]
    else:
        args += ["--race-events", "scripted", "--race-events-file", str(paths["events"])]
    args += ["--pit-plan", str(paths["plan"]), "--field", str(paths["field"]), "--out-dir", str(paths["out"])]
    return args


def write_run_inputs(run: Mapping[str, Any], spec: Mapping[str, Any], run_dir: Path, field: Mapping[str, Any]) -> dict[str, str | None]:
    """Write every input a run needs into run_dir/inputs (new files only) and return their paths."""
    inputs = run_dir / "inputs"
    inputs.mkdir(parents=True, exist_ok=False)
    codes = [d["code"] for d in field["drivers"][: run["cars"]]]
    cell = run["cell"]
    plan = cell_pit_plan(cell["compound"], stop_lap(cell["timing"], run["laps"]), codes)
    _write_new(inputs / "pit_plan.json", plan)
    ev = events_doc(cell["events"], run["laps"])
    if ev is not None:
        _write_new(inputs / "race_events.json", ev)
    shift = DRIVER_ERROR_SHIFT[cell["driver_error"]]
    _write_new(inputs / "field.json", field_doc_with_error(field, shift))
    _write_new(inputs / "run_request.json", dict(run))
    return {
        "plan": str(inputs / "pit_plan.json"),
        "events": str(inputs / "race_events.json") if ev is not None else None,
        "field": str(inputs / "field.json"),
        "out": str(run_dir / "export"),
    }


def _write_new(path: Path, doc: Any) -> None:
    if path.exists():
        raise FileExistsError(f"{path} exists; inputs are never overwritten")
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")


def crash_summary(race: Mapping[str, Any], unstable_if_retired_over: int) -> dict[str, Any]:
    """Every retired car, with its status and retirement lap. Nothing is dropped (corpus spec, crash_handling)."""
    retired = []
    for car in race.get("cars", []):
        if not car.get("retired"):
            continue
        laps = len(car.get("lap_times_ms", []))
        retired.append(
            {
                "code": car["code"],
                "status": "DNS" if laps == 0 else "DNF",
                "retired_after_laps": laps,
                "incidents": dict(car.get("incidents", {})),
            }
        )
    n = len(retired)
    return {
        "n_cars": len(race.get("cars", [])),
        "n_retired": n,
        "retired": retired,
        "unstable_if_retired_over": unstable_if_retired_over,
        "unstable": n > unstable_if_retired_over,
    }


def prepare_run_dir(run_dir: Path) -> str:
    """'complete' if the run has its manifest (left alone); otherwise a partial directory is moved aside and 'fresh' returned."""
    if (run_dir / "w6_run.json").exists():
        return "complete"
    if run_dir.exists():
        n = 0
        aside = run_dir.with_name(run_dir.name + ".partial")
        while aside.exists():
            n += 1
            aside = run_dir.with_name(f"{run_dir.name}.partial{n}")
        run_dir.rename(aside)
    return "fresh"
