"""World replay export: JSON (what the World writes) to Parquet (what the run store keeps), and back.

The World writes JSON because it has no Parquet writer and must stay free of new dependencies; the
Python side owns the conversion (PLAN.md section 4). Nothing here changes a value: a column is the
contract's column with the contract's type, a null stays a null, and the full-rate trace is kept as
written (LLD 5.3: never downsample the only stored copy).

Layout written::

    manifest.json, race.json          copied byte for byte from the World's export
    tables/<table>.parquet            laps, pits, race_control, intervals, grid, weather
    traces/<driver_id>.parquet        the fixed trace columns, then one float column per resource channel
    parquet_index.json                every Parquet file with its rows, hash and the hash of its source

In a trace Parquet file a resource channel is a column named by the channel; the row dict the
checker sees nests those under ``channels`` (the contract's row shape).
"""

from __future__ import annotations

import hashlib
import json
import types
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import ValidationError

from parc.runs.canonical import canonical_json
from parc.world.contracts import (
    ROW_MODELS,
    TABLE_NAMES,
    ExportManifest,
    parse_manifest,
)

INDEX_NAME = "parquet_index.json"
INDEX_SCHEMA_VERSION = "1.0"
COMPRESSION = "zstd"
TABLES_DIR = "tables"
TRACES_DIR = "traces"
_BATCH = 1 << 12
_NON_TRACE = tuple(t for t in TABLE_NAMES if t != "traces")


class ExportConversionError(ValueError):
    """The World's export cannot be converted: it does not match its own manifest or the contract."""


@dataclass(frozen=True)
class ParquetFile:
    path: str  # relative to the export root, POSIX
    rows: int
    sha256: str
    source_path: str
    source_sha256: str


@dataclass(frozen=True)
class ParquetExport:
    manifest: dict[str, Any]
    tables: dict[str, Sequence[dict[str, Any]]]


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


# --- Arrow types from the contract ---------------------------------------------------------------------


def _arrow_type(annotation: Any) -> pa.DataType:
    """The Arrow type of a contract field: its annotation with null stripped."""
    origin = get_origin(annotation)
    if origin in (Union, types.UnionType):
        live = [a for a in get_args(annotation) if a is not type(None)]
        return _arrow_type(live[0])
    if origin is Literal:
        return pa.string()
    if annotation is bool:
        return pa.bool_()
    if annotation is int:
        return pa.int64()
    if annotation is float:
        return pa.float64()
    if annotation is str:
        return pa.string()
    raise TypeError(f"no Arrow type for contract annotation {annotation!r}")


def table_schema(table: str, channels: Sequence[str] = ()) -> pa.Schema:
    """The Parquet schema of a table: the contract's columns in its order (for traces: the fixed
    columns, then one float64 column per channel)."""
    fields = [
        pa.field(name, _arrow_type(f.annotation))
        for name, f in ROW_MODELS[table].model_fields.items()
        if name != "channels"
    ]
    fields += [pa.field(name, pa.float64()) for name in channels]
    return pa.schema(fields)


# --- reading the World's JSON --------------------------------------------------------------------------


def _read_manifest(src: Path) -> tuple[bytes, ExportManifest]:
    try:
        raw = (src / "manifest.json").read_bytes()
    except OSError as exc:
        raise ExportConversionError(f"manifest.json unreadable: {exc}") from exc
    try:
        manifest = parse_manifest(json.loads(raw))
    except (ValueError, ValidationError) as exc:
        raise ExportConversionError(f"manifest.json is not a valid manifest: {exc}") from exc
    if manifest.export_kind != "replay" or manifest.replay is None:
        raise ExportConversionError("only a replay export converts to Parquet tables")
    return raw, manifest


def _verified_bytes(src: Path, manifest: ExportManifest, rel: str) -> bytes:
    """The bytes of a source file, only if the manifest lists it and the hash matches."""
    assert manifest.replay is not None
    listed = {f.path: f.sha256 for f in manifest.replay.files}
    if rel not in listed:
        raise ExportConversionError(f"{rel} is not listed in the manifest's files")
    try:
        data = (src / rel).read_bytes()
    except OSError as exc:
        raise ExportConversionError(f"source file {rel} is missing or unreadable: {exc}") from exc
    if _sha(data) != listed[rel]:
        raise ExportConversionError(f"source file {rel} does not match the hash in the manifest")
    return data


