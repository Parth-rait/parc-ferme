"""Helpers for the strategy tests: figures, import and call scans, person-written expectations.

Nothing here imports `parc.strategy.baseline` or the engine it checks; the scans read source with
`ast` and never import it.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from pydantic import BaseModel

from parc.core import Figure

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "parc"
EXPECTATIONS = ROOT / "eval" / "decision_expectations.yaml"
DIRECTIONS = {"alt_better", "alt_worse", "too_close"}

# Monza fixture: PIA's in-lap is 19 and his out-lap 20 ends after the leader's lap 20, so at cuts 19
# and 20 his fitted tyre is hidden by the time cut (D56) and a backend says "unavailable" (and at 40
# and 41 for his second stop). Tests that need an "ok" result for PIA use the first cut that shows it.
PIA_TYRE_HIDDEN_CUT = 20
PIA_VISIBLE_CUT = 21


# ---- figures --------------------------------------------------------------------------------


def figures_in(obj) -> list[Figure]:
    """Every Figure in `obj`, found recursively through pydantic models, dicts, lists, tuples and
    sets. A Figure is a leaf: it is returned, not entered."""
    if isinstance(obj, Figure):
        return [obj]
    if isinstance(obj, BaseModel):
        return [f for name in type(obj).model_fields for f in figures_in(getattr(obj, name))]
    if isinstance(obj, dict):
        return [f for v in obj.values() for f in figures_in(v)]
    if isinstance(obj, list | tuple | set | frozenset):
        return [f for v in obj for f in figures_in(v)]
    return []


# ---- source scans (AST; src/parc is read, never imported) -----------------------------------


def _modules(src: Path = SRC) -> list[tuple[str, Path]]:
    """(dotted module name, path) of every .py file under `src` (the `parc` package folder)."""
    out = []
    for path in sorted(src.rglob("*.py")):
        rel = path.relative_to(src.parent).with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        out.append((".".join(parts), path))
    return out


def _is_package(path: Path) -> bool:
    return path.name == "__init__.py"


def _imported(module: str, path: Path, tree: ast.AST) -> set[str]:
    """Dotted names a module imports. `from a import b` counts as `a` and as `a.b`, because `b`
    may be a submodule."""
    package = module if _is_package(path) else module.rpartition(".")[0]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base_parts = package.split(".")
                base_parts = base_parts[: len(base_parts) - (node.level - 1)]
                base = ".".join(base_parts + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            names.add(base)
            names.update(f"{base}.{alias.name}" for alias in node.names)
    return names


def importers_of(module: str, src: Path = SRC) -> set[str]:
    """Dotted names of the modules under `src` that import `module` (or a submodule of it)."""
    found: set[str] = set()
    for name, path in _modules(src):
        if name == module:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if any(n == module or n.startswith(module + ".") for n in _imported(name, path, tree)):
            found.add(name)
    return found


def calls_outside(func: str, allowed_file: str, src: Path = SRC) -> list[str]:
    """'path:line' of every call of a function named `func` (`func(...)` or `x.func(...)`) in a
    file under `src` other than `allowed_file` (a file name or path suffix). Definitions are not
    calls."""
    hits: list[str] = []
    for _, path in _modules(src):
        if path.as_posix().endswith(allowed_file):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            name = (
                f.id
                if isinstance(f, ast.Name)
                else f.attr
                if isinstance(f, ast.Attribute)
                else None
            )
            if name == func:
                hits.append(f"{path.relative_to(src.parent.parent).as_posix()}:{node.lineno}")
    return hits


# ---- person-written expectations (H5) ---------------------------------------------------------


@dataclass(frozen=True)
class Expectation:
    name: str
    case: dict

    @property
    def direction(self) -> str:
        return self.case["direction"]

    def check(self, result) -> bool:
        """Does a WhatIfResult point the way the person wrote? Direction only, never a number:
        `too_close` needs the result to be indistinguishable; `alt_better` or `alt_worse` need it to
        be distinguishable with delta_pts above or below zero."""
        if result.status != "ok":
            return False
        if self.direction == "too_close":
            return not result.distinguishable
        if not result.distinguishable:
            return False
        delta = result.delta_pts.value
        return delta > 0 if self.direction == "alt_better" else delta < 0


def load_expectation(name: str, path: Path = EXPECTATIONS) -> Expectation:
    """The case `name` of eval/decision_expectations.yaml. The test is skipped, with the reason,
    when the person has not filled its direction yet (H5); a direction that is not one of
    alt_better, alt_worse or too_close is an error."""
    cases = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("cases", {})
    if name not in cases:
        raise KeyError(f"{name!r} is not a case of {path.name}: {sorted(cases)}")
    case = cases[name]
    if case.get("direction") is None:
        pytest.skip(
            f"{path.name}: the direction of {name!r} is not written yet; a person writes it from "
            "race reports before the backend first runs on this case (H5)"
        )
    if case["direction"] not in DIRECTIONS:
        raise ValueError(f"{name!r}: direction {case['direction']!r} is not one of {DIRECTIONS}")
    return Expectation(name, case)


# ---- rule configs -----------------------------------------------------------------------------


def rules(**fields):
    """A RuleConfig for a test: the season default (two distinct dry compounds, no other limit,
    ASSUMED) with the given fields changed."""
    from parc.strategy.config import RuleConfig

    base = {
        "season": 2024,
        "min_distinct_dry_compounds": 2,
        "evidence": "ASSUMED",
        "source": "test rule config (tests/strategy/helpers.py)",
    }
    return RuleConfig(**{**base, **fields})


# ---- weekend frames (A2b) ---------------------------------------------------------------------


def long_run_rows(
    session: str,
    role: str,
    driver: str,
    compound: str,
    *,
    intercept: float,
    net_slope: float,
    n_laps: int = 10,
    stint: int = 1,
    noise: float = 0.0,
    seed: int = 0,
    pit_lane_s: float = 22.0,
    age0: int = 0,
) -> pd.DataFrame:
    """One run as `weekend_laps` rows: an out-lap, `n_laps` flying laps on a fresh set and an
    in-lap. A flying lap at tyre age `a` takes `intercept + net_slope * a` plus `noise` (a normal
    sd, seeded); `age0` is the age of the set at the out-lap (a used set); `net_slope` is the in-run
    slope, wear minus the fuel burnt in a lap."""
    rng = np.random.default_rng(seed)
    ages = np.arange(1, n_laps + 1) + age0
    times = intercept + net_slope * ages + rng.normal(0.0, noise, n_laps)
    rows = [(1, 120.0, age0, True, False)]
    rows += [
        (i + 2, float(t), int(a), False, False)
        for i, (a, t) in enumerate(zip(ages, times, strict=True))
    ]
    rows += [(n_laps + 2, 100.0, n_laps + 1 + age0, False, True)]
    df = pd.DataFrame(rows, columns=["lap", "lap_time_s", "tyre_age", "pit_out", "pit_in"])
    df["tyre_age"] = df["tyre_age"].astype(float)
    df.insert(0, "driver", driver)
    df.insert(0, "role", role)
    df.insert(0, "session", session)
    df["stint"] = float(stint)
    df["compound"] = compound
    df["is_accurate"] = ~df["pit_in"] & ~df["pit_out"]
    df["track_status"] = "1"
    df["track_temp_c"] = 35.0
    df["lap_end_s"] = df["lap_time_s"].cumsum() + 1000.0
    df["pit_lane_s"] = np.where(df["pit_in"], pit_lane_s, np.nan)
    return df


def weekend_frame(*runs: pd.DataFrame) -> pd.DataFrame:
    """Several `long_run_rows` as one `weekend_laps` table."""
    return pd.concat(runs, ignore_index=True)
