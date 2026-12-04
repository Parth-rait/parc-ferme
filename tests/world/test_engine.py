"""WorldRaceEngine, the race-output validator, and one real World race through run_request."""

import copy
import json
import math
import platform
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from parc.runs.canonical import content_hash
from parc.runs.orchestrator import run_request
from parc.runs.request import SimulationRequest, request_hash
from parc.runs.status import RunStatus
from parc.runs.store import RunStore
from parc.world import validate as V
from parc.world.adapter import WORLD_DIR, WorldRunResult
from parc.world.engine import WorldRaceEngine

S = RunStatus
UPSTREAM = json.loads((WORLD_DIR / "UPSTREAM.json").read_text())
COMMIT = UPSTREAM["pinned_sha"]
H = "sha256:" + "a" * 64
CANONICAL_HASHES = json.loads((WORLD_DIR.parent / "config/world/canonical_hashes.json").read_text(encoding="utf-8"))


def canonical_seed1_hash() -> str:
    """The canonical race hash for this platform (config/world/canonical_hashes.json); an unlisted platform fails."""
    key = f"{platform.system().lower()}-{platform.machine().lower()}"
    entry = CANONICAL_HASHES["platforms"].get(key)
    assert entry is not None, f"no canonical race hash for platform {key}: add it to config/world/canonical_hashes.json"
    return entry["seed1"]


SEED1_HASH = canonical_seed1_hash()
OPTIONS = {
    "track": "rwanda_official_short",
    "car": "f12026-car",
    "laps": 1,
    "cars": 2,
    "damage": "off",
}
EXPECTED = {**OPTIONS, "seed": 1}


def make_request(options=None, *, seed=1, commit=COMMIT, **overrides) -> SimulationRequest:
    base = {
        "schema_version": "1.0",
        "request_id": "req-1",
        "run_kind": "world_race",
        "engine": "world_full_physics",
        "fidelity": "full_physics",
        "created_at_utc": datetime(2026, 11, 26, 12, 0, tzinfo=UTC),
        "configuration": {"car_config_hash": H},
        "execution": {
            "seed": seed,
            "max_runtime_s": 300,
            "resource_profile": "local_cpu",
            "output_profile": "race",
        },
        "solver": {
            "name": "race_canonical",
            "options": dict(OPTIONS if options is None else options),
        },
        "world_commit": commit,
    }
    base.update(overrides)
    return SimulationRequest.model_validate(base)


# ---- the validator ---------------------------------------------------------------------------


def good_race(laps=2, cars=2):
    codes = ["KIG", "MUS", "NYA", "HUY"][:cars]
    return {
        "schema_version": "parc.race-canonical/1",
        "world_commit": COMMIT,
        "inputs": {**EXPECTED, "laps": laps, "cars": cars, "learning": False, "skill": 70},
        "final_order": list(codes),
        "finished": True,
        "sim_end_time_s": 201.5,
        "cars": [
            {
                "code": code,
                "position": i + 1,
                "retired": False,
                "race_time_s": 200.0 + i,
                "lap_times_ms": [100000 + i, 99000 + i][:laps],
            }
            for i, code in enumerate(codes)
        ],
    }


def run_checks(race, laps=2, cars=2, commit=COMMIT):
    expected = {**EXPECTED, "laps": laps, "cars": cars}
    return V.validate_race_output(race, expected, commit)


def failed(checks):
    return {c["name"] for c in checks if not c["ok"]}


def test_validator_has_an_id_and_a_version():
    assert V.VALIDATOR_ID and V.VALIDATOR_VERSION
    assert isinstance(V.VALIDATOR_VERSION, str)


def test_a_good_race_passes_every_check():
    ok, checks = run_checks(good_race())
    assert ok is True
    assert failed(checks) == set()
    names = {c["name"] for c in checks}
    assert {
        "schema_version",
        "inputs_match_request",
        "learning_off",
        "world_commit",
        "car_count",
        "final_order_permutation",
        "finished",
        "lap_times_valid",
        "lap_count",
        "sim_end_time",
        "no_nan",
    } <= names
    assert all(set(c) == {"name", "ok", "detail"} for c in checks)


def _set(path, value):
    def mutate(race):
        target = race
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return mutate


def _drop(key):
    def mutate(race):
        del race[key]

    return mutate


