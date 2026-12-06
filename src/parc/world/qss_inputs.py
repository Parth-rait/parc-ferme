"""Registered input set for the QSS-versus-World replay comparison (schema ``parc.world.qss_inputs/1``).

An operator stages a set directory ``outputs/world_inputs/<set_id>/`` that holds only copies (never symlinks) of:
a World GGV capability export, a World track pack (geometry and manifest), and one World run's record, inputs and
export. ``validate_registration`` checks that set fail-closed before anything is solved or compared. Every figure
here is MODELLED (World output) or ASSUMED (a chosen processing setting); nothing is measured.

CLI::

    python -m parc.world.qss_inputs stage --set-id ... --ggv ... --track-pack ... --world-run-dir ... --driver ... --lap ...
    python -m parc.world.qss_inputs validate --relpath outputs/world_inputs/<set_id>/qss_inputs.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np

from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.track_io import LoadedTrack, load_world_track_data
from parc.world.hpc_replay import build_hpc_lap_replay

SCHEMA = "parc.world.qss_inputs/1"
ALLOWED_PREFIX = ("outputs", "world_inputs")
CURVATURE_SOURCE = "config/lab/w5_study.json#track_processing.curvature_window_m_world_track"
TOP_KNOT_POLICY = "cap_at_last_valid"
LAP_SPEED_MIN_MPS = 5.0
REPO_ROOT = Path(__file__).resolve().parents[3]

_SET_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_RUN_EXPORT_FILES = ("manifest.json", "laps.json", "race.json")
_STATUSES = ("matched", "recorded_difference", "unavailable")


class QssInputError(ValueError):
    """A registration or staging step refused. The message says what failed."""


@dataclass(frozen=True)
class ValidatedQssInputs:
    registration: dict[str, Any]
    registration_sha256: str
    ggv: dict[str, Any]
    ggv_sha256: str
    track: LoadedTrack
    geometry_sha256: str
    track_id: str
    replay: dict[str, Any]
    file_hashes: dict[str, str]
    compatibility: dict[str, dict[str, Any]]
    limitations: list[str]


# ----------------------------------------------------------------------------- helpers


def _sha256_bytes(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _bare_hex(value: Any) -> str:
    """Strip exactly one ``sha256:`` prefix; the result must be 64 lowercase hex or the comparison fails."""
    if not isinstance(value, str):
        raise QssInputError(f"hash is not a string: {value!r}")
    text = value[len("sha256:") :] if value.startswith("sha256:") else value
    if not _HEX64_RE.match(text):
        raise QssInputError(f"hash is not 64 lowercase hex: {value!r}")
    return text


def _same_hash(a: Any, b: Any) -> bool:
    return _bare_hex(a) == _bare_hex(b)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError) as exc:
        raise QssInputError(f"cannot read JSON {path}: {exc}") from exc


def _need(doc: Any, *keys: str, where: str) -> Any:
    cur = doc
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            raise QssInputError(f"registration is missing {where}.{'.'.join(keys)}")
        cur = cur[key]
    return cur


def _set_dir(root: Path, set_id: str) -> Path:
    return root / ALLOWED_PREFIX[0] / ALLOWED_PREFIX[1] / set_id


def _set_id_from_relpath(relpath: str) -> str:
    if not isinstance(relpath, str) or not relpath:
        raise QssInputError("relpath must be a non-empty string")
    if "\\" in relpath:
        raise QssInputError(f"relpath must use forward slashes: {relpath}")
    parts = PurePosixPath(relpath)
    if parts.is_absolute() or ".." in parts.parts:
        raise QssInputError(f"relpath must be repository-relative without '..': {relpath}")
    if len(parts.parts) < 4 or tuple(parts.parts[:2]) != ALLOWED_PREFIX:
        raise QssInputError(f"relpath must lie under outputs/world_inputs/<set_id>/: {relpath}")
    set_id = parts.parts[2]
    if not _SET_ID_RE.match(set_id):
        raise QssInputError(f"set_id must match {_SET_ID_RE.pattern}: {set_id!r}")
    return set_id


def _contained(root: Path, relpath: str, set_dir: Path) -> Path:
    """Return the file at ``relpath`` only if it is a real file inside ``set_dir`` (symlinks refused)."""
    target = root / relpath
    if not target.exists():
        raise QssInputError(f"missing file: {relpath}")
    resolved = target.resolve()
    if not resolved.is_relative_to(set_dir.resolve()):
        raise QssInputError(f"{relpath} resolves outside the set directory")
    if target.is_symlink():
        raise QssInputError(f"{relpath} is a symlink; a set holds copies only")
    if not target.is_file() and not target.is_dir():
        raise QssInputError(f"{relpath} is neither a file nor a directory")
    return target


def _copy(src: Path, dst: Path) -> None:
    if not src.is_file():
        raise QssInputError(f"missing source file: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def _abs(root: Path, path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else root / p


# ----------------------------------------------------------------------------- staging


def stage_inputs(
    root: Path,
    *,
    set_id: str,
    ggv: Path,
    track_pack_dir: Path,
    world_run_dir: Path,
    driver_code: str,
    lap_number: int,
    ds_m: float,
    curvature_window_m: float,
) -> Path:
    """Copy one World GGV, track pack and run into ``root/outputs/world_inputs/<set_id>/``, register, validate.

    Refuses an existing set directory. A set that fails validation is removed again, so no partial set remains.
    """
    root = Path(root)
    if not isinstance(set_id, str) or not _SET_ID_RE.match(set_id):
        raise QssInputError(f"set_id must match {_SET_ID_RE.pattern}: {set_id!r}")
    set_dir = _set_dir(root, set_id)
    if set_dir.exists() or set_dir.is_symlink():
        raise QssInputError(f"set {set_id} already exists; registered sets are never overwritten")

    ggv_src = _abs(root, ggv)
    pack_src = _abs(root, track_pack_dir)
    run_src = _abs(root, world_run_dir)
    s = f"{ALLOWED_PREFIX[0]}/{ALLOWED_PREFIX[1]}/{set_id}"

    set_dir.parent.mkdir(parents=True, exist_ok=True)
    set_dir.mkdir()
    try:
        _copy(ggv_src, set_dir / "ggv" / "ggv_capability.json")
        _copy(pack_src / "track_data.json", set_dir / "geometry" / "track_data.json")
        _copy(pack_src / "manifest.json", set_dir / "geometry" / "manifest.json")
        _copy(run_src / "w6_run.json", set_dir / "world_run" / "w6_run.json")
        inputs = (
            sorted((run_src / "inputs").glob("*.json")) if (run_src / "inputs").is_dir() else []
        )
        if not inputs:
            raise QssInputError(f"no run inputs found in {run_src / 'inputs'}")
        for path in inputs:
            _copy(path, set_dir / "world_run" / "inputs" / path.name)
        export_names = [f"export/{name}" for name in _RUN_EXPORT_FILES]
        for rel in export_names:
            _copy(run_src / rel, set_dir / "world_run" / rel)
        trace_rel = f"export/traces/{driver_code}.json"
        _copy(run_src / trace_rel, set_dir / "world_run" / trace_rel)

        pack_manifest = _read_json(set_dir / "geometry" / "manifest.json")
        if not isinstance(pack_manifest, dict) or "id" not in pack_manifest:
            raise QssInputError("track pack manifest has no id")

        files = {}
        for path in sorted((set_dir / "world_run").rglob("*")):
            if (
                path.is_file()
                and path.name != "w6_run.json"
                and path.parent != set_dir / "world_run"
            ):
                rel = path.relative_to(root).as_posix()
                files[rel] = _sha256_file(path)
        registration = {
            "schema": SCHEMA,
            "set_id": set_id,
            "ggv": {
                "relpath": f"{s}/ggv/ggv_capability.json",
                "sha256": _sha256_file(set_dir / "ggv" / "ggv_capability.json"),
            },
            "geometry": {
                "relpath": f"{s}/geometry/track_data.json",
                "sha256": _sha256_file(set_dir / "geometry" / "track_data.json"),
                "pack_manifest_relpath": f"{s}/geometry/manifest.json",
                "pack_manifest_sha256": _sha256_file(set_dir / "geometry" / "manifest.json"),
                "track_id": pack_manifest["id"],
                "source_kind": "world_track_data",
                "processing": {
                    "ds_m": float(ds_m),
                    "curvature_window_m": float(curvature_window_m),
                    "label": "ASSUMED",
                    "source": CURVATURE_SOURCE,
                },
            },
            "world_run": {
                "run_record": {
                    "relpath": f"{s}/world_run/w6_run.json",
                    "sha256": _sha256_file(set_dir / "world_run" / "w6_run.json"),
                },
                "export_dir_relpath": f"{s}/world_run/export",
                "files": files,
                "driver_code": str(driver_code),
                "lap_number": int(lap_number),
            },
        }
        reg_path = set_dir / "qss_inputs.json"
        reg_path.write_text(
            json.dumps(registration, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        validate_registration(root, f"{s}/qss_inputs.json")
    except BaseException:
        shutil.rmtree(set_dir, ignore_errors=True)
        raise
    return reg_path


# ----------------------------------------------------------------------------- validation


def validate_registration(root: Path, relpath: str) -> ValidatedQssInputs:
    """Validate a registered set. Raises ``QssInputError`` on any failed condition; never loosens a check."""
    root = Path(root)
    set_id = _set_id_from_relpath(relpath)
    set_dir = _set_dir(root, set_id)
    if set_dir.is_symlink() or not set_dir.is_dir():
        raise QssInputError(f"set directory is missing or a symlink: {set_dir}")
    reg_path = _contained(root, relpath, set_dir)
    reg_raw = reg_path.read_bytes()
    reg = _read_json(reg_path)
    if not isinstance(reg, dict) or reg.get("schema") != SCHEMA:
        raise QssInputError(f"registration schema must be {SCHEMA}")
    if reg.get("set_id") != set_id:
        raise QssInputError("registration set_id differs from its directory name")

    ggv_rel = _need(reg, "ggv", "relpath", where="")
    ggv_sha = _need(reg, "ggv", "sha256", where="")
    geo_rel = _need(reg, "geometry", "relpath", where="")
    geo_sha = _need(reg, "geometry", "sha256", where="")
    pack_rel = _need(reg, "geometry", "pack_manifest_relpath", where="")
    pack_sha = _need(reg, "geometry", "pack_manifest_sha256", where="")
    track_id = _need(reg, "geometry", "track_id", where="")
    ds_m = float(_need(reg, "geometry", "processing", "ds_m", where=""))
    window_m = float(_need(reg, "geometry", "processing", "curvature_window_m", where=""))
    run_rel = _need(reg, "world_run", "run_record", "relpath", where="")
    run_sha = _need(reg, "world_run", "run_record", "sha256", where="")
    export_rel = _need(reg, "world_run", "export_dir_relpath", where="")
    run_files: dict[str, str] = _need(reg, "world_run", "files", where="")
    driver = str(_need(reg, "world_run", "driver_code", where=""))
    lap_number = int(_need(reg, "world_run", "lap_number", where=""))

    # 1. path containment, then integrity: every referenced file is inside the set and matches its recorded hash
    expected: dict[str, str] = {
        ggv_rel: ggv_sha,
        geo_rel: geo_sha,
        pack_rel: pack_sha,
        run_rel: run_sha,
    }
    expected.update(run_files)
    for rel in expected:
        if _set_id_from_relpath(rel) != set_id:
            raise QssInputError(f"{rel} lies outside the set directory")
    _contained(root, export_rel, set_dir)
    file_hashes: dict[str, str] = {}
    for rel, recorded in sorted(expected.items()):
        _contained(root, rel, set_dir)
        actual = _sha256_file(root / rel)
        if actual != recorded:
            raise QssInputError(f"sha256 mismatch for {rel}: recorded {recorded}, actual {actual}")
        file_hashes[rel] = actual

    ggv_path = root / ggv_rel
    geo_path = root / geo_rel
    pack_path = root / pack_rel
    run_path = root / run_rel
    export_dir = root / export_rel
    run_dir_rel = PurePosixPath(run_rel).parent.as_posix()

    # 2. GGV source
    ggv_doc = _read_json(ggv_path)
    gmanifest = ggv_doc.get("manifest", {}) if isinstance(ggv_doc, dict) else {}
    gprov = gmanifest.get("provenance", {})
    if (
        gmanifest.get("export_kind") != "capability"
        or gprov.get("origin") != "world"
        or gprov.get("label") != "MODELLED"
    ):
        raise QssInputError("GGV must be a World capability export with MODELLED provenance")
    ggv_commit = gmanifest.get("world_commit")
    if not isinstance(ggv_commit, str) or not _HEX40_RE.match(ggv_commit):
        raise QssInputError(f"GGV world_commit must be 40-hex: {ggv_commit!r}")
    try:
        cap = envelope_from_capability(ggv_path, top_knot_policy=TOP_KNOT_POLICY)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise QssInputError(f"GGV envelope refused: {exc}") from exc
    context = ggv_doc.get("context", {})

    # 3. geometry: pack manifest identity and asset hash, then the loaded track
    pack_doc = _read_json(pack_path)
    if pack_doc.get("id") != track_id:
        raise QssInputError(
            f"pack manifest id {pack_doc.get('id')!r} differs from track_id {track_id!r}"
        )
    assets = [
        a
        for a in pack_doc.get("assets", [])
        if isinstance(a, dict) and a.get("path") == "track_data.json"
    ]
    if len(assets) != 1:
        raise QssInputError("pack manifest must list track_data.json exactly once")
    if not _same_hash(assets[0].get("sha256"), geo_sha):
        raise QssInputError(
            "pack manifest asset hash for track_data.json differs from the geometry sha256"
        )
    try:
        track = load_world_track_data(geo_path, ds_m=ds_m, curvature_window_m=window_m)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise QssInputError(f"track geometry refused: {exc}") from exc

    # 4. World run: the existing replay adapter, then identity and source checks
    try:
        replay = build_hpc_lap_replay(export_dir, run_path, driver, lap_number)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise QssInputError(f"World replay refused: {exc}") from exc
    session = replay["session"]
    if session["track_id"] != track_id:
        raise QssInputError(
            f"replay track_id {session['track_id']!r} differs from geometry track_id {track_id!r}"
        )
    export_manifest = _read_json(export_dir / "manifest.json")
    track_cfg = (export_manifest.get("config_hashes") or {}).get("track") or {}
    if track_cfg.get("hash") is None or not _same_hash(track_cfg["hash"], geo_sha):
        raise QssInputError(
            "export manifest track config hash is null or differs from the geometry sha256"
        )
    run_record = _read_json(run_path)
    for name in _RUN_EXPORT_FILES:
        recorded = (run_record.get("export_files") or {}).get(name)
        if recorded != file_hashes[f"{export_rel}/{name}"]:
            raise QssInputError(f"run record checksum does not match {name}")
    for name, recorded in sorted((run_record.get("input_files") or {}).items()):
        rel = f"{run_dir_rel}/inputs/{name}"
        if rel not in file_hashes:
            raise QssInputError(f"run input {name} is not registered in the set")
        if recorded != file_hashes[rel]:
            raise QssInputError(f"run input {name} differs from the run record input_files hash")
    if context.get("car_id") != session["vehicle_id"]:
        raise QssInputError(
            f"GGV car_id {context.get('car_id')!r} differs from replay vehicle_id {session['vehicle_id']!r}"
        )
    if ggv_commit != export_manifest.get("world_commit"):
        raise QssInputError("GGV world_commit differs from the World export world_commit")

    # 5. lap fitness: a flying lap, not a standing start, a pit lap, a neutralised lap, or a race with events
    if lap_number == 1:
        raise QssInputError(
            "lap 1 is a standing start, not a flying lap; register a flying lap instead"
        )
    frames = replay["frames"]
    if frames[0]["speed_mps"] < LAP_SPEED_MIN_MPS:
        raise QssInputError(
            f"lap fitness: first frame speed {frames[0]['speed_mps']:.2f} m/s is below {LAP_SPEED_MIN_MPS} m/s"
        )
    if frames[0]["distance_m"] < 0:
        raise QssInputError(
            f"lap fitness: first distance_m {frames[0]['distance_m']:.2f} is below 0"
        )
    events = _read_json(root / f"{run_dir_rel}/inputs/race_events.json").get("events") or []
    if events:
        raise QssInputError(f"lap fitness: the run's race events list {len(events)} event(s)")
    laps = _read_json(export_dir / "laps.json")
    lap_row = next(
        (
            row
            for row in laps
            if row.get("driver_id") == driver
            and row.get("lap_number") == lap_number
            and row.get("race_id") == export_manifest.get("race_id")
        ),
        None,
    )
    if lap_row is None:
        raise QssInputError("lap fitness: no laps.json row for this driver and lap")
    if lap_row.get("pit_in") or lap_row.get("pit_out"):
        raise QssInputError("lap fitness: the registered lap is a pit-in or pit-out lap")
    if lap_row.get("track_state") != "green":
        raise QssInputError(f"lap fitness: track_state {lap_row.get('track_state')!r} is not green")

    # 6. operating conditions and geometry curvature against the envelope's lowest speed
    if context.get("dry") is not True:
        raise QssInputError(
            "GGV context dry is not true; wet or unknown conditions are unsupported"
        )
    envelope = cap.envelope
    v_min = float(envelope.speed_mps[0])
    kappa_max = envelope.lateral_limit(v_min) / v_min**2
    kappa = np.asarray(track.corridor.curvature_inv_m, dtype=float)
    ds = np.asarray(track.corridor.ds_m, dtype=float)
    distances = np.concatenate([[0.0], np.cumsum(ds)[:-1]])
    too_tight = np.flatnonzero(np.abs(kappa) > kappa_max)
    if too_tight.size:
        i = int(too_tight[0])
        radius = 1.0 / abs(kappa[i]) if kappa[i] != 0 else float("inf")
        raise QssInputError(
            f"geometry node at {distances[i]:.1f} m has radius {radius:.1f} m, which needs less speed than the "
            f"envelope's lowest knot {v_min:.1f} m/s allows (minimum radius {1.0 / kappa_max:.1f} m)"
        )

    # 7. recorded, not refused: compatibility of the two operating contexts
    compatibility = _compatibility(
        ggv_doc=ggv_doc,
        export_manifest=export_manifest,
        lap_row=lap_row,
        replay=replay,
        driver=driver,
        run_dir_path=root / run_dir_rel,
        envelope=envelope,
        track_id=track_id,
    )
    limitations = _limitations(compatibility, ds_m=ds_m, window_m=window_m)

    return ValidatedQssInputs(
        registration=reg,
        registration_sha256=_sha256_bytes(reg_raw),
        ggv=ggv_doc,
        ggv_sha256=ggv_sha,
        track=track,
        geometry_sha256=geo_sha,
        track_id=track_id,
        replay=replay,
        file_hashes=file_hashes,
        compatibility=compatibility,
        limitations=limitations,
    )


def _item(ggv: Any, world: Any, status: str) -> dict[str, Any]:
    assert status in _STATUSES
    return {"ggv": ggv, "world": world, "status": status}


def _compatibility(
    *, ggv_doc, export_manifest, lap_row, replay, driver, run_dir_path, envelope, track_id
):
    context = ggv_doc.get("context", {})
    gcfg = ((ggv_doc.get("manifest", {}).get("config_hashes") or {}).get("car") or {}).get("hash")
    wcfg = ((export_manifest.get("config_hashes") or {}).get("car") or {}).get("hash")
    world_top = max(frame["speed_mps"] for frame in replay["frames"])
    ggv_top = envelope.max_speed_mps
    compat: dict[str, dict[str, Any]] = {}
    compat["track_id"] = _item(
        context.get("track_id"),
        replay["session"]["track_id"],
        "matched"
        if context.get("track_id") == replay["session"]["track_id"]
        else "recorded_difference",
    )
    compat["compound"] = _item(
        context.get("compound_id"),
        lap_row.get("compound_id"),
        "matched"
        if context.get("compound_id") == lap_row.get("compound_id")
        else "recorded_difference",
    )
    world_fuel = lap_row.get("fuel_mass_kg")
    if world_fuel is None:
        compat["fuel_mass_kg"] = _item(context.get("fuel_mass_kg"), None, "unavailable")
    else:
        compat["fuel_mass_kg"] = _item(
            context.get("fuel_mass_kg"),
            world_fuel,
            "matched"
            if float(context.get("fuel_mass_kg", -1)) == float(world_fuel)
            else "recorded_difference",
        )
    if gcfg is None or wcfg is None:
        car_status = "unavailable"
    else:
        car_status = "matched" if _same_hash(gcfg, wcfg) else "recorded_difference"
    compat["car_config_hash"] = _item(gcfg, wcfg, car_status)
    pace = None
    field_path = run_dir_path / "inputs" / "field.json"
    if field_path.is_file():
        for entry in _read_json(field_path).get("drivers", []):
            if entry.get("code") == driver:
                pace = entry.get("pace")
    # The GGV is a steady-state limit sweep with driver aids, not a driver at pace 1.0: never "matched".
    compat["driver_pace"] = _item(
        "limit sweep (steady-state, driver aids)",
        pace,
        "unavailable" if pace is None else "recorded_difference",
    )
    compat["top_speed_mps"] = _item(
        round(ggv_top, 3),
        round(world_top, 3),
        "matched" if abs(ggv_top - world_top) <= 0.05 else "recorded_difference",
    )
    return compat


def _limitations(compat: dict[str, dict[str, Any]], *, ds_m: float, window_m: float) -> list[str]:
    notes = {
        "track_id": "the GGV was swept on a simulated flat pad; the World run is on a circuit",
        "compound": "compound differs between the GGV context and the World lap",
        "fuel_mass_kg": "the GGV context fuel differs from the World lap-start fuel (or is unavailable)",
        "car_config_hash": "car identity is checked by car id and World commit; the World export has no car config hash",
        "driver_pace": "the GGV is a steady-state limit sweep with driver aids; the World driver pace is an ASSUMED setting",
        "top_speed_mps": "the envelope stops at its last swept knot; the World lap reaches a higher speed, not clamped",
    }
    out = []
    for key, item in compat.items():
        if item["status"] != "matched":
            out.append(
                f"{key} {item['status']}: GGV {item['ggv']!r}, World {item['world']!r}; {notes[key]}"
            )
    out.append(
        f"geometry processing is ASSUMED: {ds_m} m spacing and a {window_m} m curvature window (curvature smoothing)"
    )
    out.append(
        "World and QSS outputs are MODELLED; this is a model-to-model comparison, not validation against measured "
        "telemetry."
    )
    return out


def track_line_input(v: ValidatedQssInputs) -> dict[str, Any]:
    corridor = v.track.corridor
    return {
        "unit": "ds_m, curvature_inv_m; SI",
        "value": {
            "ds_m": [float(x) for x in np.asarray(corridor.ds_m, dtype=float)],
            "curvature_inv_m": [
                float(x) for x in np.asarray(corridor.curvature_inv_m, dtype=float)
            ],
            "name": v.track_id,
        },
        "provenance": {
            "evidence_class": ["MODELLED", "ASSUMED"],
            "source": v.registration["geometry"]["relpath"],
            "caveat": (
                "World track-pack geometry (TUMFTM-derived, approximate) with ASSUMED curvature smoothing; "
                "not surveyed geometry."
            ),
        },
    }


# ----------------------------------------------------------------------------- CLI


def _summary(v: ValidatedQssInputs, relpath: str) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "relpath": relpath,
        "set_id": v.registration["set_id"],
        "registration_sha256": v.registration_sha256,
        "ggv_sha256": v.ggv_sha256,
        "geometry_sha256": v.geometry_sha256,
        "track_id": v.track_id,
        "replay_id": v.replay["replay_id"],
        "compatibility": v.compatibility,
        "limitations": v.limitations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m parc.world.qss_inputs", description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=REPO_ROOT, help="repository root (default: this checkout)"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    st = sub.add_parser("stage", help="copy and register one World GGV, track pack and run")
    st.add_argument("--set-id", required=True)
    st.add_argument("--ggv", type=Path, required=True)
    st.add_argument("--track-pack", type=Path, required=True)
    st.add_argument("--world-run-dir", type=Path, required=True)
    st.add_argument("--driver", required=True)
    st.add_argument("--lap", type=int, required=True)
    st.add_argument("--ds-m", type=float, required=True)
    st.add_argument("--curvature-window-m", type=float, required=True)
    va = sub.add_parser("validate", help="validate a registration and print a JSON summary")
    va.add_argument("--relpath", required=True)
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.command == "stage":
            reg = stage_inputs(
                root,
                set_id=args.set_id,
                ggv=args.ggv,
                track_pack_dir=args.track_pack,
                world_run_dir=args.world_run_dir,
                driver_code=args.driver,
                lap_number=args.lap,
                ds_m=args.ds_m,
                curvature_window_m=args.curvature_window_m,
            )
            print(f"Registered {reg.relative_to(root).as_posix()}")
            return 0
        v = validate_registration(root, args.relpath)
        print(json.dumps(_summary(v, args.relpath), indent=2, sort_keys=True))
        return 0
    except QssInputError as exc:
        print(f"QssInputError: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
