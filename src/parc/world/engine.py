"""WorldRaceEngine: a SimulationRequest run on the World's full-physics headless race.

Implements ``parc.runs.orchestrator.Engine`` over ``WorldEngineAdapter``'s ``race_canonical`` command.
It starts the command only through the adapter, never imports ``world/`` and rewrites no physics.

Where the race parameters live in the request
---------------------------------------------
``request.solver.options`` holds exactly ``track``, ``car``, ``laps``, ``cars`` and ``damage``, and
``request.solver.name`` must be ``"race_canonical"`` (the adapter's command id). The seed is
``request.execution.seed``, its one existing home, so it is not repeated in the options (a ``seed`` option
is a problem). The choice is explicit rather than free-form: ``solver`` is part of the hashed request body
(``request_hash``), as is ``execution``, so two requests that would race differently can never share a hash,
and ``configuration`` holds only config hashes (``sha256:...``), not ids such as a track name. Unknown or
missing keys are problems, not defaults, so no race parameter is ever implied.

Run layout (the same relative paths in staging and in the store)::

    outputs/race.json          canonical race result (parc.race-canonical/1)
    outputs/race_audit.json    entropy probe counts and generateUUID calls
    provenance.json            how and where it was executed
    logs/stdout.log, logs/stderr.log
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from parc.runs.canonical import canonical_json, content_hash
from parc.runs.orchestrator import EngineResult
from parc.runs.request import SimulationRequest, request_hash
from parc.world import validate as V
from parc.world.adapter import (
    CARS,
    DAMAGE,
    MAX_CARS,
    MAX_LAPS,
    MAX_SEED,
    MIN_CARS,
    TRACKS,
    WORLD_DIR,
    WorldEngineAdapter,
    WorldRunResult,
)

ENGINE_ID = "world_full_physics"
COMMAND_ID = "race_canonical"
RACE_RELPATH = "outputs/race.json"
AUDIT_RELPATH = "outputs/race_audit.json"
PROVENANCE_RELPATH = "provenance.json"
PROVENANCE_SCHEMA_VERSION = "1.0"
OPTION_KEYS = ("track", "car", "laps", "cars", "damage")
STAGING_TOKEN = "<staging>"


REPORT_RELPATH = "validation/report.json"
MANIFEST_NAME = "MANIFEST.sha256"
PATCHES_NAME = "PATCHES.json"
PATCHES_SCHEMA = "parc.world-patches/1"
INSTALLED_LOCK = "node_modules/.package-lock.json"
PARC_SCRIPTS_DIR = "scripts/parc"
MAX_NAMED = 10
_LOCK_FIELDS = ("name", "version", "integrity")


class _Runner(Protocol):
    def run(
        self, command_id: str, args: Mapping[str, Any], run_dir: Path, timeout_s: float
    ) -> WorldRunResult: ...


def race_args(request: SimulationRequest) -> dict[str, Any]:
    """The adapter's six race arguments from the request (options for five, execution for the seed)."""
    options = request.solver.options
    return {**{k: options[k] for k in OPTION_KEYS}, "seed": request.execution.seed}


def _is_int(value: Any, lo: int, hi: int) -> bool:
    return type(value) is int and lo <= value <= hi


def _sha(path: Path) -> str:
    return content_hash(path.read_bytes())


# -- the executed tree: what is about to run is what the manifest and lock say ---------------------
def _file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def patch_set_sha256(world_dir: Path) -> str | None:
    """Hash of ``PATCHES.json`` (Parc Fermé's patch set), or None when the World has no patches."""
    path = Path(world_dir) / PATCHES_NAME
    return content_hash(path.read_bytes()) if path.is_file() else None


