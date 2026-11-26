"""Run one request through an engine: validate, execute, export, verify, complete (LLD 4.3, 4.4, 14).

``run_request`` is the only code that moves a run along its status machine and the only writer of a
run's artifacts, so the registry, the manifest and the disk always agree. An engine writes into a
private staging directory and never touches the store.

Staging is outside the run directory, in a fresh directory under the system temporary directory (or
``staging_root``), removed when the run ends. Why not inside the run directory: a file an engine wrote
there would sit on disk unregistered and unhashed, and the store could not say it was the only writer.
Why not under the store root: cleaning staging up would then delete files inside the store's tree, and
nothing in this module may delete anything the store owns. Every output is read from staging and written
with ``RunStore.write_artifact`` (atomic, hashed, registered); nothing is moved or linked.

A run is COMPLETED only through ``RunStore.complete``, after the engine's own check of the staged
files and again, inside ``complete``, of the stored copies. Anything else ends FAILED (logs and partial
outputs kept under ``incomplete/``), REJECTED (nothing started) or CANCELLED (interrupted).
"""

from __future__ import annotations

import shutil
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from parc.runs.canonical import canonical_json
from parc.runs.request import SimulationRequest, request_hash
from parc.runs.status import TERMINAL, RunStatus
from parc.runs.store import CompletionRefused, RunStore

REPORT_RELPATH = "validation/report.json"
REPORT_SCHEMA_VERSION = "1.0"
PARTIAL_PREFIX = "incomplete/partial"
_STATUS_WORDS = {"failed": "failed", "timed_out": "timed out"}


@dataclass(frozen=True)
class EngineResult:
    """What an engine reports after ``execute``.

    ``outputs`` are the files it wrote under the staging directory, as relative POSIX paths; they
    become artifacts of the same relative path. They are empty unless ``status`` is ``succeeded``.
    """

    status: Literal["succeeded", "failed", "timed_out"]
    outputs: tuple[str, ...]
    detail: str = ""


class Engine(Protocol):
    engine_id: str
    # Named in validation/report.json, which is in every completed run's manifest.
    validator_id: str
    validator_version: str

    def validate(self, request: SimulationRequest) -> list[str]:
        """Problems that stop the run before anything starts (empty: go ahead)."""
        ...

    def execute(self, request: SimulationRequest, run_dir: Path) -> EngineResult:
        """Run into ``run_dir`` (a private staging directory). Logs go under ``logs/``."""
        ...

    def check_outputs(self, request: SimulationRequest, run_dir: Path) -> tuple[bool, list[dict]]:
        """The semantic validator, over the files under ``run_dir``: (ok, checks)."""
        ...


def _report(
    engine: Engine,
    request: SimulationRequest,
    result: str,
    checks: list[dict],
    problems: list[str],
) -> dict[str, Any]:
    document = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "engine_id": engine.engine_id,
        "validator_id": engine.validator_id,
        "validator_version": engine.validator_version,
        "request_hash": request_hash(request),
        "result": result,
        "checks": checks,
        "problems": problems,
    }
    # An engine may name the hash of its validator's code, so a report says which build judged the run
    code_hash = getattr(engine, "validator_code_sha256", None)
    if code_hash is not None:
        document["validator_code_sha256"] = code_hash
    return document


def _staged_logs(staging: Path) -> dict[str, bytes]:
    logs = staging / "logs"
    if not logs.is_dir():
        return {}
    return {
        p.relative_to(logs).as_posix(): p.read_bytes()
        for p in sorted(logs.rglob("*"))
        if p.is_file()
    }


def _staged_partials(staging: Path) -> dict[str, bytes]:
    if not staging.is_dir():
        return {}
    return {
        p.relative_to(staging).as_posix(): p.read_bytes()
        for p in sorted(staging.rglob("*"))
        if p.is_file() and p.relative_to(staging).parts[0] != "logs"
    }


def _fail(
    store: RunStore,
    run_id: str,
    staging: Path,
    reason: str,
    extra_logs: dict[str, bytes] | None = None,
    *,
    keep_partials: bool = True,
) -> None:
    """FAILED with the engine's logs and whatever it wrote, kept under ``incomplete/``."""
    if keep_partials:
        for relpath, data in _staged_partials(staging).items():
            store.write_artifact(run_id, f"{PARTIAL_PREFIX}/{relpath}", data)
    store.fail(run_id, reason, {**_staged_logs(staging), **(extra_logs or {})})


