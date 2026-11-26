"""Loader for the Lab's labelled assumptions in config/lab.

Nothing here has a fallback: a missing, misspelt or unlabelled entry is an error, so a value can
never come from code without anyone noticing (D25).
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml

from parc.lab.pace import CompoundPace, PaceModel
from parc.lab.race import Neutralisation, RaceParameters
from parc.lab.rules import DryTyreRules

_PACE_KEYS = {"base_lap_s", "fuel_s_per_lap"}
_COMPOUND_KEYS = {"offset_s", "wear_s_per_lap", "wear_quad_s_per_lap2"}
# RaceParameters fields that come from the caller or the rule pack, not from the assumptions.
_NOT_ASSUMED = {"total_laps", "maximum_dry_sets", "require_two_dry_compounds"}
_RACE_KEYS = {f.name for f in fields(RaceParameters)} - _NOT_ASSUMED
_NEUTRALISATION_KEYS = {f.name for f in fields(Neutralisation)}


@dataclass(frozen=True)
class LabAssumptions:
    pace: PaceModel
    race_values: dict[str, float]
    neutralisation: Neutralisation
    status: dict[str, str]  # section name -> how far the section's values can be trusted

    def race_parameters(self, *, total_laps: int, tyre_rules: DryTyreRules) -> RaceParameters:
        return RaceParameters(
            total_laps=total_laps,
            maximum_dry_sets=tyre_rules.maximum_dry_sets,
            require_two_dry_compounds=tyre_rules.require_two_dry_compounds,
            **self.race_values,
        )


def _section(raw: dict[str, Any], name: str) -> tuple[dict[str, Any], str]:
    section = raw.get(name)
    if not isinstance(section, dict):
        raise ValueError(f"assumptions: section '{name}' is missing")
    status = section.get("status")
    if not isinstance(status, str) or not status.strip():
        raise ValueError(f"assumptions: section '{name}' has no status")
    return {k: v for k, v in section.items() if k != "status"}, status


def _numbers(values: dict[str, Any], expected: set[str], where: str) -> dict[str, float]:
    missing, unknown = expected - set(values), set(values) - expected
    if missing or unknown:
        raise ValueError(
            f"assumptions: {where} is missing {sorted(missing)} and has unknown {sorted(unknown)}"
        )
    return {k: float(v) for k, v in values.items()}


def load_lab_assumptions(path: str | Path) -> LabAssumptions:
    raw: dict[str, Any] = yaml.safe_load(Path(path).read_text())
    status: dict[str, str] = {}

    values: dict[str, dict[str, Any]] = {}
    for name in ("tyre_compounds", "pace", "race", "neutralisation"):
        values[name], status[name] = _section(raw, name)

    compounds: dict[str, CompoundPace] = {}
    for name, entry in values["tyre_compounds"].items():
        c = _numbers(entry, _COMPOUND_KEYS, f"compound {name}")
        compounds[name] = CompoundPace(
            offset_s=c["offset_s"],
            wear_linear_s_per_lap=c["wear_s_per_lap"],
            wear_quadratic_s_per_lap2=c["wear_quad_s_per_lap2"],
        )
    pace = _numbers(values["pace"], _PACE_KEYS, "pace")

    return LabAssumptions(
        pace=PaceModel(compounds=compounds, **pace),
        race_values=_numbers(values["race"], _RACE_KEYS, "race"),
        neutralisation=Neutralisation(
            **_numbers(values["neutralisation"], _NEUTRALISATION_KEYS, "neutralisation")
        ),
        status=status,
    )
