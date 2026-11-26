import json
import os
import sqlite3
import stat

import pytest

from parc.runs import store as store_mod
from parc.runs.canonical import content_hash
from parc.runs.request import request_hash
from parc.runs.status import IllegalTransition, RunStatus
from parc.runs.store import CompletionRefused, RunLocked, RunStore, UnsafePath

S = RunStatus


def to_running(store, run_id):
    store.transition(run_id, S.VALIDATING)
    store.transition(run_id, S.RUNNING)


def test_create_run(store, request_obj):
    run_id = store.create_run(request_obj)
    assert len(run_id) == 26
    assert store.status(run_id) == S.QUEUED
    stored = json.loads((store.run_dir(run_id) / "request.json").read_text())
    assert stored["request"]["request_id"] == "req-1"
    assert (store.root / "registry.sqlite").exists()


def test_store_root_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("PARC_RUN_STORE", str(tmp_path / "envroot"))
    assert RunStore().root == tmp_path / "envroot"
    assert RunStore(tmp_path / "explicit").root == tmp_path / "explicit"


def test_default_root_is_outputs_runs(monkeypatch):
    monkeypatch.delenv("PARC_RUN_STORE", raising=False)
    root = store_mod.default_root()
    assert root.parts[-2:] == ("outputs", "runs")


def test_store_transition_rules(store, request_obj):
    run_id = store.create_run(request_obj)
    with pytest.raises(IllegalTransition):
        store.transition(run_id, S.COMPLETED)
    store.transition(run_id, S.CANCELLED)
    with pytest.raises(IllegalTransition):
        store.transition(run_id, S.RUNNING)


def test_write_artifact_registers_hash(store, request_obj):
    run_id = store.create_run(request_obj)
    h = store.write_artifact(run_id, "outputs/summary.json", b"{}")
    assert h == content_hash(b"{}")
    assert (store.run_dir(run_id) / "outputs" / "summary.json").read_bytes() == b"{}"
    assert store.verify_artifacts(run_id) == []
    with sqlite3.connect(store.root / "registry.sqlite") as con:
        row = con.execute("select relpath, sha256, size from artifacts").fetchone()
    assert row == ("outputs/summary.json", h, 2)


@pytest.mark.parametrize(
    "bad", ["../x", "a/../../x", "/etc/passwd", "", "a/./b/..", "..", "a\\..\\x"]
)
def test_path_escape_rejected(store, request_obj, bad):
    run_id = store.create_run(request_obj)
    with pytest.raises(UnsafePath):
        store.write_artifact(run_id, bad, b"x")


def test_symlink_escape_rejected(store, request_obj, tmp_path):
    run_id = store.create_run(request_obj)
    outside = tmp_path / "outside"
    outside.mkdir()
    (store.run_dir(run_id) / "link").symlink_to(outside)
    with pytest.raises(UnsafePath):
        store.write_artifact(run_id, "link/x", b"x")
    assert not (outside / "x").exists()


def test_write_artifact_atomic_on_crash_new_file(store, request_obj, monkeypatch):
    run_id = store.create_run(request_obj)

    def boom(*a, **k):
        raise OSError("crash")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        store.write_artifact(run_id, "outputs/a.bin", b"data")
    target = store.run_dir(run_id) / "outputs" / "a.bin"
    assert not target.exists()
    assert not list((store.run_dir(run_id) / "outputs").glob("*"))
    monkeypatch.undo()
    assert store.verify_artifacts(run_id) == []
    assert store.list_artifacts(run_id) == {}


def test_write_artifact_atomic_on_crash_existing_file(store, request_obj, monkeypatch):
    run_id = store.create_run(request_obj)
    old = store.write_artifact(run_id, "outputs/a.bin", b"old")
    monkeypatch.setattr(os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("crash")))
    with pytest.raises(OSError):
        store.write_artifact(run_id, "outputs/a.bin", b"new")
    monkeypatch.undo()
    assert (store.run_dir(run_id) / "outputs" / "a.bin").read_bytes() == b"old"
    assert store.list_artifacts(run_id) == {"outputs/a.bin": old}
    assert store.verify_artifacts(run_id) == []