def _load_patches(
    world: Path, manifest: Mapping[str, str]
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """The accepted patch entries by relative path, and the problems found in ``PATCHES.json``.

    An entry is accepted only if its path is a manifest file inside the World and its ``upstream_sha256`` is the
    manifest's own line for that file. ``MANIFEST.sha256`` stays the upstream record; nothing here edits it."""
    path = world / PATCHES_NAME
    if not path.is_file():
        return {}, []
    try:
        doc = json.loads(path.read_bytes())
        if (
            not isinstance(doc, dict)
            or doc.get("schema") != PATCHES_SCHEMA
            or not isinstance(doc.get("patches"), list)
        ):
            raise ValueError(f"not a {PATCHES_SCHEMA} document")
    except (OSError, ValueError) as exc:
        return {}, [f"{PATCHES_NAME} unreadable or malformed: {exc}"]
    accepted: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    for entry in doc["patches"]:
        rel = entry.get("file") if isinstance(entry, dict) else None
        up, post = (
            (entry.get("upstream_sha256"), entry.get("patched_sha256"))
            if isinstance(entry, dict)
            else (None, None)
        )
        if not (isinstance(rel, str) and isinstance(up, str) and isinstance(post, str)):
            problems.append(f"{PATCHES_NAME}: entry {entry!r} is malformed")
            continue
        if not (world / rel).resolve().is_relative_to(world.resolve()):
            problems.append(f"{rel} ({PATCHES_NAME} path leaves the World)")
        elif rel not in manifest:
            problems.append(f"{rel} (listed in {PATCHES_NAME} but not in {MANIFEST_NAME})")
        elif manifest[rel] != up:
            problems.append(
                f"{rel} ({PATCHES_NAME} upstream_sha256 is not the {MANIFEST_NAME} line)"
            )
        else:
            accepted[rel] = entry
    return accepted, problems


def manifest_problems(world_dir: Path) -> list[str]:
    """Re-hash every file in ``MANIFEST.sha256`` (``<sha256>  <relpath>``); one message naming up to 10.

    A file listed in ``PATCHES.json`` passes only at its post-patch hash (see ``_load_patches``)."""
    world = Path(world_dir)
    try:
        lines = (world / MANIFEST_NAME).read_text().splitlines()
    except OSError as exc:
        return [f"World manifest {MANIFEST_NAME} unreadable: {exc}"]
    manifest: dict[str, str] = {}
    for line in lines:
        digest, sep, rel = line.partition("  ")
        if line.strip() and sep and rel:
            manifest[rel] = digest
    patches, bad = _load_patches(world, manifest)
    total = 0
    for line in lines:
        if not line.strip():
            continue
        total += 1
        digest, sep, rel = line.partition("  ")
        target = (world / rel).resolve()
        if not sep or not rel or not target.is_relative_to(world.resolve()):
            bad.append(f"{rel or line!r} (malformed manifest line)")
        elif not target.is_file():
            bad.append(f"{rel} (missing)")
        elif rel in patches:
            actual = _file_sha(target)
            if actual == patches[rel]["patched_sha256"]:
                continue
            bad.append(
                f"{rel} (patch not applied: still upstream)"
                if actual == digest
                else f"{rel} (neither upstream nor post-patch)"
            )
        elif _file_sha(target) != digest:
            bad.append(f"{rel} (changed)")
    if not bad:
        return []
    return [
        f"World tree differs from {MANIFEST_NAME}: {len(bad)} of {total} file(s) missing or "
        f"changed; first {min(len(bad), MAX_NAMED)}: " + ", ".join(bad[:MAX_NAMED])
    ]


def _packages(path: Path) -> dict[str, Any]:
    packages = json.loads(path.read_bytes()).get("packages")
    if not isinstance(packages, dict):
        raise ValueError("no 'packages' mapping")
    return packages


def dependency_problems(world_dir: Path) -> list[str]:
    """The installed tree (npm's own ``node_modules/.package-lock.json``) must match ``package-lock.json``."""
    world = Path(world_dir)
    installed_path = world / INSTALLED_LOCK
    if not installed_path.is_file():
        return [f"dependencies not installed: {INSTALLED_LOCK} is missing (run npm ci in world/)"]
    try:
        installed = _packages(installed_path)
        locked = _packages(world / "package-lock.json")
    except (OSError, ValueError) as exc:
        return [f"dependency records unreadable: {exc}"]
    bad: list[str] = []
    for key, entry in sorted(installed.items()):
        want = locked.get(key)
        if not isinstance(want, dict) or not isinstance(entry, dict):
            bad.append(f"{key} (installed but not in package-lock.json)")
            continue
        diffs = [f for f in _LOCK_FIELDS if entry.get(f) != want.get(f)]
        if diffs:
            bad.append(f"{key} ({'/'.join(diffs)} differs)")
    if not bad:
        return []
    return [
        f"installed node_modules differs from package-lock.json: {len(bad)} package(s); "
        f"first {min(len(bad), MAX_NAMED)}: " + ", ".join(bad[:MAX_NAMED])
    ]


def executed_tree_problems(world_dir: Path) -> list[str]:
    return [*manifest_problems(world_dir), *dependency_problems(world_dir)]


def parc_scripts_sha256(world_dir: Path) -> str:
    """Deterministic hash over ``scripts/parc/``: sorted relative paths and file bytes.

    Parc's own World files are not in the upstream manifest, so this is how a run records them."""
    root = Path(world_dir) / PARC_SCRIPTS_DIR
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix().encode()
        data = path.read_bytes()
        h.update(len(rel).to_bytes(8, "big") + rel + len(data).to_bytes(8, "big") + data)
    return "sha256:" + h.hexdigest()


class WorldRaceEngine:
    engine_id = ENGINE_ID
    # What a subclass changes: the adapter command, the solver name that selects it and the
    # solver.options keys it takes. The race_canonical values are the defaults.
    command_id = COMMAND_ID
    option_keys: tuple[str, ...] = OPTION_KEYS
    validator_id = V.VALIDATOR_ID
    validator_version = V.VALIDATOR_VERSION

    def current_validator_sha256(self) -> str:
        return V.validator_code_sha256()

    @property
    def validator_code_sha256(self) -> str:
        return self.current_validator_sha256()

    def __init__(self, adapter: _Runner | None = None, world_dir: Path = WORLD_DIR) -> None:
        self._world_dir = Path(world_dir)
        self._adapter = adapter  # built on first use: validate() needs no node

    def pinned_commit(self) -> str:
        upstream = json.loads((self._world_dir / "UPSTREAM.json").read_text())
        return str(upstream["pinned_sha"])

    # -- Engine protocol -------------------------------------------------------------------
    def validate(self, request: SimulationRequest) -> list[str]:
        problems: list[str] = []
        pinned = self.pinned_commit()
        if request.world_commit != pinned:
            problems.append(
                f"world_commit {request.world_commit} is not the World's pinned commit {pinned}"
            )
        if request.run_kind != "world_race":
            problems.append(f"run_kind {request.run_kind!r} is not supported; only 'world_race'")
        if request.solver.name != self.command_id:
            problems.append(f"solver.name must be {self.command_id!r}, got {request.solver.name!r}")
        if request.execution.replicate_count != 1:
            problems.append("execution.replicate_count must be 1 (one deterministic race per run)")
        if not _is_int(request.execution.seed, 0, MAX_SEED):
            problems.append(f"execution.seed must be an int in 0..{MAX_SEED}")

        options = request.solver.options
        unknown = sorted(set(options) - set(self.option_keys))
        missing = sorted(set(self.option_keys) - set(options))
        if unknown:
            problems.append(
                f"unknown solver.options key(s) {unknown} (the seed is execution.seed, not an option)"
            )
        if missing:
            problems.append(f"missing solver.options key(s) {missing}")
        if not missing:
            problems.extend(self._option_problems(options))
            for key, allowed in (("track", TRACKS), ("car", CARS), ("damage", DAMAGE)):
                if type(options[key]) is not str or options[key] not in allowed:
                    problems.append(f"solver.options.{key} must be one of {sorted(allowed)}")
            if not _is_int(options["laps"], 1, MAX_LAPS):
                problems.append(f"solver.options.laps must be an int in 1..{MAX_LAPS}")
            if not _is_int(options["cars"], MIN_CARS, MAX_CARS):
                problems.append(f"solver.options.cars must be an int in {MIN_CARS}..{MAX_CARS}")
        if (
            not problems
        ):  # the full re-hash is the slow part; only worth doing for a runnable request
            problems.extend(executed_tree_problems(self._world_dir))
        return problems

    def _option_problems(self, options: Mapping[str, Any]) -> list[str]:
        """Problems with option keys beyond the five race ones (none for race_canonical)."""
        return []

    def execute(self, request: SimulationRequest, run_dir: Path) -> EngineResult:
        run_dir = Path(run_dir)
        if self._adapter is None:
            self._adapter = WorldEngineAdapter(world_dir=self._world_dir)
        result = self._adapter.run(
            COMMAND_ID, race_args(request), run_dir, request.execution.max_runtime_s
        )
        self._write_provenance(request, run_dir, result)
        if result.status != "succeeded":
            return EngineResult(result.status, (), f"exit code {result.exit_code}")
        return EngineResult("succeeded", (RACE_RELPATH, AUDIT_RELPATH, PROVENANCE_RELPATH))

    def check_outputs(self, request: SimulationRequest, run_dir: Path) -> tuple[bool, list[dict]]:
        run_dir = Path(run_dir)
        try:
            expected = race_args(request)
        except (KeyError, TypeError) as exc:
            return False, [
                V.make_check("request_parameters", False, f"unusable race parameters: {exc!r}")
            ]
        commit = request.world_commit or ""
        _, checks = V.validate_race_file(run_dir / RACE_RELPATH, expected, commit)
        _, audit_checks = V.validate_audit_file(run_dir / AUDIT_RELPATH, expected, commit)
        build = self.verify_run_dir(run_dir)
        checks = [
            *checks,
            *audit_checks,
            self._provenance_check(run_dir, commit),
            V.make_check("validator_build_matches", not build, "; ".join(build)),
        ]
        return all(c["ok"] for c in checks), checks

    def verify_run_dir(self, run_dir: Path) -> list[str]:
        """Problems with the validation report's claim of who judged the run (none if no report yet).

        A report whose recorded validator hash differs from this build's is an error, not a warning: the
        report says the run passed checks that are no longer the checks in the code."""
        report_path = Path(run_dir) / REPORT_RELPATH
        if not report_path.is_file():
            return []
        try:
            recorded = json.loads(report_path.read_bytes()).get("validator_code_sha256")
        except (OSError, ValueError, AttributeError) as exc:
            return [f"validation report unreadable: {exc!r}"]
        current = self.current_validator_sha256()
        if recorded != current:
            return [
                f"validated by a different validator build: report records {recorded!r}, "
                f"this code is {current!r}"
            ]
        return []

    # -- provenance ------------------------------------------------------------------------
    def _write_provenance(
        self, request: SimulationRequest, run_dir: Path, result: WorldRunResult
    ) -> None:
        node = result.argv[0]
        node_binary = Path(shutil.which(node) or node).resolve()
        node_version = subprocess.run(
            [node, "--version"], capture_output=True, text=True, timeout=30, check=True, shell=False
        ).stdout.strip()
        staging = str(run_dir.resolve())
        document = {
            "schema_version": PROVENANCE_SCHEMA_VERSION,
            # Reproducible: the same request on the same machine and toolchain gives the same bytes here
            "stable": {
                "engine_id": ENGINE_ID,
                "request_hash": request_hash(request),
                "adapter_command_id": self.command_id,
                # the staging directory is different every time, so it is replaced by a token
                "adapter_argv": [a.replace(staging, STAGING_TOKEN) for a in result.argv],
                "node_executable": node,
                "node_version": node_version,
                "node_binary_sha256": "sha256:" + _file_sha(node_binary),
                "parc_scripts_sha256": parc_scripts_sha256(self._world_dir),
                "installed_dependencies_sha256": _sha(self._world_dir / INSTALLED_LOCK),
                "world_commit": self.pinned_commit(),
                "world_manifest_sha256": _sha(self._world_dir / "MANIFEST.sha256"),
                # Parc Fermé's patched inherited files (world/PATCHES.json); None when the World has none
                "world_patches_sha256": patch_set_sha256(self._world_dir),
                "world_package_lock_sha256": _sha(self._world_dir / "package-lock.json"),
                "platform": platform.platform(),
                "machine": platform.machine(),
            },
            # Not reproducible by nature; kept apart so nothing stable is mixed with it
            "wall_clock_not_reproducible": {"execution_wall_time_s": result.wall_time_s},
        }
        (run_dir / PROVENANCE_RELPATH).write_bytes(canonical_json(document))

    def _provenance_check(self, run_dir: Path, commit: str) -> V.Check:
        try:
            stable = json.loads((run_dir / PROVENANCE_RELPATH).read_bytes())["stable"]
            ok = stable["world_commit"] == commit and bool(stable["node_version"])
            return V.make_check(
                "provenance_present", ok, f"world_commit {stable['world_commit']!r}"
            )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return V.make_check("provenance_present", False, f"provenance.json: {exc!r}")