VIOLATIONS = [
    ("schema_version", _set(["schema_version"], "parc.race-canonical/2")),
    ("schema_version", _drop("schema_version")),
    ("inputs_match_request", _set(["inputs", "track"], "rwanda_official")),
    ("inputs_match_request", _set(["inputs", "car"], "lc26")),
    ("inputs_match_request", _set(["inputs", "laps"], 3)),
    ("inputs_match_request", _set(["inputs", "cars"], 3)),
    ("inputs_match_request", _set(["inputs", "seed"], 2)),
    ("inputs_match_request", _set(["inputs", "damage"], "full")),
    ("inputs_match_request", _drop("inputs")),
    ("learning_off", _set(["inputs", "learning"], True)),
    ("learning_off", _set(["inputs", "learning"], 0)),
    ("world_commit", _set(["world_commit"], "f" * 40)),
    ("world_commit", _drop("world_commit")),
    ("car_count", lambda r: r["cars"].pop()),
    ("final_order_permutation", _set(["final_order"], ["KIG", "KIG"])),
    ("final_order_permutation", _set(["final_order"], ["KIG", "ZZZ"])),
    ("final_order_permutation", _set(["final_order"], ["KIG"])),
    ("finished", _set(["finished"], False)),
    ("finished", _set(["finished"], 1)),
    ("lap_times_valid", _set(["cars", 0, "lap_times_ms", 0], 0)),
    ("lap_times_valid", _set(["cars", 0, "lap_times_ms", 0], -5)),
    ("lap_times_valid", _set(["cars", 1, "lap_times_ms", 1], None)),
    ("lap_times_valid", _set(["cars", 1, "lap_times_ms", 1], "99000")),
    ("lap_times_valid", _set(["cars", 0, "lap_times_ms", 0], math.inf)),
    ("lap_times_valid", _set(["cars", 0, "lap_times_ms", 0], True)),
    ("lap_count", _set(["cars", 0, "lap_times_ms"], [100000])),
    ("lap_count", _set(["cars", 1, "lap_times_ms"], [1, 2, 3])),
    ("sim_end_time", _set(["sim_end_time_s"], 0)),
    ("sim_end_time", _set(["sim_end_time_s"], -1.0)),
    ("sim_end_time", _set(["sim_end_time_s"], math.inf)),
    ("sim_end_time", _drop("sim_end_time_s")),
    ("no_nan", _set(["sim_end_time_s"], math.nan)),
    ("no_nan", _set(["cars", 0, "race_time_s"], math.nan)),
    ("no_nan", lambda r: r["cars"][0].update(extra={"deep": [1.0, math.nan]})),
]


@pytest.mark.parametrize("rule,mutate", VIOLATIONS)
def test_each_rule_fails_when_violated(rule, mutate):
    race = good_race()
    mutate(race)
    ok, checks = run_checks(race)
    assert ok is False
    assert rule in failed(checks), failed(checks)


def test_a_check_failing_does_not_stop_the_others():
    race = good_race()
    race["finished"] = False
    race["inputs"]["seed"] = 99
    ok, checks = run_checks(race)
    assert ok is False
    assert {"finished", "inputs_match_request"} <= failed(checks)
    assert len(checks) >= 11


def test_a_retired_car_is_not_held_to_the_lap_count():
    race = good_race()
    race["cars"][1]["retired"] = True
    race["cars"][1]["race_time_s"] = None
    race["cars"][1]["lap_times_ms"] = [100000]
    ok, checks = run_checks(race)
    assert ok is True, failed(checks)


def test_validator_does_not_mutate_its_input():
    race = good_race()
    before = copy.deepcopy(race)
    run_checks(race)
    assert race == before


def test_malformed_documents_fail_without_raising():
    for bad in (None, [], "text", 3, {}, {"cars": "x", "inputs": [], "final_order": 5}):
        ok, checks = V.validate_race_output(bad, EXPECTED, COMMIT)
        assert ok is False
        assert failed(checks)


def test_race_file_with_nan_token_fails(tmp_path):
    race = good_race()
    text = json.dumps(race).replace("201.5", "NaN")
    path = tmp_path / "race.json"
    path.write_text(text)
    ok, checks = V.validate_race_file(path, {**EXPECTED, "laps": 2, "cars": 2}, COMMIT)
    assert ok is False
    assert {"parse"} <= failed(checks) or "no_nan" in failed(checks)


def test_race_file_missing_or_not_json_fails(tmp_path):
    expected = {**EXPECTED, "laps": 2, "cars": 2}
    ok, checks = V.validate_race_file(tmp_path / "nope.json", expected, COMMIT)
    assert ok is False and "parse" in failed(checks)
    (tmp_path / "bad.json").write_text("{not json")
    ok, checks = V.validate_race_file(tmp_path / "bad.json", expected, COMMIT)
    assert ok is False and "parse" in failed(checks)
    (tmp_path / "good.json").write_text(json.dumps(good_race()))
    ok, checks = V.validate_race_file(tmp_path / "good.json", expected, COMMIT)
    assert ok is True, failed(checks)


