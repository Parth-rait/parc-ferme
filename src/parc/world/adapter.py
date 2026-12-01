"""WorldEngineAdapter: run a fixed, allowlisted World command as a child process.

Only starts a process (LLD 4.4). It never imports ``world/`` (CLAUDE.md invariant 9), uses no shell
and no npm, validates every argument against an allowlist before anything starts, and in W0 parses
nothing beyond the exit code and the captured logs. A failed or timed-out run is returned, never
retried (LLD 14).
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

WORLD_DIR = Path(__file__).resolve().parents[3] / "world"

TRACKS = frozenset({"rwanda_official_short", "rwanda_official"})
CARS = frozenset({"f12026-car"})
DAMAGE = frozenset({"off", "reduced", "full"})
# Resource guard, not a World limit: a one-lap smoke run takes about 10 s, so 100 laps is
# several minutes of CPU, plenty for a W0 run and far from an unbounded request.
MAX_LAPS = 100
# The World clamps cars to 1..12 itself (race-headless.ts); we do not raise it.
MIN_CARS, MAX_CARS = 1, 12
MAX_SEED = 2**31 - 1
# The World's field update runs at 120 Hz (race-headless.ts); a trace is sampled every N-th update,
# so the rate asked for cannot exceed it. Allowlist bound, not a physics value.
MAX_TRACE_HZ = 120
_REQUEST_HASH = re.compile(r"sha256:[0-9a-f]{64}")

# NEXT_PUBLIC_HOSTED_CONTENT is read as `=== "1"` (world/src/lib/hosted-content.ts:8), so any
# other value disables hosted content. The World must never fetch hosted content.
HOSTED_CONTENT_OFF = "0"

Status = Literal["succeeded", "failed", "timed_out"]
# (validated-by-the-builder args, absolute-or-relative run_dir) -> argv
ArgvBuilder = Callable[[Mapping[str, Any], Path], list[str]]


class WorldAdapterError(Exception):
    """Base class; raised before any process starts."""


class UnknownCommandError(WorldAdapterError):
    """The command id is not in the allowlist."""


class InvalidArgumentError(WorldAdapterError):
    """An argument key or value is outside its allowlist."""


class NodeNotFoundError(WorldAdapterError):
    """No node executable on PATH."""


@dataclass(frozen=True)
class WorldRunResult:
    status: Status
    exit_code: int | None  # None when the process was killed on timeout or never started
    wall_time_s: float
    argv: tuple[str, ...]
    stdout_path: Path
    stderr_path: Path


def _int_in(args: Mapping[str, Any], key: str, lo: int, hi: int) -> int:
    value = args[key]
    if type(value) is not int:  # rejects bool, float, str
        raise InvalidArgumentError(f"{key} must be an int, got {type(value).__name__}")
    if not lo <= value <= hi:
        raise InvalidArgumentError(f"{key} must be in {lo}..{hi}, got {value}")
    return value


def _choice(args: Mapping[str, Any], key: str, allowed: frozenset[str]) -> str:
    value = args[key]
    if type(value) is not str or value not in allowed:
        raise InvalidArgumentError(f"{key} must be one of {sorted(allowed)}")
    return value


_RACE_KEYS = frozenset({"track", "car", "laps", "cars", "seed", "damage"})
_EXPORT_KEYS = _RACE_KEYS | {"trace_hz", "request_hash"}


def _validate_race_args(args: Mapping[str, Any], allowed: frozenset[str] = _RACE_KEYS) -> list[str]:
    """The six allowlisted race arguments as flag/value pairs; raises before anything starts.

    ``allowed`` is the full key set of the command (a command with extra arguments validates those itself)."""
    if not isinstance(args, Mapping):
        raise InvalidArgumentError("args must be a mapping")
    unknown = set(args) - allowed
    if unknown:
        raise InvalidArgumentError(f"unknown argument(s): {sorted(map(str, unknown))}")
    missing = allowed - set(args)
    if missing:
        raise InvalidArgumentError(f"missing argument(s): {sorted(missing)}")
    return [
        "--track",
        _choice(args, "track", TRACKS),
        "--car",
        _choice(args, "car", CARS),
        "--laps",
        str(_int_in(args, "laps", 1, MAX_LAPS)),
        "--cars",
        str(_int_in(args, "cars", MIN_CARS, MAX_CARS)),
        "--seed",
        str(_int_in(args, "seed", 0, MAX_SEED)),
        "--damage",
        _choice(args, "damage", DAMAGE),
    ]


def _node_prefix(node: str, script: str) -> list[str]:
    return [node, "--disable-warning=THREE_CJS_DEPRECATED", "--import", "tsx", script]


def _race_headless_builder(node: str) -> ArgvBuilder:
    def build(args: Mapping[str, Any], run_dir: Path) -> list[str]:
        race = _validate_race_args(args)
        # Same as `npm run race:headless` (world/package.json) without npm or a shell.
        return [*_node_prefix(node, "scripts/race-headless.ts"), *race, "--no-learn"]

    return build


def _race_canonical_builder(node: str) -> ArgvBuilder:
    def build(args: Mapping[str, Any], run_dir: Path) -> list[str]:
        race = _validate_race_args(args)
        # The script forces learning off and has no learning flag, so no --no-learn here.
        # Output paths are chosen here, never by the caller.
        outputs = Path(run_dir).resolve() / "outputs"
        outputs.mkdir(parents=True, exist_ok=True)
        return [
            *_node_prefix(node, "scripts/parc/race-canonical.ts"),
            *race,
            "--out",
            str(outputs / "race.json"),
            "--audit-out",
            str(outputs / "race_audit.json"),
        ]

    return build


def _race_export_builder(node: str) -> ArgvBuilder:
    def build(args: Mapping[str, Any], run_dir: Path) -> list[str]:
        race = _validate_race_args(args, _EXPORT_KEYS)
        hz = _int_in(args, "trace_hz", 1, MAX_TRACE_HZ)
        request_hash = args["request_hash"]
        if type(request_hash) is not str or not _REQUEST_HASH.fullmatch(request_hash):
            raise InvalidArgumentError("request_hash must be 'sha256:' and 64 lowercase hex digits")
        # The exporter makes this directory itself and refuses one that is not empty, so it is not
        # created here. Its path and the trace format are chosen here, never by the caller.
        out_dir = Path(run_dir).resolve() / "world_export"
        return [
            *_node_prefix(node, "scripts/parc/race-export.ts"),
            *race,
            "--out-dir",
            str(out_dir),
            "--trace-hz",
            str(hz),
            "--trace-format",
            "arrays",
            "--request-hash",
            request_hash,
        ]

    return build


def _child_env() -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", ""),
        "NEXT_PUBLIC_HOSTED_CONTENT": HOSTED_CONTENT_OFF,
    }
    for key in ("TMPDIR", "LANG"):  # tsx puts its IPC socket under TMPDIR
        if key in os.environ:
            env[key] = os.environ[key]
    return env


class WorldEngineAdapter:
    """Runs allowlisted World commands. ``commands`` is for tests only."""

    def __init__(
        self,
        commands: Mapping[str, ArgvBuilder] | None = None,
        world_dir: Path = WORLD_DIR,
    ) -> None:
        self._world_dir = Path(world_dir)
        if commands is None:
            node = shutil.which("node")
            if node is None:
                raise NodeNotFoundError("node executable not found on PATH; install Node 22")
            commands = {
                "race_headless": _race_headless_builder(node),
                "race_canonical": _race_canonical_builder(node),
                "race_export": _race_export_builder(node),
            }
        self._commands: dict[str, ArgvBuilder] = dict(commands)

    @property
    def command_ids(self) -> tuple[str, ...]:
        return tuple(self._commands)

    def run(
        self,
        command_id: str,
        args: Mapping[str, Any],
        run_dir: Path,
        timeout_s: float,
    ) -> WorldRunResult:
        builder = self._commands.get(command_id) if isinstance(command_id, str) else None
        if builder is None:
            raise UnknownCommandError(f"unknown command id: {command_id!r}")
        if not isinstance(args, Mapping):
            raise InvalidArgumentError("args must be a mapping")
        if type(timeout_s) not in (int, float) or timeout_s <= 0:
            raise InvalidArgumentError("timeout_s must be a positive number")
        argv = builder(args, Path(run_dir))  # validates; raises before anything starts

        logs = Path(run_dir) / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stdout_path, stderr_path = logs / "stdout.log", logs / "stderr.log"
        started = time.monotonic()
        status: Status
        exit_code: int | None
        with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
            try:
                proc = subprocess.Popen(
                    argv,
                    shell=False,
                    cwd=self._world_dir,
                    env=_child_env(),
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    start_new_session=True,  # own process group so a kill takes grandchildren too
                )
            except OSError as exc:
                err.write(f"failed to start process: {exc}\n".encode())
                return WorldRunResult(
                    "failed",
                    None,
                    time.monotonic() - started,
                    tuple(argv),
                    stdout_path,
                    stderr_path,
                )
            try:
                exit_code = proc.wait(timeout=timeout_s)
                status = "succeeded" if exit_code == 0 else "failed"
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                status, exit_code = "timed_out", None
        return WorldRunResult(
            status, exit_code, time.monotonic() - started, tuple(argv), stdout_path, stderr_path
        )