def _failed_checks(checks: list[dict]) -> str:
    return ", ".join(c["name"] for c in checks if not c.get("ok")) or "none named"


def run_request(
    store: RunStore,
    engine: Engine,
    request: SimulationRequest,
    *,
    staging_root: Path | None = None,
) -> str:
    """Create a run for ``request``, drive it to a terminal state and return its run_id.

    Check ``store.status(run_id)``: COMPLETED, FAILED, REJECTED or CANCELLED. Errors inside the engine's
    ``execute`` do not raise (they end FAILED with the traceback stored). A crash anywhere else (the engine's
    ``validate`` or ``check_outputs``, the store) ends the run FAILED and propagates. KeyboardInterrupt
    cancels the run and propagates.
    """
    run_id = store.create_run(request)
    store.transition(run_id, RunStatus.VALIDATING)
    staging: Path | None = None
    try:
        try:
            stored = store.load_request(run_id)  # the snapshot on disk, never the live object
        except ValueError as exc:
            store.fail(run_id, f"stored request failed its hash check: {exc}", {})
            return run_id

        if stored.engine != engine.engine_id:
            problems = [f"request engine {stored.engine!r} is not handled by {engine.engine_id!r}"]
        else:
            problems = list(engine.validate(stored))
        if problems:
            report = _report(engine, stored, "rejected", [], problems)
            store.write_artifact(run_id, REPORT_RELPATH, canonical_json(report))
            store.transition(run_id, RunStatus.REJECTED)
            return run_id

        store.transition(run_id, RunStatus.RUNNING)
        staging = Path(tempfile.mkdtemp(prefix="parc-run-", dir=staging_root))
        try:
            result = engine.execute(stored, staging)
        except Exception as exc:  # recorded as the run's failure, with its traceback; not skipped
            _fail(
                store,
                run_id,
                staging,
                f"engine {engine.engine_id} raised {type(exc).__name__}: {exc}",
                {"exception.txt": traceback.format_exc().encode()},
            )
            return run_id

        if result.status != "succeeded":
            reason = f"engine {engine.engine_id} {_STATUS_WORDS[result.status]}"
            _fail(store, run_id, staging, f"{reason}: {result.detail}" if result.detail else reason)
            return run_id

        missing = [o for o in result.outputs if not (staging / o).is_file()]
        if missing:
            _fail(store, run_id, staging, f"engine did not write its declared outputs: {missing}")
            return run_id

        ok, checks = engine.check_outputs(stored, staging)
        report = _report(engine, stored, "pass" if ok else "fail", checks, [])
        if not ok:
            _fail(
                store,
                run_id,
                staging,
                f"validator {engine.validator_id} rejected the outputs: {_failed_checks(checks)}",
                {"validation_report.json": canonical_json(report)},
            )
            return run_id

        store.transition(run_id, RunStatus.EXPORTING)
        for relpath in result.outputs:
            store.write_artifact(run_id, relpath, (staging / relpath).read_bytes())
        for name, data in _staged_logs(staging).items():
            store.write_artifact(run_id, f"logs/{name}", data)
        store.write_artifact(run_id, REPORT_RELPATH, canonical_json(report))
        try:
            store.complete(
                run_id,
                [*result.outputs, REPORT_RELPATH],
                lambda run_dir: engine.check_outputs(stored, run_dir)[0],
            )
        except CompletionRefused as exc:
            _fail(store, run_id, staging, f"completion refused: {exc}", keep_partials=False)
        return run_id
    except KeyboardInterrupt:
        if store.status(run_id) not in TERMINAL:
            store.transition(run_id, RunStatus.CANCELLED)
        raise
    except Exception as exc:
        # A crash outside the engine's own execute (its validate, its output check, the store): the run
        # must not be left half-way, so it ends FAILED with the traceback, and the error still propagates
        if store.status(run_id) not in TERMINAL:
            store.fail(
                run_id,
                f"orchestrator error {type(exc).__name__}: {exc}",
                {"orchestrator_exception.txt": traceback.format_exc().encode()},
            )
        raise
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)  # our own temporary directory