def good_audit():
    zero = {
        "crypto_calls": 0,
        "math_random_other": 0,
        "math_random_three_uuid": 1560,
        "monotonic_clock_reads": 0,
        "system_clock_reads": 0,
    }
    return {
        "schema_version": "parc.race-canonical-audit/1",
        "probe_version": "parc.determinism-probe/2",
        "world_commit": COMMIT,
        "race_inputs": dict(OPTIONS, seed=1),
        "entropy_probe": {"during_race": zero, "at_module_load": {}},
    }


@pytest.mark.parametrize(
    "rule,mutate",
    [
        ("audit_schema", _set(["schema_version"], "x")),
        ("audit_inputs_match_request", _set(["race_inputs", "seed"], 5)),
        ("audit_world_commit", _set(["world_commit"], "e" * 40)),
        ("no_unseeded_draws", _set(["entropy_probe", "during_race", "math_random_other"], 1)),
        ("no_unseeded_draws", _set(["entropy_probe", "during_race", "system_clock_reads"], 2)),
        ("no_unseeded_draws", _set(["entropy_probe", "during_race", "monotonic_clock_reads"], 1)),
        ("no_unseeded_draws", _set(["entropy_probe", "during_race", "crypto_calls"], 1)),
        ("no_unseeded_draws", _drop("entropy_probe")),
    ],
)
def test_audit_rules_fail_when_violated(rule, mutate):
    assert V.validate_audit(good_audit(), EXPECTED, COMMIT)[0] is True
    audit = good_audit()
    mutate(audit)
    ok, checks = V.validate_audit(audit, EXPECTED, COMMIT)
    assert ok is False
    assert rule in failed(checks)


# ---- the engine without a process -------------------------------------------------------------


def test_engine_identity():
    engine = WorldRaceEngine()
    assert engine.engine_id == "world_full_physics"
    assert engine.validator_id == V.VALIDATOR_ID
    assert engine.validator_version == V.VALIDATOR_VERSION


def test_good_request_has_no_problems():
    assert WorldRaceEngine().validate(make_request()) == []


def test_the_race_parameters_are_part_of_the_hashed_request():
    base = request_hash(make_request())
    assert request_hash(make_request({**OPTIONS, "laps": 2})) != base
    assert request_hash(make_request({**OPTIONS, "track": "rwanda_official"})) != base
    assert request_hash(make_request(seed=2)) != base
    assert request_hash(make_request(request_id="other")) == base


def _bad(**kw):
    return kw


@pytest.mark.parametrize(
    "request_kwargs,needle",
    [
        (_bad(commit="0" * 40), "world_commit"),
        (_bad(options={**OPTIONS, "track": "suzuka"}), "track"),
        (_bad(options={**OPTIONS, "car": "lc26"}), "car"),
        (_bad(options={**OPTIONS, "laps": 0}), "laps"),
        (_bad(options={**OPTIONS, "laps": 101}), "laps"),
        (_bad(options={**OPTIONS, "laps": True}), "laps"),
        (_bad(options={**OPTIONS, "laps": 1.5}), "laps"),
        (_bad(options={**OPTIONS, "cars": 13}), "cars"),
        (_bad(options={**OPTIONS, "damage": "lots"}), "damage"),
        (_bad(options={**OPTIONS, "extra": 1}), "extra"),
        (_bad(options={k: v for k, v in OPTIONS.items() if k != "damage"}), "damage"),
        (_bad(options={**OPTIONS, "seed": 5}), "seed"),
        (_bad(seed=2**31), "seed"),
        (_bad(solver={"name": "race_headless", "options": dict(OPTIONS)}), "solver.name"),
        (_bad(solver={"options": dict(OPTIONS)}), "solver.name"),
        (
            _bad(
                execution={
                    "seed": 1,
                    "replicate_count": 2,
                    "max_runtime_s": 300,
                    "resource_profile": "local_cpu",
                    "output_profile": "race",
                }
            ),
            "replicate_count",
        ),
        (_bad(run_kind="comparison"), "run_kind"),
    ],
)
def test_bad_requests_are_problems(request_kwargs, needle):
    kwargs = dict(request_kwargs)
    options = kwargs.pop("options", None)
    request = make_request(options, **kwargs)
    problems = WorldRaceEngine().validate(request)
    assert problems, "expected at least one problem"
    assert any(needle in p for p in problems), problems


