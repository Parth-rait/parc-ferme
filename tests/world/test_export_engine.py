"""The race_export command and WorldExportEngine: a stored export run that must pass the contract checks."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from parc.runs.orchestrator import run_request
from parc.runs.request import request_hash
from parc.runs.status import RunStatus
from parc.runs.store import RunStore
from parc.world import export_engine as EE
from parc.world import export_parquet as P
from parc.world import validate as V
from parc.world.adapter import (
    WORLD_DIR,
    InvalidArgumentError,
    WorldEngineAdapter,
    WorldRunResult,
)
from parc.world.engine import WorldRaceEngine
from parc.world.export_engine import WorldExportEngine

from .conftest import make_manifest, make_tables
from .test_adapter import GOOD as ADAPTER_GOOD
from .test_adapter import fake_popen, no_process  # noqa: F401  (fixtures)
from .test_engine import COMMIT, OPTIONS, good_race, make_request
from .test_safety import make_world

S = RunStatus
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
HASH = "sha256:" + "a" * 64
EXPORT_ARGS = {**ADAPTER_GOOD, "cars": 2, "trace_hz": 10, "request_hash": HASH}


def export_request(trace_hz=10, laps=2, **kw):
    options = {**OPTIONS, "laps": laps, "cars": 2, "trace_hz": trace_hz}
    base = make_request(options, **kw)
    return base.model_copy(
        update={"solver": base.solver.model_copy(update={"name": "race_export"})}
    )


# --- the adapter command ----------------------------------------------------------------------------------


def test_race_export_is_an_allowlisted_command():
    assert "race_export" in WorldEngineAdapter().command_ids
    assert {"race_headless", "race_canonical"} <= set(WorldEngineAdapter().command_ids)


def test_race_export_argv_is_built_by_the_adapter_only(fake_popen, tmp_path):  # noqa: F811
    WorldEngineAdapter().run("race_export", EXPORT_ARGS, tmp_path / "run", 5)
    ((argv, kwargs),) = fake_popen.calls
    assert kwargs.get("shell", False) is False
    assert argv[1:5] == [
        "--disable-warning=THREE_CJS_DEPRECATED",
        "--import",
        "tsx",
        "scripts/parc/race-export.ts",
    ]
    pairs = {
        "--track": "rwanda_official_short",
        "--car": "f12026-car",
        "--laps": "1",
        "--cars": "2",
        "--seed": "1",
        "--damage": "off",
        "--trace-hz": "10",
        "--trace-format": "arrays",
        "--request-hash": HASH,
    }
    for flag, value in pairs.items():
        assert argv[argv.index(flag) + 1] == value
    out_dir = Path(argv[argv.index("--out-dir") + 1])
    assert out_dir == (tmp_path / "run").resolve() / "world_export"
    assert not out_dir.exists(), "the exporter makes its own directory and refuses a non-empty one"
    assert "--double-read" not in argv, "the read-twice test hook is never reachable from a request"
    assert not any(a in {"npm", "sh", "bash", "zsh", "-c"} for a in argv)
    assert (Path(kwargs["cwd"]) / "scripts/parc/race-export.ts").is_file()


def test_race_export_runs_with_the_same_environment_rules(fake_popen, tmp_path):  # noqa: F811
    WorldEngineAdapter().run("race_export", EXPORT_ARGS, tmp_path / "run", 5)
    env = fake_popen.calls[0][1]["env"]
    assert env["NEXT_PUBLIC_HOSTED_CONTENT"] == "0"
    assert set(env) <= {"PATH", "HOME", "NEXT_PUBLIC_HOSTED_CONTENT", "TMPDIR", "LANG"}


@pytest.mark.parametrize(
    "override",
    [
        {"trace_hz": 0},
        {"trace_hz": 121},
        {"trace_hz": -1},
        {"trace_hz": True},
        {"trace_hz": "10"},
        {"trace_hz": 10.0},
        {"request_hash": "abc"},
        {"request_hash": "sha256:" + "G" * 64},
        {"request_hash": "sha256:" + "a" * 63},
        {"request_hash": "sha256:" + "a" * 64 + "; ls"},
        {"request_hash": 5},
        {"track": "suzuka"},
        {"track": "rwanda_official; ls"},
        {"car": "lc26"},
        {"cars": 13},
        {"laps": 0},
        {"seed": -1},
        {"damage": "extreme"},
        {"out_dir": "/tmp/x"},
        {"out-dir": "/tmp/x"},
        {"trace_format": "objects"},
        {"double_read": 1},
    ],
)
def test_bad_race_export_arguments_are_rejected_without_a_process(no_process, tmp_path, override):  # noqa: F811
    with pytest.raises(InvalidArgumentError):
        WorldEngineAdapter().run("race_export", {**EXPORT_ARGS, **override}, tmp_path / "run", 5)
    assert not (tmp_path / "run" / "logs").exists()


@pytest.mark.parametrize("missing", ["trace_hz", "request_hash", "seed", "track"])
def test_race_export_arguments_are_all_required(no_process, tmp_path, missing):  # noqa: F811
    args = {k: v for k, v in EXPORT_ARGS.items() if k != missing}
    with pytest.raises(InvalidArgumentError):
        WorldEngineAdapter().run("race_export", args, tmp_path / "run", 5)


def test_the_other_commands_do_not_accept_export_arguments(no_process, tmp_path):  # noqa: F811
    for command in ("race_headless", "race_canonical"):
        with pytest.raises(InvalidArgumentError):
            WorldEngineAdapter().run(command, EXPORT_ARGS, tmp_path / "run", 5)


# --- the engine's request rules ---------------------------------------------------------------------------


def test_engine_identity_is_its_own_validator():
    engine = WorldExportEngine()
    assert engine.engine_id == WorldRaceEngine().engine_id == "world_full_physics"
    assert engine.validator_id != V.VALIDATOR_ID
    assert engine.validator_id == EE.VALIDATOR_ID
    assert engine.validator_code_sha256 != WorldRaceEngine().validator_code_sha256


def test_the_validator_hash_covers_every_file_that_judges_an_export():
    import parc.world.contracts as contracts
    import parc.world.export_checks as checks
    import parc.world.export_parquet as parquet

    h1 = EE.export_validator_sha256()
    assert h1.startswith("sha256:")
    names = EE.VALIDATOR_FILES
    for module in (EE, contracts, checks, parquet, V):
        assert Path(module.__file__).name in names
    assert "export_checks.yaml" in names


def test_a_good_export_request_has_no_problems(tmp_path):
    assert WorldExportEngine(world_dir=make_world(tmp_path)).validate(export_request()) == []


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda o: o.pop("trace_hz"), "trace_hz"),
        (lambda o: o.update(trace_hz=0), "trace_hz"),
        (lambda o: o.update(trace_hz=121), "trace_hz"),
        (lambda o: o.update(trace_hz=True), "trace_hz"),
        (lambda o: o.update(trace_hz=2.5), "trace_hz"),
        (lambda o: o.update(seed=1), "seed"),
        (lambda o: o.update(extra=1), "extra"),
        (lambda o: o.update(track="elsewhere"), "track"),
        (lambda o: o.update(cars=13), "cars"),
    ],
)
def test_bad_export_requests_are_problems(tmp_path, mutate, needle):
    request = export_request()
    options = dict(request.solver.options)
    mutate(options)
    bad = request.model_copy(
        update={"solver": request.solver.model_copy(update={"options": options})}
    )
    problems = WorldExportEngine(world_dir=make_world(tmp_path)).validate(bad)
    assert any(needle in p for p in problems), problems


def test_the_race_engine_still_refuses_an_export_request(tmp_path):
    problems = WorldRaceEngine(world_dir=make_world(tmp_path)).validate(export_request())
    assert any("race_canonical" in p for p in problems)


def test_the_export_engine_refuses_a_race_canonical_request(tmp_path):
    problems = WorldExportEngine(world_dir=make_world(tmp_path)).validate(make_request())
    assert any("race_export" in p for p in problems)


def test_a_bad_tree_is_rejected_for_exports_too(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_text("tampered")
    problems = WorldExportEngine(world_dir=world).validate(export_request())
    assert any("src/a.ts" in p for p in problems)


# --- a fake World that writes a JSON export ---------------------------------------------------------------


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def make_world_export(request, world_commit=COMMIT, *, mutate=None) -> dict:
    """Fixtures shaped like a real exporter run for this request: files as the World writes them."""
    laps = request.solver.options["laps"]
    race = good_race(laps=laps, cars=2)
    text = json.dumps(race)
    tables = json.loads(json.dumps(make_tables()).replace("DRV1", "KIG").replace("DRV2", "MUS"))
    tables["laps"] = [r for r in tables["laps"] if r["lap_number"] <= laps]
    for row in tables["laps"]:
        i = ["KIG", "MUS"].index(row["driver_id"])
        row["lap_time_s"] = race["cars"][i]["lap_times_ms"][row["lap_number"] - 1] / 1000
    tables["grid"] = tables["grid"][:2]
    manifest = json.loads(json.dumps(make_manifest()).replace("DRV1", "KIG").replace("DRV2", "MUS"))
    manifest["world_commit"] = world_commit
    manifest["run_linkage"] = {
        "run_id": None,
        "request_hash": request_hash(request),
        "reason": "the run id is assigned by the run store after the export",
    }
    manifest["replay"]["inputs"] = {**request.solver.options, "seed": request.execution.seed}
    manifest["replay"]["trace"]["requested_hz"] = float(request.solver.options["trace_hz"])
    manifest["replay"]["drivers"] = ["KIG", "MUS"]
    manifest["tables"]["laps"]["row_count"] = len(tables["laps"])
    if mutate:
        mutate(manifest, tables, race)
        text = json.dumps(race)
    return {"manifest": manifest, "tables": tables, "race_text": text}


def write_world_export(root: Path, doc: dict) -> None:
    from .test_export_parquet import write_json_export

    manifest = copy.deepcopy(doc["manifest"])
    write_json_export(root, manifest, doc["tables"])
    # write_json_export wrote its own race.json; put the request's race there and re-hash it
    (root / "race.json").write_text(doc["race_text"])
    m = json.loads((root / "manifest.json").read_text())
    m["replay"]["race_result"]["sha256"] = _sha(doc["race_text"].encode())
    (root / "manifest.json").write_text(json.dumps(m))


class FakeExportAdapter:
    def __init__(self, status="succeeded", mutate=None, world_commit=COMMIT):
        self.status, self.mutate, self.world_commit = status, mutate, world_commit
        self.calls: list = []

    def run(self, command_id, args, run_dir, timeout_s):
        self.calls.append((command_id, dict(args), Path(run_dir), timeout_s))
        run_dir = Path(run_dir)
        (run_dir / "logs").mkdir(parents=True, exist_ok=True)
        (run_dir / "logs/stdout.log").write_bytes(b"out\n")
        (run_dir / "logs/stderr.log").write_bytes(b"err\n")
        request = export_request(laps=args["laps"])
        if self.status == "succeeded":
            doc = make_world_export(request, self.world_commit, mutate=self.mutate)
            assert args["request_hash"] == request_hash(request)
            write_world_export(run_dir / "world_export", doc)
        node = shutil.which("node") or "node"
        argv = (node, "--import", "tsx", "scripts/parc/race-export.ts")
        return WorldRunResult(
            self.status,
            0 if self.status == "succeeded" else None,
            1.5,
            argv,
            run_dir / "logs/stdout.log",
            run_dir / "logs/stderr.log",
        )


@needs_node
def test_execute_converts_the_world_export_into_the_stored_layout(tmp_path):
    adapter = FakeExportAdapter()
    staging = tmp_path / "stage"
    staging.mkdir()
    request = export_request()
    result = WorldExportEngine(adapter=adapter).execute(request, staging)
    command, args, _, timeout = adapter.calls[0]
    assert command == "race_export"
    assert args == {
        **OPTIONS,
        "laps": 2,
        "cars": 2,
        "seed": 1,
        "trace_hz": 10,
        "request_hash": request_hash(request),
    }
    assert timeout == 300
    assert result.status == "succeeded"
    assert set(result.outputs) == {
        "outputs/export/manifest.json",
        "outputs/export/race.json",
        "outputs/export/parquet_index.json",
        *(
            f"outputs/export/tables/{t}.parquet"
            for t in ("laps", "pits", "race_control", "intervals", "grid", "weather")
        ),
        "outputs/export/traces/KIG.parquet",
        "outputs/export/traces/MUS.parquet",
        "provenance.json",
    }
    assert all((staging / o).is_file() for o in result.outputs)
    stable = json.loads((staging / "provenance.json").read_bytes())["stable"]
    assert stable["adapter_command_id"] == "race_export"
    assert stable["request_hash"] == request_hash(request)
    assert "--double-read" not in json.dumps(stable["adapter_argv"])


@needs_node
def test_the_raw_json_is_not_part_of_the_stored_outputs(tmp_path):
    staging = tmp_path / "stage"
    staging.mkdir()
    result = WorldExportEngine(adapter=FakeExportAdapter()).execute(export_request(), staging)
    assert not [
        o
        for o in result.outputs
        if "world_export" in o
        or o.endswith(".json")
        and "export/" not in o
        and o != "provenance.json"
    ]


@needs_node
@pytest.mark.parametrize("status", ["failed", "timed_out"])
def test_a_failed_export_is_reported_and_keeps_provenance(tmp_path, status):
    staging = tmp_path / "stage"
    staging.mkdir()
    result = WorldExportEngine(adapter=FakeExportAdapter(status)).execute(export_request(), staging)
    assert result.status == status and result.outputs == ()
    assert (staging / "provenance.json").is_file()


@needs_node
def test_a_world_export_that_does_not_convert_fails_the_run_with_the_reason(tmp_path):
    def break_it(manifest, tables, race):
        tables["laps"][0]["surprise"] = 1

    store = RunStore(tmp_path / "store")
    engine = WorldExportEngine(adapter=FakeExportAdapter(mutate=break_it))
    run_id = run_request(store, engine, export_request())
    assert store.status(run_id) is S.FAILED
    assert "surprise" in store.failure_reason(run_id)


# --- check_outputs -------------------------------------------------------------------------------------------


def staged_run(tmp_path, *, mutate=None, world_commit=COMMIT, request=None):
    request = request or export_request()
    staging = tmp_path / "stage"
    staging.mkdir()
    adapter = FakeExportAdapter(mutate=mutate, world_commit=world_commit)
    engine = WorldExportEngine(adapter=adapter)
    result = engine.execute(request, staging)
    assert result.status == "succeeded"
    return engine, request, staging


def failed(checks):
    return {c["name"] for c in checks if not c["ok"]}


@needs_node
def test_a_good_export_passes_every_check(tmp_path):
    engine, request, staging = staged_run(tmp_path)
    ok, checks = engine.check_outputs(request, staging)
    assert ok, [c for c in checks if not c["ok"]]
    names = {c["name"] for c in checks}
    assert {
        "export_contract",
        "export_manifest_matches_request",
        "export_race_hash",
        "export_drivers_match_race",
        "export_laps_match_race",
        "export_parquet_files",
        "provenance_present",
        "validator_build_matches",
        "schema_version",
        "inputs_match_request",
    } <= names


@needs_node
def test_the_existing_race_checks_run_on_the_export_race_file(tmp_path):
    engine, request, staging = staged_run(tmp_path)
    race = staging / "outputs/export/race.json"
    doc = json.loads(race.read_text())
    doc["inputs"]["seed"] = 99
    race.write_text(json.dumps(doc))
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "inputs_match_request" in failed(checks)
    assert "export_race_hash" in failed(checks)


@needs_node
def test_a_contract_violation_in_the_stored_tables_fails_the_contract_check(tmp_path):
    def bad_values(manifest, tables, race):
        tables["laps"][0]["tyre_set_id"] = "set-9"  # declared not_yet_exported, must be null

    engine, request, staging = staged_run(tmp_path, mutate=bad_values)
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "export_contract" in failed(checks)
    detail = next(c for c in checks if c["name"] == "export_contract")["detail"]
    assert "unavailable_column_has_values" in detail


@needs_node
def test_warnings_alone_do_not_fail_the_contract_check(tmp_path):
    def warn(manifest, tables, race):
        tables["traces"][1]["channels"]["tyre_temp_c_fl"] = 999.0  # outside the declared validity

    engine, request, staging = staged_run(tmp_path, mutate=warn)
    ok, checks = engine.check_outputs(request, staging)
    assert ok, [c for c in checks if not c["ok"]]
    detail = next(c for c in checks if c["name"] == "export_contract")["detail"]
    assert "channel_out_of_validity" in detail and "warning" in detail


@needs_node
def test_a_different_world_commit_fails(tmp_path):
    engine, request, staging = staged_run(tmp_path, world_commit="e" * 40)
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "export_manifest_matches_request" in failed(checks)


@needs_node
@pytest.mark.parametrize(
    "mutate",
    [
        lambda m, t, r: m["replay"]["inputs"].update(track="elsewhere"),
        lambda m, t, r: m["replay"]["inputs"].update(laps=9),
        lambda m, t, r: m["replay"]["inputs"].update(seed=5),
        lambda m, t, r: m["run_linkage"].update(request_hash="sha256:" + "9" * 64),
        lambda m, t, r: m["run_linkage"].update(request_hash=None, reason="x"),
        lambda m, t, r: m["replay"]["trace"].update(requested_hz=60.0),
    ],
    ids=["track", "laps", "seed", "request_hash", "no_request_hash", "trace_hz"],
)
def test_the_manifest_must_describe_this_request(tmp_path, mutate):
    engine, request, staging = staged_run(tmp_path, mutate=mutate)
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "export_manifest_matches_request" in failed(checks)


@needs_node
def test_drivers_must_be_the_races_cars_in_order(tmp_path):
    engine, request, staging = staged_run(tmp_path)
    path = staging / "outputs/export/manifest.json"
    m = json.loads(path.read_text())
    m["replay"]["drivers"] = ["MUS", "KIG"]
    path.write_text(json.dumps(m))
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "export_drivers_match_race" in failed(checks)


@needs_node
def test_lap_times_in_the_table_must_equal_the_races_lap_times(tmp_path):
    def drift(manifest, tables, race):
        race["cars"][0]["lap_times_ms"][0] += 5

    engine, request, staging = staged_run(tmp_path, mutate=drift)
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "export_laps_match_race" in failed(checks)


@needs_node
def test_a_tampered_parquet_file_fails_the_file_check(tmp_path):
    engine, request, staging = staged_run(tmp_path)
    path = staging / "outputs/export/tables/grid.parquet"
    path.write_bytes(path.read_bytes() + b"0")
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "export_parquet_files" in failed(checks)


@needs_node
def test_a_missing_output_fails_without_raising(tmp_path):
    engine, request, staging = staged_run(tmp_path)
    (staging / "outputs/export/manifest.json").unlink()
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "export_contract" in failed(checks)


@needs_node
def test_a_report_from_another_validator_build_fails(tmp_path):
    engine, request, staging = staged_run(tmp_path)
    (staging / "validation").mkdir()
    (staging / "validation/report.json").write_text(
        json.dumps({"validator_code_sha256": "sha256:" + "0" * 64})
    )
    ok, checks = engine.check_outputs(request, staging)
    assert not ok and "validator_build_matches" in failed(checks)


# --- through the orchestrator ---------------------------------------------------------------------------------


@needs_node
def test_a_fake_export_run_completes_and_verifies(tmp_path):
    store = RunStore(tmp_path / "store")
    run_id = run_request(store, WorldExportEngine(adapter=FakeExportAdapter()), export_request())
    assert store.status(run_id) is S.COMPLETED, store.failure_reason(run_id)
    assert store.verify_completed(run_id) == []
    arts = store.list_artifacts(run_id)
    assert "outputs/export/manifest.json" in arts and "outputs/export/traces/KIG.parquet" in arts
    assert "outputs/export/world_export" not in " ".join(arts)
    report = json.loads((store.run_dir(run_id) / "validation/report.json").read_bytes())
    assert report["validator_id"] == EE.VALIDATOR_ID
    assert report["validator_code_sha256"] == EE.export_validator_sha256()
    assert report["result"] == "pass"


@needs_node
def test_a_contract_violation_never_completes(tmp_path):
    def bad(manifest, tables, race):
        tables["laps"][0]["lap_time_s"] = -1.0

    store = RunStore(tmp_path / "store")
    run_id = run_request(
        store, WorldExportEngine(adapter=FakeExportAdapter(mutate=bad)), export_request()
    )
    assert store.status(run_id) is S.FAILED
    assert "export_contract" in store.failure_reason(run_id) or "convert" in store.failure_reason(
        run_id
    )


@needs_node
def test_race_canonical_runs_are_unchanged_by_the_export_engine(tmp_path):
    from .test_engine import FakeAdapter

    store = RunStore(tmp_path / "store")
    run_id = run_request(store, WorldRaceEngine(adapter=FakeAdapter()), make_request())
    assert store.status(run_id) is S.COMPLETED, store.failure_reason(run_id)
    report = json.loads((store.run_dir(run_id) / "validation/report.json").read_bytes())
    assert report["validator_id"] == V.VALIDATOR_ID


# --- one real export run -----------------------------------------------------------------------------------


def _world_ready():
    return shutil.which("node") is not None and (WORLD_DIR / "node_modules").is_dir()


SEED1_HASH = "sha256:dcad55fe00f2b64216a5a1773ec77a11659a43218f5773c57b5319bb435c3d1f"


@pytest.mark.skipif(not _world_ready(), reason="node or world/node_modules is missing")
def test_real_world_export_end_to_end(tmp_path):
    store = RunStore(tmp_path / "store")
    request = export_request(trace_hz=10, laps=1)
    run_id = run_request(store, WorldExportEngine(), request)
    assert store.status(run_id) is S.COMPLETED, store.failure_reason(run_id)
    assert store.verify_completed(run_id) == []
    arts = store.list_artifacts(run_id)
    assert arts["outputs/export/race.json"] == SEED1_HASH, "the export's race is the canonical race"
    assert {
        "outputs/export/manifest.json",
        "outputs/export/tables/laps.parquet",
        "outputs/export/traces/KIG.parquet",
        "outputs/export/traces/MUS.parquet",
        "provenance.json",
    } <= set(arts)
    back = P.read_parquet_export(store.run_dir(run_id) / "outputs/export")
    assert back.manifest["run_linkage"]["request_hash"] == request_hash(request)
    assert back.manifest["export_kind"] == "replay"
    assert len(back.tables["laps"]) == 2 and len(back.tables["traces"]) > 100
    print(f"\nreal export run {run_id}: {store.status(run_id).value}")
    for rel, digest in sorted(arts.items()):
        print(f"  {rel}  {digest}")
