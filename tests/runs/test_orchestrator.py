"""run_request: one request through validation, execution, export and completion (LLD 4.3, 14).

All tests use a fake engine and a tmp_path store; the real World race is in tests/world/test_engine.py.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from parc.runs import orchestrator
from parc.runs.orchestrator import EngineResult, run_request
from parc.runs.request import SimulationRequest, request_hash
from parc.runs.status import RunStatus
from parc.runs.store import RunStore

S = RunStatus
COMMIT = "0123456789abcdef0123456789abcdef01234567"
OTHER_COMMIT = "f" * 40
H = "sha256:" + "a" * 64
REPORT = "validation/report.json"


def world_request(**overrides) -> SimulationRequest:
    base = {
        "schema_version": "1.0",
        "request_id": "req-1",
        "run_kind": "world_race",
        "engine": "world_full_physics",
        "fidelity": "full_physics",
        "created_at_utc": datetime(2026, 11, 26, 12, 0, tzinfo=UTC),
        "configuration": {"car_config_hash": H},
        "execution": {
            "seed": 1,
            "max_runtime_s": 60,
            "resource_profile": "local_cpu",
            "output_profile": "race",
        },
        "solver": {"name": "fake", "options": {"laps": 1}},
        "world_commit": COMMIT,
    }
    base.update(overrides)
    return SimulationRequest.model_validate(base)


class FakeEngine:
    """Writes real files into the directory it is given and returns what it was told to."""

    engine_id = "world_full_physics"
    validator_id = "fake.validator"
    validator_version = "7"

    def __init__(
        self,
        *,
        status="succeeded",
        problems=(),
        raises=None,
        checks=(True,),
        files=None,
        commit=None,
    ):
        self.status = status
        self.problems = list(problems)
        self.raises = raises
        self.checks = list(checks)
        self.files = {"outputs/race.json": b'{"a":1}'} if files is None else files
        self.commit = commit
        self.executed: list[tuple[SimulationRequest, Path]] = []
        self.checked: list[Path] = []

    def validate(self, request):
        problems = list(self.problems)
        if self.commit is not None and request.world_commit != self.commit:
            problems.append(f"world_commit {request.world_commit} is not {self.commit}")
        return problems

    def execute(self, request, run_dir):
        run_dir = Path(run_dir)
        self.executed.append((request, run_dir))
        (run_dir / "logs").mkdir(parents=True, exist_ok=True)
        (run_dir / "logs" / "stdout.log").write_bytes(b"engine says hello\n")
        (run_dir / "logs" / "stderr.log").write_bytes(b"engine says warning\n")
        if self.raises is not None:
            raise self.raises
        for rel, data in self.files.items():
            (run_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (run_dir / rel).write_bytes(data)
        outputs = tuple(self.files) if self.status == "succeeded" else ()
        return EngineResult(status=self.status, outputs=outputs, detail=f"fake {self.status}")

    def check_outputs(self, request, run_dir):
        self.checked.append(Path(run_dir))
        ok = self.checks.pop(0) if len(self.checks) > 1 else self.checks[0]
        return ok, [{"name": "fake check", "ok": ok, "detail": "from the fake"}]


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path / "store")


def report_of(store, run_id):
    return json.loads((store.run_dir(run_id) / REPORT).read_bytes())


def test_success_completes_and_verifies(store):
    engine = FakeEngine()
    run_id = run_request(store, engine, world_request())
    assert store.status(run_id) is S.COMPLETED
    assert store.verify_completed(run_id) == []
    arts = store.list_artifacts(run_id)
    assert {
        "outputs/race.json",
        "logs/stdout.log",
        "logs/stderr.log",
        REPORT,
    } <= set(arts)
    manifest = json.loads((store.run_dir(run_id) / "manifest.json").read_bytes())
    assert REPORT in manifest["content"]["expected_outputs"]
    assert "outputs/race.json" in manifest["content"]["expected_outputs"]


def test_manifest_names_the_validator_through_the_report(store):
    run_id = run_request(store, FakeEngine(), world_request())
    report = report_of(store, run_id)
    assert report["validator_id"] == "fake.validator"
    assert report["validator_version"] == "7"
    assert report["engine_id"] == "world_full_physics"
    assert report["result"] == "pass"
    assert report["request_hash"] == request_hash(world_request())
    assert report["checks"] == [{"name": "fake check", "ok": True, "detail": "from the fake"}]
    manifest = json.loads((store.run_dir(run_id) / "manifest.json").read_bytes())
    listed = {a["relpath"]: a["sha256"] for a in manifest["content"]["artifacts"]}
    assert listed[REPORT] == store.list_artifacts(run_id)[REPORT]


def test_engine_gets_the_request_loaded_back_not_the_live_object(store, monkeypatch):
    loaded = []
    real = store.load_request

    def spy(run_id):
        request = real(run_id)
        loaded.append(request)
        return request

    monkeypatch.setattr(store, "load_request", spy)
    engine = FakeEngine()
    live = world_request()
    run_request(store, engine, live)
    assert len(loaded) >= 1
    assert engine.executed[0][0] is loaded[0]
    assert engine.executed[0][0] is not live
    assert engine.executed[0][0] == live


def test_staging_is_outside_the_store_and_the_store_is_the_only_writer(store):
    engine = FakeEngine()
    run_id = run_request(store, engine, world_request())
    staging = engine.executed[0][1].resolve()
    assert not staging.is_relative_to(store.root.resolve())
    on_disk = {
        p.relative_to(store.run_dir(run_id)).as_posix()
        for p in store.run_dir(run_id).rglob("*")
        if p.is_file() and p.name != ".lock"
    }
    assert on_disk == set(store.list_artifacts(run_id)) | {"request.json", "manifest.json"}


def test_outputs_are_registered_with_the_bytes_the_engine_wrote(store):
    run_id = run_request(
        store, FakeEngine(files={"outputs/race.json": b"exact bytes"}), world_request()
    )
    assert (store.run_dir(run_id) / "outputs/race.json").read_bytes() == b"exact bytes"


@pytest.mark.parametrize("status,words", [("failed", "failed"), ("timed_out", "timed out")])
def test_engine_failure_or_timeout_fails_the_run_and_keeps_logs(store, status, words):
    run_id = run_request(store, FakeEngine(status=status), world_request())
    assert store.status(run_id) is S.FAILED
    assert words in store.failure_reason(run_id)
    logs = store.run_dir(run_id) / "incomplete" / "logs"
    assert (logs / "stdout.log").read_bytes() == b"engine says hello\n"
    assert (logs / "stderr.log").read_bytes() == b"engine says warning\n"
    assert not (store.run_dir(run_id) / "manifest.json").exists()


def test_failure_keeps_partial_outputs_in_the_incomplete_namespace(store):
    engine = FakeEngine(status="failed", files={"outputs/race.json": b"half"})
    run_id = run_request(store, engine, world_request())
    assert store.status(run_id) is S.FAILED
    arts = store.list_artifacts(run_id)
    assert "outputs/race.json" not in arts
    assert (store.run_dir(run_id) / "incomplete/partial/outputs/race.json").read_bytes() == b"half"
    assert store.verify_artifacts(run_id) == []


def test_engine_exception_fails_the_run_with_the_traceback(store):
    engine = FakeEngine(raises=RuntimeError("the world fell over"))
    run_id = run_request(store, engine, world_request())
    assert store.status(run_id) is S.FAILED
    assert "RuntimeError" in store.failure_reason(run_id)
    text = (store.run_dir(run_id) / "incomplete/logs/exception.txt").read_text()
    assert "the world fell over" in text
    assert "Traceback" in text
    assert (store.run_dir(run_id) / "incomplete/logs/stdout.log").exists()


def test_interrupt_cancels_the_run_and_propagates(store):
    engine = FakeEngine(raises=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        run_request(store, engine, world_request())
    (run_id,) = [p.name for p in store.root.iterdir() if p.is_dir()]
    assert store.status(run_id) is S.CANCELLED


@pytest.mark.parametrize("where", ["validate", "check_outputs"])
def test_a_crash_in_the_harness_fails_the_run_and_propagates(store, where):
    class Crashing(FakeEngine):
        def validate(self, request):
            if where == "validate":
                raise ZeroDivisionError("validator bug")
            return super().validate(request)

        def check_outputs(self, request, run_dir):
            if where == "check_outputs":
                raise ZeroDivisionError("validator bug")
            return super().check_outputs(request, run_dir)

    with pytest.raises(ZeroDivisionError):
        run_request(store, Crashing(), world_request())
    (run_id,) = [p.name for p in store.root.iterdir() if p.is_dir()]
    assert store.status(run_id) is S.FAILED
    assert "ZeroDivisionError" in store.failure_reason(run_id)


def test_a_declared_output_that_was_not_written_fails_the_run(store):
    class Liar(FakeEngine):
        def execute(self, request, run_dir):
            result = super().execute(request, run_dir)
            return EngineResult("succeeded", (*result.outputs, "outputs/missing.json"), "")

    run_id = run_request(store, Liar(), world_request())
    assert store.status(run_id) is S.FAILED
    assert "outputs/missing.json" in store.failure_reason(run_id)


def test_validator_rejection_before_export_fails_and_registers_nothing_as_output(store):
    engine = FakeEngine(checks=(False,))
    run_id = run_request(store, engine, world_request())
    assert store.status(run_id) is S.FAILED
    assert "validator" in store.failure_reason(run_id)
    assert "outputs/race.json" not in store.list_artifacts(run_id)
    assert not (store.run_dir(run_id) / "manifest.json").exists()
    kept = json.loads(
        (store.run_dir(run_id) / "incomplete/logs/validation_report.json").read_bytes()
    )
    assert kept["result"] == "fail"
    assert kept["checks"][0]["ok"] is False
    assert kept["validator_id"] == "fake.validator"


def test_validator_rejection_at_completion_never_completes(store):
    # the staged files pass, the stored copies are then refused by complete()'s own validator call
    engine = FakeEngine(checks=(True, False))
    run_id = run_request(store, engine, world_request())
    assert store.status(run_id) is S.FAILED
    assert not (store.run_dir(run_id) / "manifest.json").exists()
    assert len(engine.checked) == 2
    assert engine.checked[0].resolve() != engine.checked[1].resolve()
    assert engine.checked[1].resolve() == store.run_dir(run_id).resolve()


def test_problems_reject_the_run_without_executing(store):
    engine = FakeEngine(problems=["laps is too many", "track is unknown"])
    run_id = run_request(store, engine, world_request())
    assert store.status(run_id) is S.REJECTED
    assert engine.executed == []
    report = report_of(store, run_id)
    assert report["result"] == "rejected"
    assert report["problems"] == ["laps is too many", "track is unknown"]
    assert report["validator_id"] == "fake.validator"
    assert not (store.run_dir(run_id) / "manifest.json").exists()


def test_world_commit_mismatch_is_rejected(store):
    engine = FakeEngine(commit=OTHER_COMMIT)
    run_id = run_request(store, engine, world_request())
    assert store.status(run_id) is S.REJECTED
    assert engine.executed == []
    assert OTHER_COMMIT in report_of(store, run_id)["problems"][0]


def test_a_request_for_another_engine_is_rejected(store):
    lab = world_request(
        run_kind="lab_qss", engine="lab_qss", fidelity="reduced_optimisation", world_commit=None
    )
    engine = FakeEngine()
    run_id = run_request(store, engine, lab)
    assert store.status(run_id) is S.REJECTED
    assert engine.executed == []
    assert "lab_qss" in report_of(store, run_id)["problems"][0]


def test_the_same_request_twice_gives_two_runs_with_one_request_hash(store):
    a = run_request(store, FakeEngine(), world_request())
    b = run_request(store, FakeEngine(), world_request(request_id="req-2"))
    assert a != b
    assert store.status(a) is store.status(b) is S.COMPLETED
    with store._db() as con:
        hashes = {r[0] for r in con.execute("select request_hash from runs")}
    assert hashes == {request_hash(world_request())}


def test_module_exports():
    assert callable(orchestrator.run_request)
    assert {"EngineResult", "Engine", "run_request"} <= set(dir(orchestrator))
