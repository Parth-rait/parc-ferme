"""Local run store: filesystem artifacts plus a SQLite registry (LLD 10)."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from parc.runs.canonical import canonical_json, content_hash
from parc.runs.ids import new_run_id
from parc.runs.request import SimulationRequest, request_document, request_hash
from parc.runs.status import TERMINAL, IllegalTransition, RunStatus, check_transition

REGISTRY_NAME = "registry.sqlite"
_PRE_VERIFY = (RunStatus.RUNNING, RunStatus.EXPORTING, RunStatus.VERIFYING)

_SCHEMA = """
create table if not exists runs (
    run_id text primary key,
    request_hash text not null,
    request_file_hash text not null,
    status text not null,
    engine text not null,
    created_at_utc text not null,
    updated_at_utc text not null,
    failure_reason text
);
create table if not exists artifacts (
    run_id text not null references runs(run_id),
    relpath text not null,
    sha256 text not null,
    size integer not null,
    primary key (run_id, relpath)
);
"""


class UnsafePath(ValueError):
    pass


class CompletionRefused(Exception):
    pass


class RunLocked(TimeoutError):
    pass


def default_root() -> Path:
    return Path(__file__).resolve().parents[3] / "outputs" / "runs"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _check_relpath(relpath: str) -> PurePosixPath:
    pure = PurePosixPath(relpath)
    if (
        not relpath
        or "\\" in relpath
        or pure.is_absolute()
        or any(part in ("", ".", "..") for part in relpath.split("/"))
    ):
        raise UnsafePath(f"unsafe relative path: {relpath!r}")
    return pure


def _fsync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write(path: Path, data: bytes) -> None:
    """Temp file in the same directory, flush, fsync, os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        _fsync_dir(path.parent)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()  # our own half-written temp file only
        raise


