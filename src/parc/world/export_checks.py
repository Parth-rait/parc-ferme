"""Validators for World exports (PLAN.md W1, LLD 5.2 to 5.4, 14 and 15.3).

Input is plain parsed data: a manifest dict and tables as lists of dicts. No pandas or pyarrow.
Every check returns findings instead of raising, so one run reports everything wrong with an
export; ``assert_valid`` turns a non-empty list into one ``ExportCheckError``. A failed export is
quarantined by the caller (LLD 14).

Nothing here invents a physical threshold. The only value checks are definitional: times are not
negative, fractions are in [0, 1], numbers are finite (all declared on the row models), plus the
LLD 5.4 envelope properties. Order is checked per driver. Availability is honoured both ways: a
column declared unavailable must be null on every row, and an available column must hold no null
unless the manifest allows it and says what a null means.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import ValidationError

from parc.runs.canonical import canonical_json, content_hash
from parc.world.contracts import (
    ROW_MODELS,
    TABLE_KEYS,
    TABLE_NAMES,
    ExportManifest,
    GgvCapability,
    ResourceChannel,
    table_columns,
)

_RANGE_ERRORS = {"greater_than", "greater_than_equal", "less_than", "less_than_equal"}


Severity = Literal["error", "warning"]

# Every finding code this module can emit, with its severity. An error means the export must not be
# used; a warning means it can be used and a person should look. Emitting an unregistered code is a
# bug (``_Findings.add`` raises), so no code can be added without choosing its severity.
SEVERITY: dict[str, Severity] = {
    "manifest_invalid": "error",
    "wrong_export_kind": "error",
    "table_missing": "error",
    "unknown_table": "warning",
    "row_count_mismatch": "error",
    "race_id_mismatch": "error",
    "missing_column": "error",
    "unknown_column": "error",
    "not_finite": "error",
    "out_of_range": "error",
    "invalid_value": "error",
    "missing_column_declaration": "error",
    "unknown_column_declaration": "error",
    "unit_mismatch": "error",
    "missing_sampling_declaration": "error",
    "required_column_not_available": "error",
    "unavailable_column_has_values": "error",
    "available_column_has_nulls": "error",
    "table_unavailable_has_rows": "error",
    "table_unavailable_has_available_columns": "error",
    "duplicate_key": "error",
    "duplicate_grid_position": "error",
    "time_not_increasing": "error",
    "lap_number_decreasing": "error",
    "distance_decreasing": "error",
    "cumulative_distance_decreasing": "error",
    "lap_end_time_not_increasing": "error",
    "pit_exit_before_entry": "error",
    "undeclared_channel": "error",
    "unavailable_channel_has_values": "error",
    "available_channel_has_nulls": "error",
    "channel_out_of_validity": "warning",
    "ggv_invalid": "error",
    "ggv_axis_not_increasing": "error",
    "ggv_shape_mismatch": "error",
    "ggv_authority_increases_with_lateral": "error",
    "ggv_context_hash_mismatch": "error",
    "ggv_null_without_reason": "error",
    "ggv_point_value_mismatch": "error",
    "ggv_point_missing": "error",
    "ggv_point_unknown_speed": "error",
    "ggv_duplicate_point": "error",
    "mixed_world_commit": "error",
    "mixed_conventions_version": "error",
    "mixed_world_manifest_hash": "error",
    "mixed_config_hash": "error",
    "config_hash_unverifiable": "warning",
}
CODES = tuple(SEVERITY)

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_SETTINGS_PATH = _REPO_ROOT / "config" / "world" / "export_checks.yaml"


@dataclass(frozen=True)
class ExportCheckSettings:
    """Numerical tolerances of the checker. They come from config, never from code (D25)."""

    distance_backstep_tolerance_m: float
    status: str = ""


def load_settings(path: Path | None = None) -> ExportCheckSettings:
    """Read ``config/world/export_checks.yaml``. A missing, unlabelled or unusable entry is an error."""
    source = Path(path) if path is not None else DEFAULT_SETTINGS_PATH
    raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError(f"{source}: expected a mapping")
    unknown = sorted(set(raw) - {"status", "distance_backstep_tolerance_m"})
    if unknown:
        raise ValueError(f"{source}: unknown setting(s) {unknown}")
    status = raw.get("status")
    if not isinstance(status, str) or not status.strip():
        raise ValueError(f"{source}: a status line saying what kind of value these are is required")
    tolerance = raw.get("distance_backstep_tolerance_m")
    if type(tolerance) not in (int, float) or not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError(
            f"{source}: distance_backstep_tolerance_m must be a positive finite number"
        )
    return ExportCheckSettings(distance_backstep_tolerance_m=float(tolerance), status=status)


@dataclass(frozen=True)
class Finding:
    """One problem found in an export. ``row`` is the index of the first offending row."""

    code: str
    message: str
    table: str | None = None
    column: str | None = None
    row: int | None = None
    severity: Severity = "error"

    def __str__(self) -> str:
        where = ".".join(p for p in (self.table, self.column) if p)
        at = f" (row {self.row})" if self.row is not None else ""
        return f"{self.severity} {self.code}: {where + ': ' if where else ''}{self.message}{at}"


def errors(findings: Sequence[Finding]) -> list[Finding]:
    return [f for f in findings if f.severity == "error"]


class ExportCheckError(ValueError):
    def __init__(self, findings: Sequence[Finding]):
        self.findings = tuple(findings)
        super().__init__("export failed validation:\n" + "\n".join(str(f) for f in self.findings))


def assert_valid(findings: Sequence[Finding]) -> None:
    """Raise if any finding is an error. Warnings alone do not fail an export."""
    if errors(findings):
        raise ExportCheckError(findings)


class _Findings:
    """Collects findings, folding repeats of the same problem in the same column into one."""

    def __init__(self) -> None:
        self._first: dict[tuple, Finding] = {}
        self._count: dict[tuple, int] = defaultdict(int)

    def add(self, code, message, table=None, column=None, row=None) -> None:
        key = (code, table, column)
        self._count[key] += 1
        if key not in self._first:
            self._first[key] = Finding(code, message, table, column, row, SEVERITY[code])

    def result(self) -> list[Finding]:
        out = []
        for key, finding in self._first.items():
            more = self._count[key] - 1
            if more:
                finding = Finding(
                    finding.code,
                    f"{finding.message} (and {more} more)",
                    finding.table,
                    finding.column,
                    finding.row,
                    finding.severity,
                )
            out.append(finding)
        return out


def _error_code(error: Mapping[str, Any], default: str) -> str:
    kind = error["type"]
    if kind == "missing":
        return "missing_column"
    if kind == "extra_forbidden":
        return "unknown_column"
    if kind == "finite_number":
        return "not_finite"
    if kind in _RANGE_ERRORS:
        return "out_of_range"
    return default


def _loc(error: Mapping[str, Any]) -> str:
    return ".".join(str(p) for p in error["loc"])


# --- replay ----------------------------------------------------------------------------------------


def check_replay_export(
    manifest: Any,
    tables: Mapping[str, Sequence[Mapping[str, Any]]],
    settings: ExportCheckSettings,
) -> list[Finding]:
    """Check one replay export: its manifest and the rows of its seven tables.

    ``settings`` has no default: the distance tolerance is a numerical setting that lives in config."""
    out = _Findings()
    try:
        parsed = ExportManifest.model_validate(manifest)
    except ValidationError as err:
        for e in err.errors():
            out.add("manifest_invalid", f"{_loc(e)}: {e['msg']}")
        return out.result()
    if parsed.export_kind != "replay" or parsed.tables is None:
        out.add("wrong_export_kind", "a capability manifest cannot describe a race replay")
        return out.result()

    for name in TABLE_NAMES:
        if name not in tables:
            out.add("table_missing", f"table '{name}' is declared but not supplied", name)
    for name in tables:
        if name not in ROW_MODELS:
            out.add("unknown_table", f"table '{name}' is not part of the contract", name)

    channels = {c.name: c for c in parsed.resource_channels}
    valid: dict[str, list[int]] = {}
    for name in TABLE_NAMES:
        if name not in tables:
            continue
        rows = list(tables[name])
        decl = getattr(parsed.tables, name)
        valid[name] = _check_rows(out, name, rows, parsed.race_id)
        if decl.row_count != len(rows):
            out.add(
                "row_count_mismatch",
                f"manifest declares {decl.row_count} rows, found {len(rows)}",
                name,
            )
        _check_declarations(out, name, decl, rows)
        _check_keys(out, name, rows, valid[name])
    # Order checks use only rows that parse, so one bad row does not cause a second complaint.
    if "laps" in valid:
        _check_lap_order(out, list(tables["laps"]), valid["laps"])
    if "pits" in valid:
        _check_pit_order(out, list(tables["pits"]), valid["pits"])
    if "traces" in valid:
        rows = list(tables["traces"])
        _check_trace_order(out, rows, valid["traces"], settings)
        _check_channels(out, rows, valid["traces"], channels)
    return out.result()


def _check_rows(out: _Findings, table: str, rows: Sequence[Any], race_id: str | None) -> list[int]:
    model = ROW_MODELS[table]
    good = []
    for index, row in enumerate(rows):
        try:
            model.model_validate(row)
        except ValidationError as err:
            for e in err.errors():
                column = str(e["loc"][0]) if e["loc"] else None
                code = _error_code(e, "invalid_value")
                out.add(code, f"{_loc(e)}: {e['msg']}", table, column, index)
            continue
        good.append(index)
        if row["race_id"] != race_id:
            out.add(
                "race_id_mismatch",
                f"row race_id '{row['race_id']}' differs from the manifest's '{race_id}'",
                table,
                "race_id",
                index,
            )
    return good


def _is_null(value: Any, *, empty_counts: bool) -> bool:
    return value is None or (empty_counts and isinstance(value, Mapping) and not value)


def _check_declarations(out: _Findings, table: str, decl: Any, rows: Sequence[Any]) -> None:
    spec = table_columns(table)
    for name in spec:
        if name not in decl.columns:
            out.add("missing_column_declaration", f"column '{name}' is not declared", table, name)
    for name in decl.columns:
        if name not in spec:
            out.add(
                "unknown_column_declaration",
                f"column '{name}' is not in the contract",
                table,
                name,
            )
    table_available = decl.availability.status == "available"
    if not table_available:
        if rows:
            out.add(
                "table_unavailable_has_rows",
                f"table is declared {decl.availability.status} but has {len(rows)} rows",
                table,
            )
        for name, column in decl.columns.items():
            if column.availability.status == "available":
                out.add(
                    "table_unavailable_has_available_columns",
                    f"table is not available but column '{name}' is declared available",
                    table,
                    name,
                )
    for name, column in decl.columns.items():
        if name not in spec:
            continue
        if column.unit != spec[name].unit:
            out.add(
                "unit_mismatch",
                f"declared unit '{column.unit}', the contract's unit is '{spec[name].unit}'",
                table,
                name,
            )
        available = column.availability.status == "available"
        if table == "traces" and available and column.sampling is None:
            out.add(
                "missing_sampling_declaration",
                "a trace column declares the rate and meaning of its samples",
                table,
                name,
            )
        # A wholly unavailable table has no rows, so its key columns are unavailable with it.
        if (
            table_available
            and not spec[name].nullable
            and (not available or column.null_policy != "no_nulls")
        ):
            out.add(
                "required_column_not_available",
                "a column the contract does not allow to be null must be available with no nulls",
                table,
                name,
            )
        for index, row in enumerate(rows):
            if not isinstance(row, Mapping) or name not in row:
                continue  # already reported as a missing column
            null = _is_null(row[name], empty_counts=True)
            if not available and not null:
                out.add(
                    "unavailable_column_has_values",
                    f"declared {column.availability.status} but holds a value; unknown is null",
                    table,
                    name,
                    index,
                )
            if (
                available
                and column.null_policy == "no_nulls"
                and _is_null(row[name], empty_counts=False)
            ):
                out.add(
                    "available_column_has_nulls",
                    "declared available with no nulls but holds a null",
                    table,
                    name,
                    index,
                )


def _check_keys(out: _Findings, table: str, rows: Sequence[Any], valid: Iterable[int]) -> None:
    key_columns = TABLE_KEYS[table]
    seen: set[tuple] = set()
    positions: set[int] = set()
    for index in valid:
        row = rows[index]
        key = tuple(row[c] for c in key_columns)
        if key in seen:
            out.add(
                "duplicate_key",
                f"({', '.join(key_columns)}) = {key} appears more than once",
                table,
                None,
                index,
            )
        seen.add(key)
        if table == "grid":
            if row["grid_position"] in positions:
                out.add(
                    "duplicate_grid_position",
                    f"grid position {row['grid_position']} is taken twice",
                    table,
                    "grid_position",
                    index,
                )
            positions.add(row["grid_position"])


def _by_driver(rows: Sequence[Any], valid: Iterable[int], order: str) -> dict[str, list[int]]:
    groups: dict[str, list[int]] = defaultdict(list)
    for index in valid:
        groups[rows[index]["driver_id"]].append(index)
    for indices in groups.values():
        indices.sort(key=lambda i: rows[i][order])
    return groups


def _check_trace_order(
    out: _Findings, rows: Sequence[Any], valid: Iterable[int], settings: ExportCheckSettings
) -> None:
    tol = settings.distance_backstep_tolerance_m
    for indices in _by_driver(rows, valid, "sample_index").values():
        for before, after in zip(indices, indices[1:], strict=False):
            a, b = rows[before], rows[after]
            if b["elapsed_time_s"] <= a["elapsed_time_s"]:
                out.add(
                    "time_not_increasing",
                    f"driver {b['driver_id']}: elapsed time {b['elapsed_time_s']} follows "
                    f"{a['elapsed_time_s']}",
                    "traces",
                    "elapsed_time_s",
                    after,
                )
            if b["lap_number"] < a["lap_number"]:
                out.add(
                    "lap_number_decreasing",
                    f"driver {b['driver_id']}: lap {b['lap_number']} follows lap {a['lap_number']}",
                    "traces",
                    "lap_number",
                    after,
                )
            elif b["lap_number"] == a["lap_number"] and b["distance_m"] < a["distance_m"] - tol:
                out.add(
                    "distance_decreasing",
                    f"driver {b['driver_id']}: distance falls by more than {tol} m within lap "
                    f"{b['lap_number']}",
                    "traces",
                    "distance_m",
                    after,
                )
            ca, cb = a["cumulative_distance_m"], b["cumulative_distance_m"]
            if ca is not None and cb is not None and cb < ca - tol:
                out.add(
                    "cumulative_distance_decreasing",
                    f"driver {b['driver_id']}: race distance falls by more than {tol} m",
                    "traces",
                    "cumulative_distance_m",
                    after,
                )


def _check_lap_order(out: _Findings, rows: Sequence[Any], valid: Iterable[int]) -> None:
    for indices in _by_driver(rows, valid, "lap_number").values():
        previous = None
        for index in indices:
            value = rows[index]["lap_end_elapsed_s"]
            if value is None:
                continue
            if previous is not None and value <= previous:
                out.add(
                    "lap_end_time_not_increasing",
                    f"driver {rows[index]['driver_id']}: lap end time {value} follows {previous}",
                    "laps",
                    "lap_end_elapsed_s",
                    index,
                )
            previous = value


def _check_pit_order(out: _Findings, rows: Sequence[Any], valid: Iterable[int]) -> None:
    for index in valid:
        entry, leave = rows[index]["pit_entry_time_s"], rows[index]["pit_exit_time_s"]
        if entry is not None and leave is not None and leave < entry:
            out.add(
                "pit_exit_before_entry",
                f"pit exit at {leave} s precedes pit entry at {entry} s",
                "pits",
                "pit_exit_time_s",
                index,
            )


def _check_channels(
    out: _Findings,
    rows: Sequence[Any],
    valid: Iterable[int],
    channels: Mapping[str, ResourceChannel],
) -> None:
    valid = list(valid)
    for index in valid:
        values = rows[index]["channels"]
        for name in values:
            if name not in channels:
                out.add(
                    "undeclared_channel",
                    f"channel '{name}' is not declared in the manifest",
                    "traces",
                    name,
                    index,
                )
        for name, channel in channels.items():
            value = values.get(name)
            if channel.availability.status != "available":
                if value is not None:
                    out.add(
                        "unavailable_channel_has_values",
                        f"channel is declared {channel.availability.status} but holds a value",
                        "traces",
                        name,
                        index,
                    )
                continue
            if value is None:
                out.add(
                    "available_channel_has_nulls",
                    "channel is declared available but is null or absent",
                    "traces",
                    name,
                    index,
                )
                continue
            low, high = channel.validity.min, channel.validity.max
            if (low is not None and value < low) or (high is not None and value > high):
                out.add(
                    "channel_out_of_validity",
                    f"value {value} lies outside the declared validity range",
                    "traces",
                    name,
                    index,
                )


def largest_backsteps(rows: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    """The largest backward step (m, a positive number, 0 if none) of ``distance_m`` within a lap and of
    ``cumulative_distance_m``, over every driver's trace in sample order. A report, not a check."""
    worst = {"distance_m": 0.0, "cumulative_distance_m": 0.0}
    by_driver: dict[Any, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_driver[row["driver_id"]].append(row)
    for trace in by_driver.values():
        trace.sort(key=lambda r: r["sample_index"])
        for a, b in zip(trace, trace[1:], strict=False):
            if a["lap_number"] == b["lap_number"]:
                worst["distance_m"] = max(worst["distance_m"], a["distance_m"] - b["distance_m"])
            if a["cumulative_distance_m"] is not None and b["cumulative_distance_m"] is not None:
                worst["cumulative_distance_m"] = max(
                    worst["cumulative_distance_m"],
                    a["cumulative_distance_m"] - b["cumulative_distance_m"],
                )
    return worst


# --- capability (g-g-v) ----------------------------------------------------------------------------


def check_capability_export(document: Any) -> list[Finding]:
    """Check one g-g-v capability document."""
    out = _Findings()
    manifest = document.get("manifest") if isinstance(document, Mapping) else None
    if isinstance(manifest, Mapping) and manifest.get("export_kind") == "replay":
        out.add("wrong_export_kind", "a replay manifest cannot describe a capability document")
        return out.result()
    try:
        parsed = GgvCapability.model_validate(document)
    except ValidationError as err:
        for e in err.errors():
            out.add(_error_code(e, "ggv_invalid"), f"{_loc(e)}: {e['msg']}", "ggv", None)
        return out.result()
    env = parsed.envelope
    if parsed.context_hash is not None:
        # The hash covers the context as the exporter wrote it (the raw document, not a re-typed copy)
        recomputed = content_hash(canonical_json(document["context"]))
        if recomputed != parsed.context_hash:
            out.add(
                "ggv_context_hash_mismatch",
                f"context_hash is {parsed.context_hash}, the canonical context hashes to {recomputed}",
                "ggv",
                "context_hash",
            )
    for name, knots in (("speed_mps", env.speed_mps), ("lateral_fraction", env.lateral_fraction)):
        if knots is not None and any(b <= a for a, b in zip(knots, knots[1:], strict=False)):
            out.add("ggv_axis_not_increasing", f"{name} knots must strictly increase", "ggv", name)
    if len(env.lateral_max_mps2) != len(env.speed_mps):
        out.add(
            "ggv_shape_mismatch",
            f"lateral_max_mps2 has {len(env.lateral_max_mps2)} values for "
            f"{len(env.speed_mps)} speed knots",
            "ggv",
            "lateral_max_mps2",
        )
    for name in ("straight_drive_ax_mps2", "straight_brake_ax_mps2"):
        values = getattr(env, name)
        if values is not None and len(values) != len(env.speed_mps):
            out.add(
                "ggv_shape_mismatch",
                f"{name} has {len(values)} values for {len(env.speed_mps)} speed knots",
                "ggv",
                name,
            )
    _check_points(out, env)
    tables = {"drive_ax_mps2": env.drive_ax_mps2, "brake_ax_mps2": env.brake_ax_mps2}
    shaped = True
    for name, table in tables.items():
        if table is None or env.lateral_fraction is None:
            continue
        if len(table) != len(env.speed_mps) or any(
            len(r) != len(env.lateral_fraction) for r in table
        ):
            shaped = False
            out.add(
                "ggv_shape_mismatch",
                f"{name} must be [speed knots][lateral_fraction knots]",
                "ggv",
                name,
            )
    if shaped and env.lateral_load_trend_note is None:
        for name, table in tables.items():
            if table is not None and any(
                b > a for r in table for a, b in zip(r, r[1:], strict=False)
            ):
                out.add(
                    "ggv_authority_increases_with_lateral",
                    f"{name} rises with lateral fraction and lateral_load_trend_note does not "
                    "explain it",
                    "ggv",
                    name,
                )
    return out.result()


def _check_points(out: _Findings, env: Any) -> None:
    """Every value has a measured point (its achieved mean speed); every null has a dropped point
    with its reason; no point is at a speed that is not a knot, and none is listed twice."""
    seen: set[tuple] = set()
    for point in env.points:
        key = (point.component, point.speed_mps, point.target_lateral_fraction)
        if key in seen:
            out.add(
                "ggv_duplicate_point",
                f"point {key} is listed more than once",
                "ggv",
                point.component,
            )
        seen.add(key)
        if point.speed_mps not in env.speed_mps:
            out.add(
                "ggv_point_unknown_speed",
                f"{point.component} point at {point.speed_mps} m/s is not a speed knot",
                "ggv",
                point.component,
            )
    pure = {(p.component, p.speed_mps): p for p in env.points if p.target_lateral_fraction is None}
    for name in ("lateral_max_mps2", "straight_drive_ax_mps2", "straight_brake_ax_mps2"):
        values = getattr(env, name)
        if values is None or len(values) != len(env.speed_mps):
            continue
        for speed, value in zip(env.speed_mps, values, strict=True):
            point = pure.get((name, speed))
            if value is None:
                if point is None or point.status != "dropped":
                    out.add(
                        "ggv_null_without_reason",
                        f"{name} is null at {speed} m/s with no dropped point giving the reason",
                        "ggv",
                        name,
                    )
            elif point is None:
                out.add(
                    "ggv_point_missing",
                    f"{name} has a value at {speed} m/s and no measured point for it",
                    "ggv",
                    name,
                )
            if point is not None and (point.status == "dropped") != (value is None):
                out.add(
                    "ggv_point_value_mismatch",
                    f"{name} at {speed} m/s: the point is {point.status} but the value is "
                    f"{'null' if value is None else 'present'}",
                    "ggv",
                    name,
                )


# --- sets of exports ---------------------------------------------------------------------------------


def check_export_set(manifests: Sequence[Any]) -> list[Finding]:
    """Reject a set of exports that are not from one World commit and one configuration.

    A hash that is available in some manifests and not in others cannot show the exports belong
    together, so that is a finding too. A hash unavailable in all of them is not a mismatch.
    """
    out = _Findings()
    parsed: list[ExportManifest] = []
    for index, manifest in enumerate(manifests):
        try:
            parsed.append(ExportManifest.model_validate(manifest))
        except ValidationError as err:
            for e in err.errors():
                out.add("manifest_invalid", f"export {index}: {_loc(e)}: {e['msg']}")
    if len(parsed) < 2:
        return out.result()
    if len({m.world_commit for m in parsed}) > 1:
        out.add(
            "mixed_world_commit",
            "exports come from different World commits: "
            + ", ".join(sorted({m.world_commit for m in parsed})),
        )
    if len({m.conventions_version for m in parsed}) > 1:
        out.add(
            "mixed_conventions_version",
            "exports follow different conventions versions: "
            + ", ".join(sorted({m.conventions_version for m in parsed})),
        )
    slots = {"world_manifest_hash": [m.world_manifest_hash for m in parsed]}
    for slot in ("car", "track", "rules", "compound", "driver_style"):
        slots[slot] = [getattr(m.config_hashes, slot) for m in parsed]
    for slot, refs in slots.items():
        known = {r.hash for r in refs if r.hash is not None}
        mixed_code = (
            "mixed_world_manifest_hash" if slot == "world_manifest_hash" else "mixed_config_hash"
        )
        if len(known) > 1:
            out.add(mixed_code, f"{slot} differs across exports")
        elif known and any(r.hash is None for r in refs):
            out.add(
                "config_hash_unverifiable",
                f"{slot} is available in some exports and not in others",
            )
    return out.result()
