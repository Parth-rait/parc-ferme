import hashlib
import json
from pathlib import Path

import pytest

from parc.world.hpc_replay import build_hpc_lap_replay


def digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def write_world_export(root: Path, speeds: tuple[float, float] = (50.0, 50.0)) -> tuple[Path, Path, Path]:
    export = root / "export"
    traces = export / "traces"
    traces.mkdir(parents=True)
    columns = [
        "race_id", "driver_id", "sample_index", "elapsed_time_s", "lap_number", "distance_m",
        "cumulative_distance_m", "speed_mps", "x_m", "y_m", "z_m", "yaw_rad", "roll_rad",
        "pitch_rad", "longitudinal_accel_mps2", "lateral_accel_mps2", "vertical_accel_mps2",
        "throttle_fraction", "brake_fraction", "steering_input", "gear", "engine_rpm",
    ]
    rows = []
    for i, (elapsed, yaw, roll, pitch) in enumerate(
        ((1.0, 0.0, 0.0, 0.0), (3.0, 1.5707963267948966, 0.02, 0.03))
    ):
        row = ["race-test", "TST", i, elapsed, 1, i * 100.0, i * 100.0, speeds[i],
               10.0 + i, 2.0, 30.0 + i, yaw, roll, pitch, 0.0, 0.0, 0.0,
               0.8, 0.1, 0.05, 7, 9000.0]
        rows.append(row)
    trace_path = traces / "TST.json"
    trace_path.write_text(json.dumps(rows), encoding="utf-8")
    laps_path = export / "laps.json"
    laps_path.write_text(json.dumps([{
        "race_id": "race-test", "driver_id": "TST", "lap_number": 1, "lap_time_s": 2.0,
    }]), encoding="utf-8")
    manifest_path = export / "manifest.json"
    manifest = {
        "export_kind": "replay",
        "provenance": {"origin": "world", "label": "MODELLED", "caveat": "World simulation output."},
        "world_commit": "70b4bf7fb42e410c91782687f49af1bb3ae0161b",
        "track_id": "catalunya",
        "race_id": "race-test",
        "seed": 9001,
        "trace_sample_interval_s": 2.0,
        "tables": {"traces": {"availability": {"status": "available"}}},
        "replay": {
            "trace": {"format": "arrays", "columns_order": columns},
            "files": [{"path": "traces/TST.json", "sha256": digest(trace_path)}],
        },
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    run_path = root / "w6_run.json"
    run_path.write_text(json.dumps({
        "run_id": "w6-test-run", "origin": "world", "status": "finished", "exit_code": 0,
        "circuit": "catalunya", "argv": ["node", "race-export.ts", "--car", "f12026-car"],
        "export_manifest": {"world_commit": manifest["world_commit"]},
        "export_files": {"manifest.json": digest(manifest_path), "laps.json": digest(laps_path)},
    }), encoding="utf-8")
    return export, run_path, trace_path


def test_world_hpc_lap_maps_source_pose_and_available_channels(tmp_path: Path) -> None:
    export, run, _ = write_world_export(tmp_path)

    replay = build_hpc_lap_replay(export, run, "TST", 1)

    assert replay["schema"] == "parc.world.hpc_replay/1"
    assert replay["session"]["evidence_class"] == "MODELLED"
    assert replay["session"]["source_run_id"] == "w6-test-run"
    assert replay["frames"][0]["position_m"] == [10.0, 2.0, 30.0]
    assert replay["frames"][1]["quaternion_xyzw"] == pytest.approx(
        [-0.003535519174559878, 0.7070979423701969, 0.017675828163297987, 0.7068858218260864]
    )
    assert replay["frames"][1]["speed_mps"] == 50.0
    assert "engine_rpm" in replay["session"]["available_channels"]


def test_world_hpc_replay_rejects_checksum_mismatch(tmp_path: Path) -> None:
    export, run, trace = write_world_export(tmp_path)
    trace.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="checksum"):
        build_hpc_lap_replay(export, run, "TST", 1)


def test_world_hpc_replay_rejects_failed_or_non_world_runs(tmp_path: Path) -> None:
    export, run, _ = write_world_export(tmp_path)
    record = json.loads(run.read_text(encoding="utf-8"))
    record["status"] = "in_progress"
    run.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(ValueError, match="successful completed World run"):
        build_hpc_lap_replay(export, run, "TST", 1)


def test_world_hpc_lap_clamps_only_tiny_negative_speed_noise(tmp_path: Path) -> None:
    export, run, _ = write_world_export(tmp_path, speeds=(-0.0035, 50.0))

    replay = build_hpc_lap_replay(export, run, "TST", 1)

    assert replay["frames"][0]["speed_mps"] == 0.0
    assert any("negative speed noise" in item.lower() for item in replay["session"]["limitations"])


def test_world_hpc_lap_rejects_meaningful_reverse_speed(tmp_path: Path) -> None:
    export, run, _ = write_world_export(tmp_path, speeds=(-1.0, 50.0))

    with pytest.raises(ValueError, match="meaningful negative speed"):
        build_hpc_lap_replay(export, run, "TST", 1)