class RunStore:
    def __init__(self, root: Path | None = None) -> None:
        if root is None:
            env = os.environ.get("PARC_RUN_STORE")
            root = Path(env) if env else default_root()
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock_timeout_s = 30.0
        with self._db() as con:
            con.executescript(_SCHEMA)
        self.reconcile()

    # -- internals -------------------------------------------------------------
    @contextlib.contextmanager
    def _db(self):
        con = sqlite3.connect(self.root / REGISTRY_NAME)
        try:
            with con:
                yield con
        finally:
            con.close()

    @contextlib.contextmanager
    def _run_lock(self, run_id: str, timeout: float | None = None):
        """Exclusive per-run lock (flock on <run>/.lock); RunLocked if not acquired in time."""
        wait = self.lock_timeout_s if timeout is None else timeout
        deadline = time.monotonic() + wait
        fd = os.open(self.run_dir(run_id) / ".lock", os.O_RDWR | os.O_CREAT, 0o644)
        try:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise RunLocked(f"run {run_id} is locked by another writer") from None
                    time.sleep(0.01)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def run_dir(self, run_id: str) -> Path:
        return self.root / run_id

    def _safe_target(self, run_id: str, relpath: str, base: str = "") -> Path:
        _check_relpath(relpath)
        run_dir = self.run_dir(run_id).resolve()
        target = (run_dir / base / relpath).resolve()
        if not target.is_relative_to(run_dir / base if base else run_dir):
            raise UnsafePath(f"path escapes the run directory: {relpath!r}")
        return target

    # -- queries ---------------------------------------------------------------
    def status(self, run_id: str) -> RunStatus:
        with self._db() as con:
            row = con.execute("select status from runs where run_id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return RunStatus(row[0])

    def failure_reason(self, run_id: str) -> str | None:
        with self._db() as con:
            row = con.execute("select failure_reason from runs where run_id=?", (run_id,))
            found = row.fetchone()
        if found is None:
            raise KeyError(run_id)
        return found[0]

    def list_artifacts(self, run_id: str) -> dict[str, str]:
        with self._db() as con:
            rows = con.execute(
                "select relpath, sha256 from artifacts where run_id=? order by relpath", (run_id,)
            ).fetchall()
        return dict(rows)

    # -- lifecycle -------------------------------------------------------------
    def create_run(self, request: SimulationRequest) -> str:
        run_id = new_run_id()
        run_dir = self.run_dir(run_id)
        run_dir.mkdir(parents=True)
        raw = canonical_json(request_document(request))
        _atomic_write(run_dir / "request.json", raw)
        now = _now()
        with self._db() as con:
            con.execute(
                "insert into runs values (?,?,?,?,?,?,?,NULL)",
                (
                    run_id,
                    request_hash(request),
                    content_hash(raw),
                    RunStatus.QUEUED.value,
                    request.engine,
                    now,
                    now,
                ),
            )
        return run_id

    def load_request(self, run_id: str) -> SimulationRequest:
        """Read the stored request.json snapshot, check both hashes, and re-validate it."""
        with self._db() as con:
            row = con.execute(
                "select request_hash, request_file_hash from runs where run_id=?", (run_id,)
            ).fetchone()
        if row is None:
            raise KeyError(run_id)
        raw = (self.run_dir(run_id) / "request.json").read_bytes()
        if content_hash(raw) != row[1]:
            raise ValueError(f"request.json of run {run_id} does not match its registered hash")
        request = SimulationRequest.model_validate(json.loads(raw)["request"])
        if request_hash(request) != row[0]:
            raise ValueError(f"request content of run {run_id} does not match its request_hash")
        return request

    def _set_status(self, run_id: str, new: RunStatus, reason: str | None = None) -> None:
        with self._db() as con:
            con.execute("begin immediate")
            row = con.execute("select status from runs where run_id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            check_transition(RunStatus(row[0]), new)
            con.execute(
                "update runs set status=?, updated_at_utc=?, "
                "failure_reason=coalesce(?, failure_reason) where run_id=?",
                (new.value, _now(), reason, run_id),
            )

    def transition(self, run_id: str, new_status: RunStatus) -> None:
        """Move a run along the status machine. COMPLETED is reachable only via complete()."""
        if new_status is RunStatus.COMPLETED:
            raise IllegalTransition("COMPLETED is reachable only through complete()")
        self._set_status(run_id, new_status)

    def write_artifact(self, run_id: str, relpath: str, data: bytes) -> str:
        """Atomically write and register an artifact. Refused once the run is terminal."""
        target = self._safe_target(run_id, relpath)
        with self._run_lock(run_id):
            current = self.status(run_id)
            if current in TERMINAL:
                raise IllegalTransition(f"run {run_id} is {current.value}; artifacts are immutable")
            _atomic_write(target, data)
            digest = content_hash(data)
            with self._db() as con:
                con.execute(
                    "insert or replace into artifacts values (?,?,?,?)",
                    (run_id, relpath, digest, len(data)),
                )
        return digest

    def verify_artifacts(self, run_id: str) -> list[str]:
        """Re-hash every registered artifact; return one message per mismatch."""
        with self._db() as con:
            rows = con.execute(
                "select relpath, sha256, size from artifacts where run_id=? order by relpath",
                (run_id,),
            ).fetchall()
        problems: list[str] = []
        for relpath, digest, size in rows:
            try:
                path = self._safe_target(run_id, relpath)
                data = path.read_bytes()
            except (OSError, UnsafePath):
                problems.append(f"{relpath}: missing or unreadable")
                continue
            if len(data) != size or content_hash(data) != digest:
                problems.append(f"{relpath}: content does not match the registered hash")
        return problems

    def complete(
        self,
        run_id: str,
        expected_outputs: Iterable[str],
        validator: Callable[[Path], bool],
    ) -> None:
        """Reach COMPLETED only if every check passes; otherwise raise CompletionRefused.

        The run must be RUNNING, EXPORTING or VERIFYING; it is advanced to VERIFYING,
        the checks run, and on any failure it stays there (not completed). The manifest is
        written durably BEFORE the registry moves to COMPLETED; a crash in between is
        repaired by ``reconcile()``. Holds the per-run lock throughout.
        """
        expected = sorted(set(expected_outputs))
        with self._run_lock(run_id):
            current = self.status(run_id)
            if current not in _PRE_VERIFY:
                raise IllegalTransition(f"cannot complete a run that is {current.value}")
            if current is RunStatus.RUNNING:
                self._set_status(run_id, RunStatus.EXPORTING)
            if self.status(run_id) is RunStatus.EXPORTING:
                self._set_status(run_id, RunStatus.VERIFYING)

            registered = self.list_artifacts(run_id)
            missing = [r for r in expected if r not in registered]
            if missing:
                raise CompletionRefused(f"expected outputs not registered: {missing}")
            problems = self.verify_artifacts(run_id)
            if problems:
                raise CompletionRefused(f"artifact verification failed: {problems}")
            if validator(self.run_dir(run_id)) is not True:
                raise CompletionRefused("validator rejected the run outputs")

            content = self._manifest_content(run_id, expected)
            manifest = {
                "run_id": run_id,
                "completed_at_utc": _now(),
                "content": content,
                "content_hash": content_hash(canonical_json(content)),
            }
            _atomic_write(self.run_dir(run_id) / "manifest.json", canonical_json(manifest))
            self._set_status(run_id, RunStatus.COMPLETED)

    def _manifest_content(self, run_id: str, expected: list[str]) -> dict:
        with self._db() as con:
            rows = con.execute(
                "select relpath, sha256, size from artifacts where run_id=? order by relpath",
                (run_id,),
            ).fetchall()
            req_hash = con.execute(
                "select request_hash from runs where run_id=?", (run_id,)
            ).fetchone()[0]
        return {
            "schema_version": "1.0",
            "request_hash": req_hash,
            "expected_outputs": expected,
            "artifacts": [{"relpath": r, "sha256": h, "size": s} for r, h, s in rows],
        }

    def _check_manifest(self, run_id: str) -> list[str]:
        """Problems found re-checking the manifest against the registry and the disk."""
        path = self.run_dir(run_id) / "manifest.json"
        try:
            manifest = json.loads(path.read_bytes())
            content = manifest["content"]
            if manifest["content_hash"] != content_hash(canonical_json(content)):
                return ["manifest.json: content_hash does not match its content"]
            listed = {a["relpath"]: (a["sha256"], a["size"]) for a in content["artifacts"]}
            expected = list(content["expected_outputs"])
            req_hash = content["request_hash"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return [f"manifest.json: unreadable or malformed ({exc})"]
        problems: list[str] = []
        with self._db() as con:
            row = con.execute("select request_hash from runs where run_id=?", (run_id,)).fetchone()
        if row is None or row[0] != req_hash:
            problems.append("manifest.json: request_hash differs from the registry")
        registered = self.list_artifacts(run_id)
        if {k: v for k, (v, _) in listed.items()} != registered:
            problems.append("manifest.json: artifact list differs from the registry")
        problems += [f"expected output {r} not in manifest" for r in expected if r not in listed]
        for relpath, (digest, size) in listed.items():
            try:
                data = self._safe_target(run_id, relpath).read_bytes()
            except (OSError, UnsafePath):
                problems.append(f"{relpath}: missing or unreadable")
                continue
            if len(data) != size or content_hash(data) != digest:
                problems.append(f"{relpath}: content does not match the manifest")
        return problems

    def verify_completed(
        self, run_id: str, extra_check: Callable[[Path], list[str]] | None = None
    ) -> list[str]:
        """Re-hash a COMPLETED run's artifacts against its manifest; return mismatches.

        ``extra_check`` (the engine's own, e.g. whether the same validator build still stands behind the
        run's report) takes the run directory and returns more problems."""
        current = self.status(run_id)
        if current is not RunStatus.COMPLETED:
            raise IllegalTransition(f"run {run_id} is {current.value}, not COMPLETED")
        problems = self._check_manifest(run_id)
        if extra_check is not None:
            problems = [*problems, *extra_check(self.run_dir(run_id))]
        return problems

    def reconcile(self, validator: Callable[[Path], bool] | None = None) -> dict[str, RunStatus]:
        """Repair runs left in VERIFYING after a crash between manifest write and status update.

        A VERIFYING run whose manifest.json exists is fully re-checked (manifest hash, request
        hash, artifact list, every artifact hash, expected outputs, plus ``validator`` if given).
        It becomes COMPLETED only if all pass; otherwise it stays VERIFYING and the reason is
        recorded. Runs locked by another writer are skipped. Returns {run_id: new status}.
        """
        with self._db() as con:
            ids = [
                r[0]
                for r in con.execute(
                    "select run_id from runs where status=?", (RunStatus.VERIFYING.value,)
                )
            ]
        done: dict[str, RunStatus] = {}
        for run_id in ids:
            if not (self.run_dir(run_id) / "manifest.json").exists():
                continue
            try:
                with self._run_lock(run_id, timeout=0.0):
                    if self.status(run_id) is not RunStatus.VERIFYING:
                        continue
                    problems = self._check_manifest(run_id)
                    if not problems and validator is not None:
                        if validator(self.run_dir(run_id)) is not True:
                            problems = ["validator rejected the run outputs"]
                    if problems:
                        self._set_status_reason(run_id, "reconcile refused: " + "; ".join(problems))
                    else:
                        self._set_status(run_id, RunStatus.COMPLETED)
                        done[run_id] = RunStatus.COMPLETED
            except RunLocked:
                continue
        return done

    def _set_status_reason(self, run_id: str, reason: str) -> None:
        with self._db() as con:
            con.execute(
                "update runs set failure_reason=?, updated_at_utc=? where run_id=?",
                (reason, _now(), run_id),
            )

    def fail(self, run_id: str, reason: str, logs: dict[str, bytes]) -> None:
        """Store logs under incomplete/logs/ and set FAILED. Partial artifacts stay in place."""
        self.status(run_id)
        targets = {name: self._safe_target(run_id, name, base="incomplete/logs") for name in logs}
        for name, target in targets.items():
            _atomic_write(target, logs[name])
        self._set_status(run_id, RunStatus.FAILED, reason)