def _columns_from_rows(
    table: str, rows: list[Any], names: Sequence[str], where: str
) -> dict[str, list[Any]]:
    cols: dict[str, list[Any]] = {n: [] for n in names}
    allowed = set(names)
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ExportConversionError(f"{where} row {i} is not an object")
        extra = sorted(set(row) - allowed)
        if extra:
            raise ExportConversionError(f"{where} row {i} has unknown column(s) {extra}")
        for n in names:
            if n not in row:
                raise ExportConversionError(f"{where} row {i} has no column {n!r}")
            cols[n].append(row[n])
    return cols


def _arrow_table(schema: pa.Schema, cols: Mapping[str, list[Any]], where: str) -> pa.Table:
    try:
        arrays = [pa.array(cols[f.name], type=f.type) for f in schema]
    except (pa.ArrowInvalid, pa.ArrowTypeError, OverflowError) as exc:
        raise ExportConversionError(f"{where} does not fit the contract's types: {exc}") from exc
    return pa.Table.from_arrays(arrays, schema=schema)


def _write(table: pa.Table, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    floats = [f.name for f in table.schema if f.type == pa.float64()]
    others = [f.name for f in table.schema if f.type != pa.float64()]
    # Byte-stream-split on the float columns takes a full-rate trace to about 70% of plain zstd
    # (measured on 2 laps x 12 cars); it changes the encoding only, never a value.
    pq.write_table(
        table,
        tmp,
        compression=COMPRESSION,
        use_dictionary=others,
        use_byte_stream_split=floats,
    )
    tmp.replace(path)


def convert_json_export(src: Path, dst: Path) -> list[ParquetFile]:
    """Convert the World's JSON export in ``src`` into Parquet under ``dst`` (new or empty).

    Every source file is checked against the hash the manifest lists before it is read."""
    src, dst = Path(src), Path(dst)
    if dst.exists() and any(dst.iterdir()):
        raise ExportConversionError(f"destination {dst} is not empty; nothing is overwritten")
    manifest_bytes, manifest = _read_manifest(src)
    assert manifest.replay is not None
    try:
        race_bytes = (src / manifest.replay.race_result.file).read_bytes()
    except OSError as exc:
        raise ExportConversionError(f"race file unreadable: {exc}") from exc
    if _sha(race_bytes) != manifest.replay.race_result.sha256:
        raise ExportConversionError("race.json does not match manifest.replay.race_result.sha256")
    dst.mkdir(parents=True, exist_ok=True)
    out: list[ParquetFile] = []
    sources = {f.path: f.sha256 for f in manifest.replay.files}

    def emit(table: pa.Table, rel: str, source_rel: str) -> None:
        _write(table, dst / rel)
        out.append(
            ParquetFile(
                rel, table.num_rows, _sha((dst / rel).read_bytes()), source_rel, sources[source_rel]
            )
        )

    for name in _NON_TRACE:
        source_rel = f"{name}.json"
        data = _verified_bytes(src, manifest, source_rel)
        rows = _loads_rows(data, source_rel)
        schema = table_schema(name)
        cols = _columns_from_rows(name, rows, schema.names, source_rel)
        emit(_arrow_table(schema, cols, source_rel), f"{TABLES_DIR}/{name}.parquet", source_rel)

    spec = manifest.replay.trace
    channels = spec.channel_order
    fixed = spec.columns_order
    schema = table_schema("traces", channels)
    for driver in manifest.replay.drivers:
        source_rel = f"{TRACES_DIR}/{driver}.json"
        data = _verified_bytes(src, manifest, source_rel)
        rows = _loads_rows(data, source_rel)
        if spec.format == "arrays":
            width = len(fixed) + len(channels)
            for i, row in enumerate(rows):
                if not isinstance(row, list) or len(row) != width:
                    raise ExportConversionError(
                        f"{source_rel} row {i} has the wrong width: expected {width} values "
                        f"({len(fixed)} columns and {len(channels)} channels)"
                    )
            cols = {n: [r[j] for r in rows] for j, n in enumerate(schema.names)}
        else:
            cols = _columns_from_rows("traces", rows, schema.names, source_rel)
        emit(_arrow_table(schema, cols, source_rel), f"{TRACES_DIR}/{driver}.parquet", source_rel)

    (dst / "manifest.json").write_bytes(manifest_bytes)
    (dst / manifest.replay.race_result.file).write_bytes(race_bytes)
    index = {
        "schema_version": INDEX_SCHEMA_VERSION,
        "format": "parquet",
        "compression": COMPRESSION,
        "manifest_sha256": _sha(manifest_bytes),
        "files": [
            {
                "path": f.path,
                "rows": f.rows,
                "sha256": f.sha256,
                "source_path": f.source_path,
                "source_sha256": f.source_sha256,
            }
            for f in out
        ],
    }
    (dst / INDEX_NAME).write_bytes(canonical_json(index))
    return out


def _loads_rows(data: bytes, rel: str) -> list[Any]:
    try:
        rows = json.loads(data)
    except ValueError as exc:
        raise ExportConversionError(f"{rel} is not valid JSON: {exc}") from exc
    if not isinstance(rows, list):
        raise ExportConversionError(f"{rel} is not a JSON array of rows")
    return rows


# --- reading Parquet back --------------------------------------------------------------------------------


class ArrowRows(Sequence):
    """Rows of one or more Parquet tables as contract row dicts, built a batch at a time so a
    full-rate trace never sits in memory as dicts. Sequential and nearby access is cheap."""

    def __init__(self, tables: Sequence[pa.Table], channels: Sequence[str] = ()) -> None:
        self._tables = list(tables)
        self._channels = tuple(channels)
        self._offsets = [0]
        for t in self._tables:
            self._offsets.append(self._offsets[-1] + t.num_rows)
        self._cache_key: tuple[int, int] | None = None
        self._cache: list[dict[str, Any]] = []

    def __len__(self) -> int:
        return self._offsets[-1]

    def _batch(self, t: int, start: int) -> list[dict[str, Any]]:
        key = (t, start)
        if self._cache_key != key:
            rows = self._tables[t].slice(start, _BATCH).to_pylist()
            if self._channels:
                for r in rows:
                    r["channels"] = {n: r.pop(n) for n in self._channels}
            self._cache, self._cache_key = rows, key
        return self._cache

    def __getitem__(self, index: int) -> dict[str, Any]:  # type: ignore[override]
        if not isinstance(index, int):
            raise TypeError("ArrowRows is indexed by integer")
        n = len(self)
        if index < 0:
            index += n
        if not 0 <= index < n:
            raise IndexError(index)
        t = next(i for i in range(len(self._tables)) if index < self._offsets[i + 1])
        local = index - self._offsets[t]
        start = local - local % _BATCH
        return self._batch(t, start)[local - start]

    def __iter__(self) -> Iterator[dict[str, Any]]:
        for t, table in enumerate(self._tables):
            for start in range(0, table.num_rows, _BATCH):
                yield from self._batch(t, start)


def read_parquet_export(root: Path) -> ParquetExport:
    """Open a converted export: its manifest and every table as a lazy sequence of row dicts."""
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_bytes())
    parsed = parse_manifest(manifest)
    assert parsed.replay is not None
    tables: dict[str, Sequence[dict[str, Any]]] = {
        name: ArrowRows([pq.read_table(root / TABLES_DIR / f"{name}.parquet")])
        for name in _NON_TRACE
    }
    tables["traces"] = ArrowRows(
        [pq.read_table(root / TRACES_DIR / f"{d}.parquet") for d in parsed.replay.drivers],
        parsed.replay.trace.channel_order,
    )
    return ParquetExport(manifest, tables)