class FakeAdapter:
    def __init__(self, status="succeeded", write=True):
        self.status = status
        self.write = write
        self.calls: list = []
        self.wall = 1.25

    def run(self, command_id, args, run_dir, timeout_s):
        self.calls.append((command_id, dict(args), Path(run_dir), timeout_s))
        run_dir = Path(run_dir)
        (run_dir / "logs").mkdir(parents=True, exist_ok=True)
        (run_dir / "outputs").mkdir(parents=True, exist_ok=True)
        (run_dir / "logs/stdout.log").write_bytes(b"out\n")
        (run_dir / "logs/stderr.log").write_bytes(b"err\n")
        if self.write:
            race = good_race(laps=args["laps"], cars=args["cars"])
            (run_dir / "outputs/race.json").write_text(json.dumps(race))
            (run_dir / "outputs/race_audit.json").write_text(json.dumps(good_audit()))
        node = shutil.which("node") or "node"
        argv = (
            node,
            "--import",
            "tsx",
            "scripts/parc/race-canonical.ts",
            "--out",
            str(run_dir.resolve() / "outputs" / "race.json"),
        )
        return WorldRunResult(
            self.status,
            0 if self.status == "succeeded" else None,
            self.wall,
            argv,
            run_dir / "logs/stdout.log",
            run_dir / "logs/stderr.log",
        )


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@needs_node
def test_execute_maps_the_request_to_the_adapter_and_records_provenance(tmp_path):
    adapter = FakeAdapter()
    engine = WorldRaceEngine(adapter=adapter)
    staging = tmp_path / "stage"
    staging.mkdir()
    request = make_request(seed=7)
    result = engine.execute(request, staging)
    (command, args, run_dir, timeout) = adapter.calls[0]
    assert command == "race_canonical"
    assert args == {**OPTIONS, "seed": 7}
    assert run_dir == staging
    assert timeout == 300
    assert result.status == "succeeded"
    assert set(result.outputs) == {
        "outputs/race.json",
        "outputs/race_audit.json",
        "provenance.json",
    }
    prov = json.loads((staging / "provenance.json").read_bytes())
    stable = prov["stable"]
    assert stable["world_commit"] == COMMIT
    assert stable["world_manifest_sha256"] == content_hash(
        (WORLD_DIR / "MANIFEST.sha256").read_bytes()
    )
    assert stable["world_package_lock_sha256"] == content_hash(
        (WORLD_DIR / "package-lock.json").read_bytes()
    )
    assert stable["node_executable"].endswith("node")
    assert stable["node_version"].startswith("v")
    assert stable["platform"] and stable["machine"]
    assert stable["adapter_command_id"] == "race_canonical"
    assert str(staging) not in json.dumps(prov), (
        "the staging path is not stable and must not appear"
    )
    assert "<staging>" in json.dumps(stable["adapter_argv"])
    assert prov["wall_clock_not_reproducible"] == {"execution_wall_time_s": 1.25}


@needs_node
def test_provenance_stable_part_does_not_depend_on_wall_time_or_staging(tmp_path):
    parts = []
    for n, wall in enumerate((1.0, 9.0)):
        adapter = FakeAdapter()
        adapter.wall = wall
        staging = tmp_path / f"s{n}"
        staging.mkdir()
        WorldRaceEngine(adapter=adapter).execute(make_request(), staging)
        parts.append(json.loads((staging / "provenance.json").read_bytes()))
    assert parts[0]["stable"] == parts[1]["stable"]
    assert parts[0]["wall_clock_not_reproducible"] != parts[1]["wall_clock_not_reproducible"]


@needs_node
@pytest.mark.parametrize("adapter_status", ["failed", "timed_out"])
def test_execute_reports_adapter_failure_and_keeps_provenance(tmp_path, adapter_status):
    adapter = FakeAdapter(status=adapter_status, write=False)
    staging = tmp_path / "stage"
    staging.mkdir()
    result = WorldRaceEngine(adapter=adapter).execute(make_request(), staging)
    assert result.status == adapter_status
    assert result.outputs == ()
    assert (staging / "provenance.json").exists()


