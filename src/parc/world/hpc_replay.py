"""Validate a World HPC race export and prepare one lap for in-game replay.

The replay bundle is a derived, local runtime artifact. The large source export stays
under ignored ``outputs/`` and is never substituted with synthetic coordinates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _expected_file_hash(manifest: dict[str, Any], relpath: str) -> str:
    entry = next(
        (
            item
            for item in manifest.get("replay", {}).get("files", [])
            if item.get("path") == relpath
        ),
        None,
    )
    if entry is None or not isinstance(entry.get("sha256"), str):
        raise ValueError(f"World manifest does not register {relpath}")
    return entry["sha256"]


def _world_quaternion(yaw: float, pitch: float, roll: float) -> tuple[float, float, float, float]:
    # Export convention: yaw about world +Y, positive pitch nose-up, positive roll right-side-down.
    # Compose world yaw, local nose-up pitch (-X), then body roll (+Z).
    qy = (0.0, math.sin(yaw / 2), 0.0, math.cos(yaw / 2))
    qx = (-math.sin(pitch / 2), 0.0, 0.0, math.cos(pitch / 2))
    qz = (0.0, 0.0, math.sin(roll / 2), math.cos(roll / 2))

    def multiply(a: tuple[float, float, float, float], b: tuple[float, float, float, float]):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return (
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        )

    return multiply(multiply(qy, qx), qz)


def build_hpc_lap_replay(
    export_dir: Path,
    run_record_path: Path,
    driver_code: str,
    lap_number: int,
) -> dict[str, Any]:
    """Validate source hashes/contracts and map one genuine World lap to replay frames."""
    manifest_path = export_dir / "manifest.json"
    laps_path = export_dir / "laps.json"
    trace_path = export_dir / "traces" / f"{driver_code}.json"
    manifest = _read_json(manifest_path)
    run = _read_json(run_record_path)

    if run.get("origin") != "world" or run.get("status") != "finished" or run.get("exit_code") != 0:
        raise ValueError("World HPC run record is not a successful completed World run")
    if manifest.get("export_kind") != "replay":
        raise ValueError("World export is not declared replay-capable")
    provenance = manifest.get("provenance", {})
    if provenance.get("origin") != "world" or provenance.get("label") != "MODELLED":
        raise ValueError("World replay source must carry World/MODELLED provenance")
    if manifest.get("world_commit") != run.get("export_manifest", {}).get("world_commit"):
        raise ValueError("World source commit differs between export and run record")
    if run.get("circuit") != manifest.get("track_id"):
        raise ValueError("World track id differs between export and run record")
    export_files = run.get("export_files", {})
    for name, path in (("manifest.json", manifest_path), ("laps.json", laps_path)):
        if export_files.get(name) != _sha256(path):
            raise ValueError(f"World run record checksum does not match {name}")
    trace_relpath = f"traces/{driver_code}.json"
    trace_hash = _expected_file_hash(manifest, trace_relpath)
    if trace_hash != _sha256(trace_path):
        raise ValueError("World manifest checksum does not match the requested trace")

    if (
        manifest.get("tables", {}).get("traces", {}).get("availability", {}).get("status")
        != "available"
    ):
        raise ValueError("World export does not provide replay traces")
    trace_contract = manifest.get("replay", {}).get("trace", {})
    columns = trace_contract.get("columns_order")
    if not isinstance(columns, list) or not columns or trace_contract.get("format") != "arrays":
        raise ValueError("World replay trace column contract is missing or unsupported")
    col = {name: index for index, name in enumerate(columns)}
    required = (
        "race_id",
        "driver_id",
        "sample_index",
        "elapsed_time_s",
        "lap_number",
        "distance_m",
        "speed_mps",
        "x_m",
        "y_m",
        "z_m",
        "yaw_rad",
        "roll_rad",
        "pitch_rad",
        "throttle_fraction",
        "brake_fraction",
        "steering_input",
        "gear",
        "engine_rpm",
    )
    if any(name not in col for name in required):
        raise ValueError("World replay trace omits one or more required position/control channels")

    rows = _read_json(trace_path)
    selected = [
        row
        for row in rows
        if len(row) >= len(columns)
        and row[col["driver_id"]] == driver_code
        and row[col["lap_number"]] == lap_number
    ]
    if len(selected) < 2:
        raise ValueError("World replay trace has fewer than two samples for this driver/lap")
    if any(row[col["race_id"]] != manifest.get("race_id") for row in selected):
        raise ValueError("World trace rows belong to another race")
    if any(
        selected[i][col["sample_index"]] >= selected[i + 1][col["sample_index"]]
        for i in range(len(selected) - 1)
    ):
        raise ValueError("World trace sample indices are not strictly increasing")
    times = [float(row[col["elapsed_time_s"]]) for row in selected]
    if any(not math.isfinite(value) for value in times) or any(
        times[i] >= times[i + 1] for i in range(len(times) - 1)
    ):
        raise ValueError("World trace timestamps are not finite and strictly increasing")

    lap = next(
        (
            item
            for item in _read_json(laps_path)
            if item.get("driver_id") == driver_code
            and item.get("lap_number") == lap_number
            and item.get("race_id") == manifest.get("race_id")
        ),
        None,
    )
    if lap is None or not isinstance(lap.get("lap_time_s"), (int, float)):
        raise ValueError("World lap timing record is missing")
    lap_time_s = float(lap["lap_time_s"])
    if abs((times[-1] - times[0]) - lap_time_s) > max(
        1.0, 2 * float(manifest["trace_sample_interval_s"])
    ):
        raise ValueError("World trace does not span the recorded lap time")

    frames = []
    for row, time_s in zip(selected, times, strict=True):
        vals = {
            name: row[col[name]]
            for name in required
            if name not in ("race_id", "driver_id", "sample_index", "lap_number")
        }
        if any(
            not isinstance(value, (int, float)) or not math.isfinite(value)
            for value in vals.values()
        ):
            raise ValueError("World trace has missing or non-finite required replay values")
        speed_mps = float(vals["speed_mps"])
        if speed_mps < -0.01:
            raise ValueError(
                "World trace contains meaningful negative speed; this replay adapter requires nonnegative speed"
            )
        qx, qy, qz, qw = _world_quaternion(
            float(vals["yaw_rad"]), float(vals["pitch_rad"]), float(vals["roll_rad"])
        )
        frames.append(
            {
                "t_s": round(time_s - times[0], 6),
                "distance_m": float(vals["distance_m"]),
                "position_m": [float(vals["x_m"]), float(vals["y_m"]), float(vals["z_m"])],
                "quaternion_xyzw": [qx, qy, qz, qw],
                # World can emit a few millimetres-per-second of signed numerical noise at a stop.
                "speed_mps": max(0.0, speed_mps),
                "throttle_fraction": float(vals["throttle_fraction"]),
                "brake_fraction": float(vals["brake_fraction"]),
                "steering_input": float(vals["steering_input"]),
                "gear": int(vals["gear"]),
                "engine_rpm": float(vals["engine_rpm"]),
            }
        )

    source_run_id = run.get("run_id")
    if not isinstance(source_run_id, str) or not source_run_id:
        source_run_id = run_record_path.parent.name
    return {
        "schema": "parc.world.hpc_replay/1",
        "replay_id": f"{source_run_id}-{driver_code}-lap-{lap_number}",
        "session": {
            "source_run_id": source_run_id,
            "race_id": manifest["race_id"],
            "track_id": manifest["track_id"],
            "vehicle_id": run.get("argv", [])[run.get("argv", []).index("--car") + 1]
            if "--car" in run.get("argv", [])
            else "f12026-car",
            "driver_code": driver_code,
            "lap_number": lap_number,
            "lap_time_s": lap_time_s,
            "sample_interval_s": float(manifest["trace_sample_interval_s"]),
            "source": "World W6 HPC simulation replay",
            "evidence_class": "MODELLED",
            "provenance_caveat": provenance["caveat"],
            "world_commit": manifest["world_commit"],
            "seed": manifest.get("seed"),
            "source_sha256": {
                "manifest.json": _sha256(manifest_path),
                "laps.json": _sha256(laps_path),
                trace_relpath: trace_hash,
            },
            "available_channels": [
                "position_m",
                "yaw_rad",
                "distance_m",
                "speed_mps",
                "throttle_fraction",
                "brake_fraction",
                "steering_input",
                "gear",
                "engine_rpm",
            ],
            "limitations": [
                "World simulation output is MODELLED, not measured race telemetry.",
                "Trace sampling is 10 Hz; the game interpolates positions between recorded samples.",
                "Negative speed noise smaller than 0.01 m/s is clamped to zero; larger reverse-speed traces are rejected.",
                "Only channels listed in available_channels are shown as source telemetry.",
            ],
        },
        "frames": frames,
    }


def export_hpc_lap_replay(
    export_dir: Path,
    run_record_path: Path,
    driver_code: str,
    lap_number: int,
    out_dir: Path,
) -> Path:
    replay = build_hpc_lap_replay(export_dir, run_record_path, driver_code, lap_number)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_id = replay["replay_id"]
    if any(
        char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
        for char in safe_id
    ):
        raise ValueError("replay id contains unsafe filename characters")
    bundle_path = out_dir / f"{safe_id}.json"
    bundle_path.write_text(json.dumps(replay, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    entry = {
        "replay_id": safe_id,
        "bundle_file": bundle_path.name,
        "bundle_sha256": _sha256(bundle_path),
        "session": replay["session"],
    }
    catalog_path = out_dir / "catalog.json"
    catalog = (
        _read_json(catalog_path)
        if catalog_path.exists()
        else {"schema": "parc.world.hpc_replay_catalog/1", "runs": []}
    )
    runs = [item for item in catalog.get("runs", []) if item.get("replay_id") != safe_id]
    runs.append(entry)
    catalog["runs"] = runs
    catalog_path.write_text(json.dumps(catalog, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return bundle_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-dir", type=Path, required=True)
    parser.add_argument("--run-record", type=Path, required=True)
    parser.add_argument("--driver", required=True)
    parser.add_argument("--lap", type=int, required=True)
    parser.add_argument("--out-dir", type=Path, default=Path("outputs/world_replays"))
    args = parser.parse_args()
    out = export_hpc_lap_replay(
        args.export_dir, args.run_record, args.driver, args.lap, args.out_dir
    )
    print(f"Verified World HPC replay bundle: {out}")


if __name__ == "__main__":
    main()