def verify_parquet_files(root: Path) -> list[str]:
    """Problems with the converted files: each file in the index exists and has its recorded hash,
    and no Parquet file is present that the index does not list."""
    root = Path(root)
    try:
        index = json.loads((root / INDEX_NAME).read_bytes())
    except (OSError, ValueError) as exc:
        return [f"{INDEX_NAME} unreadable: {exc}"]
    problems: list[str] = []
    listed = set()
    for entry in index.get("files", []):
        rel = entry["path"]
        listed.add(rel)
        try:
            data = (root / rel).read_bytes()
        except OSError:
            problems.append(f"{rel} is missing")
            continue
        if _sha(data) != entry["sha256"]:
            problems.append(f"{rel} does not match the hash in {INDEX_NAME}")
        try:
            rows = pq.ParquetFile(root / rel).metadata.num_rows
        except Exception as exc:  # a corrupt file is a problem, not a crash
            problems.append(f"{rel} is not readable Parquet: {exc}")
            continue
        if rows != entry["rows"]:
            problems.append(f"{rel} has {rows} rows, {INDEX_NAME} says {entry['rows']}")
    present = {p.relative_to(root).as_posix() for p in root.rglob("*.parquet")}
    for rel in sorted(present - listed):
        problems.append(f"{rel} is not listed in {INDEX_NAME}")
    return problems