@needs_node
def test_check_outputs_runs_the_race_and_audit_validators(tmp_path):
    engine = WorldRaceEngine(adapter=FakeAdapter())
    staging = tmp_path / "stage"
    staging.mkdir()
    request = make_request()
    engine.execute(request, staging)
    ok, checks = engine.check_outputs(request, staging)
    assert ok is True, [c for c in checks if not c["ok"]]
    names = {c["name"] for c in checks}
    assert {"final_order_permutation", "audit_schema", "no_unseeded_draws"} <= names
    # a race whose seed is not the request's is refused
    ok, checks = engine.check_outputs(make_request(seed=9), staging)
    assert ok is False
    assert "inputs_match_request" in failed(checks)
    # a missing file is a failed check, not an exception
    (staging / "outputs/race.json").unlink()
    ok, checks = engine.check_outputs(request, staging)
    assert ok is False


@needs_node
def test_commit_mismatch_is_rejected_before_any_process(tmp_path):
    store = RunStore(tmp_path / "store")
    adapter = FakeAdapter()
    run_id = run_request(store, WorldRaceEngine(adapter=adapter), make_request(commit="0" * 40))
    assert store.status(run_id) is S.REJECTED
    assert adapter.calls == []
    report = json.loads((store.run_dir(run_id) / "validation/report.json").read_bytes())
    assert report["result"] == "rejected"
    assert any("world_commit" in p for p in report["problems"])
    assert report["validator_id"] == V.VALIDATOR_ID


@needs_node
def test_a_fake_world_run_completes_through_the_orchestrator(tmp_path):
    store = RunStore(tmp_path / "store")
    run_id = run_request(store, WorldRaceEngine(adapter=FakeAdapter()), make_request())
    assert store.status(run_id) is S.COMPLETED, store.failure_reason(run_id)
    assert store.verify_completed(run_id) == []
    report = json.loads((store.run_dir(run_id) / "validation/report.json").read_bytes())
    assert report["validator_id"] == V.VALIDATOR_ID
    assert report["validator_version"] == V.VALIDATOR_VERSION


@needs_node
def test_a_world_timeout_never_completes(tmp_path):
    store = RunStore(tmp_path / "store")
    run_id = run_request(
        store, WorldRaceEngine(adapter=FakeAdapter("timed_out", write=False)), make_request()
    )
    assert store.status(run_id) is S.FAILED
    assert "timed out" in store.failure_reason(run_id)
    assert (store.run_dir(run_id) / "incomplete/logs/stdout.log").read_bytes() == b"out\n"


# ---- one real race ---------------------------------------------------------------------------


def _world_ready():
    return shutil.which("node") is not None and (WORLD_DIR / "node_modules").is_dir()


@pytest.mark.skipif(not _world_ready(), reason="node or world/node_modules is missing")
def test_real_world_race_end_to_end(tmp_path):
    store = RunStore(tmp_path / "store")
    engine = WorldRaceEngine()

    first = run_request(store, engine, make_request())
    assert store.status(first) is S.COMPLETED, store.failure_reason(first)
    assert store.verify_completed(first) == []
    arts = store.list_artifacts(first)
    assert arts["outputs/race.json"] == SEED1_HASH
    assert {
        "outputs/race.json",
        "outputs/race_audit.json",
        "provenance.json",
        "validation/report.json",
        "logs/stdout.log",
        "logs/stderr.log",
    } <= set(arts)
    manifest = json.loads((store.run_dir(first) / "manifest.json").read_bytes())
    assert "validation/report.json" in manifest["content"]["expected_outputs"]
    report = json.loads((store.run_dir(first) / "validation/report.json").read_bytes())
    assert report["result"] == "pass"
    assert report["validator_id"] == V.VALIDATOR_ID
    prov = json.loads((store.run_dir(first) / "provenance.json").read_bytes())
    assert prov["stable"]["world_commit"] == COMMIT
    assert prov["stable"]["node_version"].startswith("v")

    second = run_request(store, engine, make_request(request_id="req-2"))
    assert second != first
    assert store.status(second) is S.COMPLETED, store.failure_reason(second)
    assert store.verify_completed(second) == []
    assert store.list_artifacts(second)["outputs/race.json"] == SEED1_HASH
    assert (
        store.list_artifacts(second)["outputs/race_audit.json"] == arts["outputs/race_audit.json"]
    )
    with store._db() as con:
        hashes = {r[0] for r in con.execute("select request_hash from runs")}
    assert hashes == {request_hash(make_request())}
    for run_id in (first, second):
        print(f"\nrun {run_id} {store.status(run_id).value}")
        for p in sorted(store.run_dir(run_id).rglob("*")):
            if p.is_file():
                print(f"  {p.relative_to(store.run_dir(run_id)).as_posix()}  {p.stat().st_size} B")
