"""WorldExportEngine: a SimulationRequest run on the World's race exporter, stored as Parquet.

A sibling of ``WorldRaceEngine`` (same engine id, same request validation, same executed-tree checks
and provenance), selected by ``request.solver.name == "race_export"``. It starts the exporter only
through ``WorldEngineAdapter``'s ``race_export`` command, converts the JSON the World writes into
Parquet, and refuses to let a run complete unless ``check_replay_export`` and the existing race
checks pass over what would be stored.

``request.solver.options`` holds ``track``, ``car``, ``laps``, ``cars``, ``damage`` (as for
``race_canonical``) and ``trace_hz``, the trace sampling rate (1 to 120, a divisor of the World's
120 Hz field update is not required: the exporter samples every round(120 / trace_hz)-th update).
The seed is ``execution.seed``. A trace rate is part of the hashed request, so two requests that
sample differently never share a hash.

Run layout (the same relative paths in staging and in the store)::

    outputs/export/manifest.json          the World's manifest, byte for byte
    outputs/export/race.json              the canonical race document, byte for byte
    outputs/export/parquet_index.json     every Parquet file with its rows, hash and source hash
    outputs/export/tables/<table>.parquet laps, pits, race_control, intervals, grid, weather
    outputs/export/traces/<driver>.parquet
    provenance.json, logs/stdout.log, logs/stderr.log, validation/report.json

The raw JSON the World wrote stays in staging (``world_export/``) and is not stored: its hashes are
in the manifest and in ``parquet_index.json``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from parc.runs.orchestrator import EngineResult
from parc.runs.request import SimulationRequest, request_hash
from parc.world import export_checks as X
from parc.world import export_parquet as P
from parc.world import validate as V
from parc.world.adapter import MAX_TRACE_HZ
from parc.world.engine import OPTION_KEYS, WorldRaceEngine, race_args

VALIDATOR_ID = "parc.world.race_export_output"
VALIDATOR_VERSION = "1"
COMMAND_ID = "race_export"
EXPORT_DIR = "outputs/export"
RAW_DIR = "world_export"
# Everything that decides whether an export passes. Their bytes make the validator build id
# recorded in every run's report, so a later reader can tell which checks judged the run.
VALIDATOR_FILES = (
    "export_engine.py",
    "contracts.py",
    "export_checks.py",
    "export_parquet.py",
    "validate.py",
    "export_checks.yaml",
)
MAX_NAMED = 10


def export_validator_sha256() -> str:
    here = Path(__file__).resolve().parent
    paths = {name: here / name for name in VALIDATOR_FILES if name.endswith(".py")}
    paths["export_checks.yaml"] = X.DEFAULT_SETTINGS_PATH
    h = hashlib.sha256()
    for name in sorted(paths):
        data = paths[name].read_bytes()
        h.update(len(name).to_bytes(8, "big") + name.encode() + len(data).to_bytes(8, "big") + data)
    return "sha256:" + h.hexdigest()


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


class WorldExportEngine(WorldRaceEngine):
    command_id = COMMAND_ID
    option_keys = (*OPTION_KEYS, "trace_hz")
    validator_id = VALIDATOR_ID
    validator_version = VALIDATOR_VERSION

    def current_validator_sha256(self) -> str:
        return export_validator_sha256()

    def _option_problems(self, options: Mapping[str, Any]) -> list[str]:
        value = options["trace_hz"]
        if type(value) is not int or not 1 <= value <= MAX_TRACE_HZ:
            return [f"solver.options.trace_hz must be an int in 1..{MAX_TRACE_HZ}"]
        return []

    # -- Engine protocol -------------------------------------------------------------------
    def execute(self, request: SimulationRequest, run_dir: Path) -> EngineResult:
        run_dir = Path(run_dir)
        if self._adapter is None:
            from parc.world.adapter import WorldEngineAdapter

            self._adapter = WorldEngineAdapter(world_dir=self._world_dir)
        args = {
            **race_args(request),
            "trace_hz": request.solver.options["trace_hz"],
            "request_hash": request_hash(request),
        }
        result = self._adapter.run(COMMAND_ID, args, run_dir, request.execution.max_runtime_s)
        self._write_provenance(request, run_dir, result)
        if result.status != "succeeded":
            return EngineResult(result.status, (), f"exit code {result.exit_code}")
        files = P.convert_json_export(run_dir / RAW_DIR, run_dir / EXPORT_DIR)
        outputs = (
            f"{EXPORT_DIR}/manifest.json",
            f"{EXPORT_DIR}/race.json",
            f"{EXPORT_DIR}/{P.INDEX_NAME}",
            *(f"{EXPORT_DIR}/{f.path}" for f in files),
            "provenance.json",
        )
        return EngineResult("succeeded", outputs)

    def check_outputs(self, request: SimulationRequest, run_dir: Path) -> tuple[bool, list[dict]]:
        run_dir = Path(run_dir)
        export = run_dir / EXPORT_DIR
        try:
            expected = race_args(request)
        except (KeyError, TypeError) as exc:
            return False, [
                V.make_check("request_parameters", False, f"unusable race parameters: {exc!r}")
            ]
        commit = request.world_commit or ""
        _, checks = V.validate_race_file(export / "race.json", expected, commit)
        checks = list(checks)
        checks.append(self._parquet_files_check(export))
        loaded = self._load(export)
        if isinstance(loaded, str):
            checks.append(V.make_check("export_contract", False, loaded))
        else:
            checks += [
                self._contract_check(loaded),
                self._request_check(loaded, request, expected, commit),
                self._race_hash_check(loaded, export),
                *self._race_agreement_checks(loaded, export),
            ]
        build = self.verify_run_dir(run_dir)
        checks += [
            self._provenance_check(run_dir, commit),
            V.make_check("validator_build_matches", not build, "; ".join(build)),
        ]
        return all(c["ok"] for c in checks), checks

    # -- the checks ------------------------------------------------------------------------
    @staticmethod
    def _load(export: Path) -> P.ParquetExport | str:
        try:
            return P.read_parquet_export(export)
        except Exception as exc:  # unreadable, missing or corrupt: a failed check, never a crash
            return f"the stored export cannot be read: {type(exc).__name__}: {exc}"

    @staticmethod
    def _parquet_files_check(export: Path) -> V.Check:
        problems = P.verify_parquet_files(export)
        return V.make_check("export_parquet_files", not problems, "; ".join(problems[:MAX_NAMED]))

    @staticmethod
    def _contract_check(loaded: P.ParquetExport) -> V.Check:
        findings = X.check_replay_export(loaded.manifest, loaded.tables, X.load_settings())
        bad = X.errors(findings)
        shown = "; ".join(str(f) for f in findings[:MAX_NAMED])
        return V.make_check("export_contract", not bad, shown)

    @staticmethod
    def _request_check(
        loaded: P.ParquetExport,
        request: SimulationRequest,
        expected: Mapping[str, Any],
        commit: str,
    ) -> V.Check:
        m = loaded.manifest
        replay = m.get("replay") or {}
        inputs = replay.get("inputs") or {}
        problems = []
        if m.get("export_kind") != "replay":
            problems.append(f"export_kind {m.get('export_kind')!r} is not 'replay'")
        if m.get("world_commit") != commit:
            problems.append(f"world_commit {m.get('world_commit')!r}, request has {commit!r}")
        for key in ("track", "car", "laps", "cars", "seed", "damage"):
            got = inputs.get(key)
            if type(got) is not type(expected[key]) or got != expected[key]:
                problems.append(
                    f"inputs.{key}: manifest has {got!r}, request has {expected[key]!r}"
                )
        linked = (m.get("run_linkage") or {}).get("request_hash")
        if linked != request_hash(request):
            problems.append(f"run_linkage.request_hash {linked!r} is not this request's hash")
        requested = (replay.get("trace") or {}).get("requested_hz")
        want = request.solver.options.get("trace_hz")
        if requested != want:
            problems.append(f"trace.requested_hz is {requested!r}, request has trace_hz {want!r}")
        return V.make_check("export_manifest_matches_request", not problems, "; ".join(problems))

    @staticmethod
    def _race_hash_check(loaded: P.ParquetExport, export: Path) -> V.Check:
        want = ((loaded.manifest.get("replay") or {}).get("race_result") or {}).get("sha256")
        try:
            got = _sha((export / "race.json").read_bytes())
        except OSError as exc:
            return V.make_check("export_race_hash", False, f"race.json unreadable: {exc}")
        return V.make_check("export_race_hash", got == want, f"file {got}, manifest {want}")

    @staticmethod
    def _race_agreement_checks(loaded: P.ParquetExport, export: Path) -> list[V.Check]:
        """The exporter's tables must agree with the canonical race document stored beside them."""
        try:
            race = json.loads((export / "race.json").read_bytes())
            cars = [c for c in race["cars"]]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            detail = f"race.json unusable: {exc!r}"
            return [
                V.make_check("export_drivers_match_race", False, detail),
                V.make_check("export_laps_match_race", False, detail),
            ]
        codes = [c.get("code") for c in cars]
        drivers = (loaded.manifest.get("replay") or {}).get("drivers")
        checks = [
            V.make_check(
                "export_drivers_match_race",
                drivers == codes,
                f"manifest drivers {drivers!r}, race cars {codes!r}",
            )
        ]
        lap_rows: dict[str, list[dict]] = {}
        for row in loaded.tables["laps"]:
            lap_rows.setdefault(row["driver_id"], []).append(row)
        problems = []
        for car in cars:
            code, times = car.get("code"), car.get("lap_times_ms")
            rows = sorted(lap_rows.get(code, []), key=lambda r: r["lap_number"])
            if not isinstance(times, list) or len(rows) != len(times):
                problems.append(f"{code}: {len(rows)} lap rows, race has {times and len(times)}")
                continue
            for k, (row, ms) in enumerate(zip(rows, times, strict=True)):
                if row["lap_number"] != k + 1 or round(row["lap_time_s"] * 1000) != ms:
                    problems.append(
                        f"{code} lap {k + 1}: table {row['lap_time_s']} s, race {ms} ms"
                    )
        extra = sorted(set(lap_rows) - set(codes))
        if extra:
            problems.append(f"lap rows for drivers not in the race: {extra}")
        checks.append(
            V.make_check("export_laps_match_race", not problems, "; ".join(problems[:MAX_NAMED]))
        )
        return checks
