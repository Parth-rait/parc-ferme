"""JSON export (what the World writes) to Parquet artifacts (what the run store keeps), and back."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from parc.world import contracts as C
from parc.world import export_checks as X
from parc.world import export_parquet as P

from .conftest import make_manifest, make_tables


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def write_json_export(
    root: Path, manifest: dict | None = None, tables: dict | None = None, fmt: str = "arrays"
) -> dict:
    """Write a World-shaped JSON export directory from the fixtures; return its manifest."""
    manifest = copy.deepcopy(manifest or make_manifest())
    tables = tables or make_tables()
    root.mkdir(parents=True)
    (root / "traces").mkdir()
    files = []

    def put(rel: str, text: str, rows: int | None) -> None:
        (root / rel).write_text(text, encoding="utf-8")
        files.append(
            {"path": rel, "rows": rows, "bytes": len(text.encode()), "sha256": _sha(text.encode())}
        )

    (root / "race.json").write_text('{"race":"canonical"}', encoding="utf-8")
    manifest["replay"]["race_result"]["sha256"] = _sha(b'{"race":"canonical"}')
    for name in C.TABLE_NAMES:
        if name == "traces":
            continue
        rows = "[\n" + ",\n".join(json.dumps(r) for r in tables[name]) + "\n]\n"
        put(f"{name}.json", rows if tables[name] else "[]\n", len(tables[name]))
    channels = manifest["replay"]["trace"]["channel_order"]
    fixed = manifest["replay"]["trace"]["columns_order"]
    manifest["replay"]["trace"]["format"] = fmt
    for driver in manifest["replay"]["drivers"]:
        rows = [r for r in tables["traces"] if r["driver_id"] == driver]
        if fmt == "arrays":
            body = [[r[c] for c in fixed] + [r["channels"][n] for n in channels] for r in rows]
        else:
            body = [{**{c: r[c] for c in fixed}, **r["channels"]} for r in rows]
        put(f"traces/{driver}.json", json.dumps(body), len(rows))
    manifest["replay"]["files"] = files
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


@pytest.fixture
def src(tmp_path):
    write_json_export(tmp_path / "json")
    return tmp_path / "json"


def test_conversion_writes_the_agreed_layout(src, tmp_path):
    files = P.convert_json_export(src, tmp_path / "out")
    out = tmp_path / "out"
    for name in C.TABLE_NAMES:
        if name != "traces":
            assert (out / "tables" / f"{name}.parquet").is_file()
    assert (out / "traces" / "DRV1.parquet").is_file()
    assert (out / "traces" / "DRV2.parquet").is_file()
    assert (out / "manifest.json").is_file() and (out / "race.json").is_file()
    assert (out / P.INDEX_NAME).is_file()
    assert {f.path for f in files} == {
        p.relative_to(out).as_posix() for p in out.rglob("*.parquet")
    }


def test_manifest_and_race_are_copied_byte_for_byte(src, tmp_path):
    P.convert_json_export(src, tmp_path / "out")
    for name in ("manifest.json", "race.json"):
        assert (tmp_path / "out" / name).read_bytes() == (src / name).read_bytes()


def test_the_rows_read_back_exactly_as_written(src, tmp_path):
    P.convert_json_export(src, tmp_path / "out")
    back = P.read_parquet_export(tmp_path / "out")
    expected = make_tables()
    for name in C.TABLE_NAMES:
        got = list(back.tables[name])
        want = expected[name]
        if name == "traces":
            want = sorted(want, key=lambda r: (r["driver_id"], r["sample_index"]))
        assert got == want, name


def test_unknown_stays_null_in_parquet(src, tmp_path):
    P.convert_json_export(src, tmp_path / "out")
    table = pq.read_table(tmp_path / "out" / "tables" / "laps.parquet")
    assert table.column("tyre_set_id").null_count == table.num_rows
    assert table.column("sector_1_s").null_count == table.num_rows
    assert table.column("lap_time_s").null_count == 0


def test_parquet_types_follow_the_contract(src, tmp_path):
    P.convert_json_export(src, tmp_path / "out")
    laps = pq.read_schema(tmp_path / "out" / "tables" / "laps.parquet")
    assert laps.field("lap_number").type == pa.int64()
    assert laps.field("lap_time_s").type == pa.float64()
    assert laps.field("pit_in").type == pa.bool_()
    assert laps.field("track_state").type == pa.string()
    assert laps.names == list(C.LapRow.model_fields)
    traces = pq.read_schema(tmp_path / "out" / "traces" / "DRV1.parquet")
    assert traces.names == [*C.trace_fixed_columns(), "tyre_temp_c_fl"]
    assert traces.field("tyre_temp_c_fl").type == pa.float64()
    assert traces.field("sample_index").type == pa.int64()


def test_an_empty_table_keeps_its_schema(src, tmp_path):
    # the fixture has one pit stop; make it empty
    shutil_dir = tmp_path / "empty"
    tables = make_tables()
    tables["pits"] = []
    manifest = make_manifest()
    manifest["tables"]["pits"]["row_count"] = 0
    write_json_export(shutil_dir, manifest, tables)
    P.convert_json_export(shutil_dir, tmp_path / "out")
    table = pq.read_table(tmp_path / "out" / "tables" / "pits.parquet")
    assert table.num_rows == 0 and table.column_names == list(C.PitRow.model_fields)


def test_the_conversion_is_deterministic(tmp_path):
    for n in ("a", "b"):
        write_json_export(tmp_path / f"json_{n}")
        P.convert_json_export(tmp_path / f"json_{n}", tmp_path / f"out_{n}")
    a = {
        p.relative_to(tmp_path / "out_a").as_posix(): p.read_bytes()
        for p in (tmp_path / "out_a").rglob("*")
        if p.is_file()
    }
    b = {
        p.relative_to(tmp_path / "out_b").as_posix(): p.read_bytes()
        for p in (tmp_path / "out_b").rglob("*")
        if p.is_file()
    }
    assert a == b


def test_the_index_records_each_file_and_its_source(src, tmp_path):
    files = P.convert_json_export(src, tmp_path / "out")
    index = json.loads((tmp_path / "out" / P.INDEX_NAME).read_bytes())
    assert index["format"] == "parquet"
    by_path = {f["path"]: f for f in index["files"]}
    assert set(by_path) == {f.path for f in files}
    laps = by_path["tables/laps.parquet"]
    assert laps["rows"] == 6
    assert laps["sha256"] == _sha((tmp_path / "out" / "tables" / "laps.parquet").read_bytes())
    manifest = json.loads((src / "manifest.json").read_bytes())
    source = {s["path"]: s["sha256"] for s in manifest["replay"]["files"]}
    assert laps["source_path"] == "laps.json" and laps["source_sha256"] == source["laps.json"]
    assert by_path["traces/DRV1.parquet"]["source_sha256"] == source["traces/DRV1.json"]


def test_objects_format_converts_to_the_same_parquet(tmp_path):
    write_json_export(tmp_path / "arrays", fmt="arrays")
    write_json_export(tmp_path / "objects", fmt="objects")
    P.convert_json_export(tmp_path / "arrays", tmp_path / "out_a")
    P.convert_json_export(tmp_path / "objects", tmp_path / "out_o")
    a = pq.read_table(tmp_path / "out_a" / "traces" / "DRV2.parquet")
    o = pq.read_table(tmp_path / "out_o" / "traces" / "DRV2.parquet")
    assert a.equals(o)


def test_a_source_file_that_does_not_match_its_manifest_hash_is_refused(src, tmp_path):
    (src / "laps.json").write_text("[]\n")
    with pytest.raises(P.ExportConversionError, match="laps.json"):
        P.convert_json_export(src, tmp_path / "out")


def test_a_missing_source_file_is_refused(src, tmp_path):
    (src / "traces" / "DRV1.json").unlink()
    with pytest.raises(P.ExportConversionError, match="DRV1"):
        P.convert_json_export(src, tmp_path / "out")


def test_an_array_row_of_the_wrong_width_is_refused(tmp_path):
    manifest = make_manifest()
    write_json_export(tmp_path / "json", manifest)
    path = tmp_path / "json" / "traces" / "DRV1.json"
    rows = json.loads(path.read_text())
    rows[0] = rows[0][:-1]
    path.write_text(json.dumps(rows))
    # re-hash so the refusal is about the shape, not the hash
    m = json.loads((tmp_path / "json" / "manifest.json").read_text())
    for f in m["replay"]["files"]:
        if f["path"] == "traces/DRV1.json":
            f["sha256"] = _sha(path.read_bytes())
    (tmp_path / "json" / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(P.ExportConversionError, match="width|columns"):
        P.convert_json_export(tmp_path / "json", tmp_path / "out")


def test_a_row_with_an_unknown_column_is_refused(tmp_path):
    tables = make_tables()
    tables["laps"][0]["surprise"] = 1
    write_json_export(tmp_path / "json", None, tables)
    with pytest.raises(P.ExportConversionError, match="surprise"):
        P.convert_json_export(tmp_path / "json", tmp_path / "out")


def test_an_existing_destination_is_never_overwritten(src, tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "keep.txt").write_text("x")
    with pytest.raises(P.ExportConversionError, match="not empty"):
        P.convert_json_export(src, tmp_path / "out")
    assert (tmp_path / "out" / "keep.txt").read_text() == "x"


def test_a_capability_manifest_is_not_a_replay_export(tmp_path):
    (tmp_path / "json").mkdir()
    (tmp_path / "json" / "manifest.json").write_text(json.dumps(make_manifest("capability")))
    with pytest.raises(P.ExportConversionError, match="replay"):
        P.convert_json_export(tmp_path / "json", tmp_path / "out")


# --- reading back and checking --------------------------------------------------------------------------


def test_the_checker_passes_a_converted_export(src, tmp_path):
    P.convert_json_export(src, tmp_path / "out")
    back = P.read_parquet_export(tmp_path / "out")
    found = X.check_replay_export(back.manifest, back.tables, X.load_settings())
    assert found == []


def test_the_lazy_trace_view_behaves_like_a_sequence(src, tmp_path):
    P.convert_json_export(src, tmp_path / "out")
    traces = P.read_parquet_export(tmp_path / "out").tables["traces"]
    assert len(traces) == 8
    assert traces[0]["driver_id"] == "DRV1" and traces[7]["driver_id"] == "DRV2"
    assert traces[7]["channels"] == {"tyre_temp_c_fl": 83.0}
    assert [r["sample_index"] for r in traces][:4] == [0, 1, 2, 3]
    assert traces[2]["sample_index"] == 2 and traces[1]["sample_index"] == 1  # random access


def test_a_tampered_parquet_file_is_caught_by_the_index(src, tmp_path):
    P.convert_json_export(src, tmp_path / "out")
    assert P.verify_parquet_files(tmp_path / "out") == []
    path = tmp_path / "out" / "tables" / "laps.parquet"
    path.write_bytes(path.read_bytes() + b"x")
    problems = P.verify_parquet_files(tmp_path / "out")
    assert problems and "laps.parquet" in problems[0]


def test_a_parquet_file_missing_from_disk_is_caught(src, tmp_path):
    P.convert_json_export(src, tmp_path / "out")
    (tmp_path / "out" / "traces" / "DRV2.parquet").rename(tmp_path / "out" / "traces" / "moved")
    problems = P.verify_parquet_files(tmp_path / "out")
    assert any("DRV2" in p for p in problems)
