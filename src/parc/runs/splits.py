"""Disjoint train, validation and test splits of World races (W6; D18; CLAUDE.md invariant 13).

A World race is a (circuit, seed) pair. A split names roles, each with a list of circuits and a list of seeds.
`check_disjoint` refuses any split whose roles share a seed or a circuit, and any split that names laps (D18: never
split randomly by lap). `parc.core` does not exist yet (Track A's A1 has not landed), so this is the W6 fallback that
PLAN.md W6 allows: it lives in `parc.runs` and moves to `parc.core` only if both owners agree (D36).

Standard library only.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any


class OverlapError(ValueError):
    """A seed or circuit appears in more than one role (CLAUDE.md invariant 13)."""


class SplitByLapError(ValueError):
    """A role names laps. A World split is by circuit and seed only (D18)."""


class UnassignedRunError(ValueError):
    """A race's circuit and seed do not sit in the same role, or in none (a wrong-split counterfactual)."""


_LAP_KEYS = frozenset({"laps", "lap", "lap_indices", "lap_range"})


def _as_set(value: Iterable[Any]) -> set[Any]:
    return set(value)


def check_disjoint(
    roles: Mapping[str, Mapping[str, Any]],
    excluded: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Raise unless the roles are disjoint on seeds and circuits; return a report when they are.

    `excluded` roles (for example the pilot) are not fitted or scored. Their seeds must not appear in any role.
    Their circuits may overlap the roles, because they are never used to fit.
    """
    for name, body in list(roles.items()) + list((excluded or {}).items()):
        bad = _LAP_KEYS.intersection(body.keys())
        if bad:
            raise SplitByLapError(f"role {name!r} names {sorted(bad)}: a World split is by circuit and seed only (D18)")

    seed_owner: dict[Any, str] = {}
    circuit_owner: dict[str, str] = {}
    for name, body in roles.items():
        for seed in body.get("seeds", []):
            if seed in seed_owner:
                raise OverlapError(f"seed {seed} is in both {seed_owner[seed]!r} and {name!r}")
            seed_owner[seed] = name
        for circuit in body.get("circuits", []):
            if circuit in circuit_owner:
                raise OverlapError(f"circuit {circuit} is in both {circuit_owner[circuit]!r} and {name!r}")
            circuit_owner[circuit] = name

    for name, body in (excluded or {}).items():
        for seed in body.get("seeds", []):
            if seed in seed_owner:
                raise OverlapError(f"excluded role {name!r} seed {seed} is in role {seed_owner[seed]!r}")

    return {
        "ok": True,
        "roles": sorted(roles),
        "excluded": sorted(excluded or {}),
        "n_circuits": len(circuit_owner),
        "n_seeds": len(seed_owner),
    }


def assign_run(roles: Mapping[str, Mapping[str, Any]], circuit: str, seed: Any) -> str:
    """The one role whose circuits contain `circuit` and whose seeds contain `seed`; raise otherwise."""
    hits = [
        name
        for name, body in roles.items()
        if circuit in _as_set(body.get("circuits", [])) and seed in _as_set(body.get("seeds", []))
    ]
    if len(hits) != 1:
        raise UnassignedRunError(f"race ({circuit}, seed {seed}) is in {len(hits)} roles; it must be in exactly one")
    return hits[0]


def check_runs(roles: Mapping[str, Mapping[str, Any]], runs: Iterable[tuple[str, Any]]) -> dict[str, int]:
    """Assign every (circuit, seed) race to a role, or raise. Returns the number of races per role."""
    counts = {name: 0 for name in roles}
    for circuit, seed in runs:
        counts[assign_run(roles, circuit, seed)] += 1
    return counts


def load_split(path: str | Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read a W6 split file: (roles, excluded_roles)."""
    doc = json.loads(Path(path).read_text())
    if doc.get("schema") != "parc.w6-split/1":
        raise ValueError(f"{path} is not a parc.w6-split/1 file")
    return dict(doc["roles"]), dict(doc.get("excluded_roles", {}))