def test_tamper_detected_and_blocks_complete(store, request_obj):
    run_id = store.create_run(request_obj)
    to_running(store, run_id)
    store.write_artifact(run_id, "outputs/a.bin", b"good")
    (store.run_dir(run_id) / "outputs" / "a.bin").write_bytes(b"evil")
    mismatches = store.verify_artifacts(run_id)
    assert len(mismatches) == 1 and "outputs/a.bin" in mismatches[0]
    with pytest.raises(CompletionRefused):
        store.complete(run_id, ["outputs/a.bin"], lambda d: True)
    assert store.status(run_id) != S.COMPLETED


def test_missing_file_detected(store, request_obj):
    run_id = store.create_run(request_obj)
    store.write_artifact(run_id, "outputs/a.bin", b"good")
    path = store.run_dir(run_id) / "outputs" / "a.bin"
    path.write_bytes(b"")  # emptied, not deleted
    assert store.verify_artifacts(run_id)


def test_complete_refuses_missing_expected_output(store, request_obj):
    run_id = store.create_run(request_obj)
    to_running(store, run_id)
    store.write_artifact(run_id, "outputs/a.bin", b"x")
    with pytest.raises(CompletionRefused):
        store.complete(run_id, ["outputs/a.bin", "outputs/b.bin"], lambda d: True)
    assert store.status(run_id) != S.COMPLETED
    assert not (store.run_dir(run_id) / "manifest.json").exists()


def test_complete_refuses_when_validator_false(store, request_obj):
    run_id = store.create_run(request_obj)
    to_running(store, run_id)
    store.write_artifact(run_id, "outputs/a.bin", b"x")
    with pytest.raises(CompletionRefused):
        store.complete(run_id, ["outputs/a.bin"], lambda d: False)
    assert store.status(run_id) != S.COMPLETED


def test_complete_succeeds_and_writes_manifest(store, request_obj):
    run_id = store.create_run(request_obj)
    to_running(store, run_id)
    store.write_artifact(run_id, "outputs/a.bin", b"x")
    seen = []
    store.complete(run_id, ["outputs/a.bin"], lambda d: seen.append(d) or True)
    assert seen == [store.run_dir(run_id)]
    assert store.status(run_id) == S.COMPLETED
    manifest = json.loads((store.run_dir(run_id) / "manifest.json").read_text())
    assert manifest["content"]["artifacts"] == [
        {"relpath": "outputs/a.bin", "sha256": content_hash(b"x"), "size": 1}
    ]
    assert manifest["content_hash"] == content_hash(
        json.dumps(manifest["content"], sort_keys=True, separators=(",", ":")).encode()
    )
    assert "completed_at_utc" not in manifest["content"]
    with pytest.raises(IllegalTransition):
        store.transition(run_id, S.FAILED)


def test_manifest_content_is_reproducible(tmp_path, request_obj):
    hashes = []
    for name in ("one", "two"):
        s = RunStore(tmp_path / name)
        run_id = s.create_run(request_obj)
        s.transition(run_id, S.VALIDATING)
        s.transition(run_id, S.RUNNING)
        s.write_artifact(run_id, "outputs/a.bin", b"x")
        s.complete(run_id, ["outputs/a.bin"], lambda d: True)
        hashes.append(json.loads((s.run_dir(run_id) / "manifest.json").read_text())["content_hash"])
    assert hashes[0] == hashes[1]


def test_artifact_write_refused_after_terminal(store, request_obj):
    run_id = store.create_run(request_obj)
    store.transition(run_id, S.CANCELLED)
    with pytest.raises(IllegalTransition):
        store.write_artifact(run_id, "outputs/a.bin", b"x")


@pytest.mark.parametrize("reason", ["engine crashed", "TIMEOUT: exceeded max_runtime_s=900"])
def test_failed_run_keeps_logs_and_cannot_complete(store, request_obj, reason):
    run_id = store.create_run(request_obj)
    to_running(store, run_id)
    store.write_artifact(run_id, "outputs/partial.bin", b"half")
    store.fail(run_id, reason, {"stdout.log": b"out", "stderr.log": b"err"})
    assert store.status(run_id) == S.FAILED
    assert store.failure_reason(run_id) == reason
    inc = store.run_dir(run_id) / "incomplete"
    assert (inc / "logs" / "stdout.log").read_bytes() == b"out"
    assert (inc / "logs" / "stderr.log").read_bytes() == b"err"
    with pytest.raises((CompletionRefused, IllegalTransition)):
        store.complete(run_id, ["outputs/partial.bin"], lambda d: True)
    with pytest.raises(IllegalTransition):
        store.transition(run_id, S.COMPLETED)
    assert store.status(run_id) == S.FAILED
    assert not (store.run_dir(run_id) / "manifest.json").exists()


def test_fail_log_names_cannot_escape(store, request_obj):
    run_id = store.create_run(request_obj)
    with pytest.raises(UnsafePath):
        store.fail(run_id, "x", {"../evil": b"x"})


def test_transition_cannot_reach_completed(store, request_obj):
    run_id = store.create_run(request_obj)
    for step in (S.VALIDATING, S.RUNNING, S.EXPORTING, S.VERIFYING):
        store.transition(run_id, step)
    with pytest.raises(IllegalTransition):
        store.transition(run_id, S.COMPLETED)
    assert store.status(run_id) == S.VERIFYING
    assert not (store.run_dir(run_id) / "manifest.json").exists()


# -- round 2 ---------------------------------------------------------------------


def test_request_cannot_be_mutated_after_validation(request_dict):
    from parc.runs.request import SimulationRequest

    request_dict["solver"] = {"options": {"nested": {"a": [1, 2]}}}
    r = SimulationRequest.model_validate(request_dict)
    before = request_hash(r)
    with pytest.raises(TypeError):
        r.configuration["car_config_hash"] = "sha256:" + "c" * 64
    with pytest.raises(TypeError):
        r.solver.options["new"] = 1
    with pytest.raises(TypeError):
        r.solver.options["nested"]["a2"] = 1
    assert isinstance(r.solver.options["nested"]["a"], tuple)
    assert request_hash(r) == before
    # the validated object does not alias the caller's dict
    request_dict["configuration"]["car_config_hash"] = "sha256:" + "d" * 64
    assert request_hash(r) == before


def test_request_json_is_source_of_truth(store, request_obj):
    run_id = store.create_run(request_obj)
    raw = (store.run_dir(run_id) / "request.json").read_bytes()
    with sqlite3.connect(store.root / "registry.sqlite") as con:
        stored_hash, file_hash = con.execute(
            "select request_hash, request_file_hash from runs"
        ).fetchone()
    assert file_hash == content_hash(raw)
    assert stored_hash == request_hash(request_obj)
    loaded = store.load_request(run_id)
    assert loaded == request_obj
    assert request_hash(loaded) == stored_hash


def test_load_request_detects_tampered_request_json(store, request_obj):
    run_id = store.create_run(request_obj)
    path = store.run_dir(run_id) / "request.json"
    path.write_bytes(path.read_bytes().replace(b"20261125", b"20261126"))
    with pytest.raises(ValueError):
        store.load_request(run_id)


def test_hash_body_carries_versions(request_obj):
    from parc.runs.request import CANONICALIZATION_VERSION, hashed_body

    body = hashed_body(request_obj)
    assert body["canonicalization_version"] == CANONICALIZATION_VERSION
    assert body["request_schema_version"] == "1.0"
    assert "request_id" not in body["request"]
    assert "created_at_utc" not in body["request"]


def test_directory_is_fsynced_after_replace(store, request_obj, monkeypatch):
    run_id = store.create_run(request_obj)
    real_fsync = os.fsync
    calls = []

    def spy(fd):
        calls.append(stat.S_ISDIR(os.fstat(fd).st_mode))
        return real_fsync(fd)

    monkeypatch.setattr(os, "fsync", spy)
    store.write_artifact(run_id, "outputs/a.bin", b"x")
    assert calls == [False, True]  # file first, then its directory


def crash_on_completed(store, monkeypatch):
    real = store._set_status
    state = {"armed": True}

    def flaky(run_id, new, reason=None):
        if new is S.COMPLETED and state["armed"]:
            state["armed"] = False
            raise RuntimeError("crash before status update")
        return real(run_id, new, reason)

    monkeypatch.setattr(store, "_set_status", flaky)


def crashed_run(store, request_obj, monkeypatch):
    run_id = store.create_run(request_obj)
    to_running(store, run_id)
    store.write_artifact(run_id, "outputs/a.bin", b"x")
    crash_on_completed(store, monkeypatch)
    with pytest.raises(RuntimeError):
        store.complete(run_id, ["outputs/a.bin"], lambda d: True)
    assert (store.run_dir(run_id) / "manifest.json").exists()
    assert store.status(run_id) == S.VERIFYING
    monkeypatch.undo()
    return run_id


def test_manifest_written_before_status_and_reconcile_completes(store, request_obj, monkeypatch):
    run_id = crashed_run(store, request_obj, monkeypatch)
    reopened = RunStore(store.root)
    assert reopened.status(run_id) == S.COMPLETED
    assert reopened.verify_completed(run_id) == []


def test_reconcile_refuses_when_tampered(store, request_obj, monkeypatch):
    run_id = crashed_run(store, request_obj, monkeypatch)
    (store.run_dir(run_id) / "outputs" / "a.bin").write_bytes(b"evil")
    reopened = RunStore(store.root)
    assert reopened.status(run_id) == S.VERIFYING
    assert "a.bin" in (reopened.failure_reason(run_id) or "")
    assert reopened.reconcile() == {}


def test_reconcile_refuses_when_manifest_tampered(store, request_obj, monkeypatch):
    run_id = crashed_run(store, request_obj, monkeypatch)
    path = store.run_dir(run_id) / "manifest.json"
    path.write_bytes(path.read_bytes().replace(b'"size":1', b'"size":2'))
    assert RunStore(store.root).status(run_id) == S.VERIFYING


def test_reconcile_ignores_verifying_without_manifest(store, request_obj):
    run_id = store.create_run(request_obj)
    for step in (S.VALIDATING, S.RUNNING, S.EXPORTING, S.VERIFYING):
        store.transition(run_id, step)
    assert RunStore(store.root).status(run_id) == S.VERIFYING


def test_run_lock_blocks_write_and_complete(store, request_obj):
    run_id = store.create_run(request_obj)
    to_running(store, run_id)
    store.lock_timeout_s = 0.1
    with store._run_lock(run_id):
        with pytest.raises(RunLocked):
            store.write_artifact(run_id, "outputs/a.bin", b"x")
        with pytest.raises(RunLocked):
            store.complete(run_id, [], lambda d: True)
    store.write_artifact(run_id, "outputs/a.bin", b"x")  # free again


def test_verify_completed_detects_tamper(store, request_obj):
    run_id = store.create_run(request_obj)
    to_running(store, run_id)
    store.write_artifact(run_id, "outputs/a.bin", b"x")
    store.complete(run_id, ["outputs/a.bin"], lambda d: True)
    assert store.verify_completed(run_id) == []
    (store.run_dir(run_id) / "outputs" / "a.bin").write_bytes(b"y")
    assert store.verify_completed(run_id)


def test_verify_completed_requires_completed(store, request_obj):
    run_id = store.create_run(request_obj)
    with pytest.raises(IllegalTransition):
        store.verify_completed(run_id)
