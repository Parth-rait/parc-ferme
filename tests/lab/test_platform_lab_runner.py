import hashlib
import json
import math
import platform
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import numpy
import pytest


def test_platform_lab_runner_writes_isolated_synthetic_result(tmp_path):
    output = tmp_path / "run"
    result = subprocess.run(
        [sys.executable, "scripts/platform_lab_runner.py", "--out-dir", str(output)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads((output / "synthetic_demo_result.json").read_text())
    assert any("synthetic test fixtures" in note for note in payload["notes"])


def test_platform_lab_runner_refuses_to_overwrite_output_directory(tmp_path):
    output = tmp_path / "run"
    output.mkdir()
    result = subprocess.run(
        [sys.executable, "scripts/platform_lab_runner.py", "--out-dir", str(output)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0


def test_platform_lab_runner_executes_registered_world_ggv_to_qss_graph(tmp_path):
    output = tmp_path / "run"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/platform_lab_runner.py",
            "--program",
            "world_ggv_to_qss",
            "--top-knot-policy",
            "cap_at_last_valid",
            "--integrator",
            "implicit_trapezoid",
            "--out-dir",
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads((output / "lab_graph_result.json").read_text())
    assert payload["graph_id"] == "world_ggv_to_qss"
    assert payload["graph_version"] == "1"
    assert payload["outputs"]["lap_time_s"] > 0
    assert payload["inputs"]["world_ggv"]["sha256"].startswith("sha256:")
    assert payload["provenance"]["lap"]["evidence_class"] == [
        "MODELLED",
        "ASSUMED",
        "SYNTHETIC",
    ]


def test_platform_lab_runner_accepts_a_registered_world_hpc_ggv_path():
    root = Path(__file__).resolve().parents[2]
    relpath = Path("outputs/world_inputs") / f"runner-test-{tmp_path_id()}" / "ggv_capability.json"
    source = root / relpath
    source.parent.mkdir(parents=True)
    try:
        shutil.copyfile(
            root / "contracts/lab/v1/fixtures/world_ggv_capability_v1.json",
            source,
        )
        output = source.parent / "run"
        result = subprocess.run(
            [
                sys.executable,
                "scripts/platform_lab_runner.py",
                "--program",
                "world_ggv_to_qss",
                "--top-knot-policy",
                "cap_at_last_valid",
                "--integrator",
                "implicit_trapezoid",
                "--world-ggv-relpath",
                relpath.as_posix(),
                "--out-dir",
                str(output),
            ],
            check=False,
            capture_output=True,
            text=True,
            cwd=root,
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads((output / "lab_graph_result.json").read_text())
        assert payload["inputs"]["world_ggv"]["relpath"] == relpath.as_posix()
        assert payload["inputs"]["world_ggv"]["sha256"].startswith("sha256:")
        assert "outputs/world_inputs/" in payload["notes"][0]
    finally:
        shutil.rmtree(source.parent, ignore_errors=True)


def tmp_path_id():
    import uuid

    return uuid.uuid4().hex


# ----------------------------------------------------------------------------- world_qss_vs_replay

REPO = Path(__file__).resolve().parents[2]
RUNNER = "scripts/platform_lab_runner.py"
QSS_RADIUS_M = 80.0
QSS_LAP_SAMPLES = 126
QSS_DT_S = 0.1
QSS_COLUMNS = [
    "race_id",
    "driver_id",
    "sample_index",
    "elapsed_time_s",
    "lap_number",
    "distance_m",
    "cumulative_distance_m",
    "speed_mps",
    "x_m",
    "y_m",
    "z_m",
    "yaw_rad",
    "roll_rad",
    "pitch_rad",
    "longitudinal_accel_mps2",
    "lateral_accel_mps2",
    "vertical_accel_mps2",
    "throttle_fraction",
    "brake_fraction",
    "steering_input",
    "gear",
    "engine_rpm",
]


def _digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, doc) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return path


def _full_lap_source(src: Path) -> None:
    """A synthetic World source whose single replay lap covers the whole circle (so the lap lengths agree).

    Written independently of the code under test; the GGV is the contract fixture, which is already a dry,
    f12026-car, MODELLED World capability with the same world_commit as the export written here.
    """
    radius = QSS_RADIUS_M
    circumference = 2.0 * math.pi * radius
    step = circumference / QSS_LAP_SAMPLES
    samples = [
        {
            "p": [
                radius * math.cos(2 * math.pi * k / 64),
                0.0,
                radius * math.sin(2 * math.pi * k / 64),
            ],
            "w": 12.0,
        }
        for k in range(64)
    ]
    track_path = _write_json(
        src / "pack" / "track_data.json",
        {"metadata": {"shortName": "synthetic_circle"}, "samples": samples},
    )
    _write_json(
        src / "pack" / "manifest.json",
        {
            "id": "synthetic_circle",
            "assets": [
                {
                    "path": "track_data.json",
                    "sha256": _digest(track_path).split(":", 1)[1],
                    "status": "GENERATED",
                }
            ],
        },
    )
    ggv = REPO / "contracts/lab/v1/fixtures/world_ggv_capability_v1.json"
    (src / "ggv").mkdir(parents=True)
    shutil.copyfile(ggv, src / "ggv" / "ggv_capability.json")

    run = src / "run"
    export = run / "export"
    rows = []
    for i in range(QSS_LAP_SAMPLES):
        theta = 2.0 * math.pi * i / QSS_LAP_SAMPLES
        rows.append(
            [
                "race-test",
                "REF",
                i,
                round(i * QSS_DT_S, 6),
                2,
                i * step,
                i * step,
                40.0,
                radius * math.cos(theta),
                0.0,
                radius * math.sin(theta),
                theta,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                0.8,
                0.0,
                0.0,
                7,
                9000.0,
            ]
        )
    trace_path = _write_json(export / "traces" / "REF.json", rows)
    laps_path = _write_json(
        export / "laps.json",
        [
            {
                "race_id": "race-test",
                "driver_id": "REF",
                "lap_number": 1,
                "lap_time_s": 12.5,
                "compound_id": "soft",
                "fuel_mass_kg": 84.0,
                "pit_in": False,
                "pit_out": False,
                "track_state": "green",
            },
            {
                "race_id": "race-test",
                "driver_id": "REF",
                "lap_number": 2,
                "lap_time_s": (QSS_LAP_SAMPLES - 1) * QSS_DT_S,
                "compound_id": "soft",
                "fuel_mass_kg": 82.7,
                "pit_in": False,
                "pit_out": False,
                "track_state": "green",
            },
        ],
    )
    race_path = _write_json(
        export / "race.json",
        {
            "schema_version": "1.0",
            "world_commit": "70b4bf7fb42e410c91782687f49af1bb3ae0161b",
            "cars": [],
            "final_order": [],
            "inputs": {},
        },
    )
    manifest_path = _write_json(
        export / "manifest.json",
        {
            "export_kind": "replay",
            "provenance": {
                "origin": "world",
                "label": "MODELLED",
                "caveat": "World simulation output.",
            },
            "world_commit": "70b4bf7fb42e410c91782687f49af1bb3ae0161b",
            "track_id": "synthetic_circle",
            "race_id": "race-test",
            "seed": 1,
            "trace_sample_interval_s": QSS_DT_S,
            "config_hashes": {
                "track": {
                    "hash": _digest(track_path),
                    "availability": {"status": "available", "reason": None},
                },
                "car": {"hash": None},
            },
            "tables": {"traces": {"availability": {"status": "available"}}},
            "replay": {
                "trace": {"format": "arrays", "columns_order": QSS_COLUMNS},
                "files": [{"path": "traces/REF.json", "sha256": _digest(trace_path)}],
            },
        },
    )
    inputs = run / "inputs"
    input_files = {}
    for name, doc in {
        "field.json": {
            "schema": "parc.world-field-json/1",
            "drivers": [{"code": "REF", "pace": 1.0, "name": "Reference Driver"}],
        },
        "pit_plan.json": {"schema": "parc.pit-plan/1", "stops": []},
        "race_events.json": {"schema": "parc.race-events/1", "events": []},
        "run_request.json": {"schema": "parc.run-request/1"},
    }.items():
        input_files[name] = _digest(_write_json(inputs / name, doc))
    _write_json(
        run / "w6_run.json",
        {
            "run_id": "w6-synthetic-lap",
            "origin": "world",
            "status": "finished",
            "exit_code": 0,
            "circuit": "synthetic_circle",
            "argv": [
                "node",
                "race-export.ts",
                "--track",
                "synthetic_circle",
                "--car",
                "f12026-car",
            ],
            "export_manifest": {"world_commit": "70b4bf7fb42e410c91782687f49af1bb3ae0161b"},
            "export_files": {
                "manifest.json": _digest(manifest_path),
                "laps.json": _digest(laps_path),
                "race.json": _digest(race_path),
            },
            "input_files": input_files,
        },
    )


def _stage_runner_set(tmp_path: Path) -> tuple[str, Path]:
    """Stage a registered set under the repository's ignored outputs/world_inputs, returning (relpath, set dir)."""
    from parc.world.qss_inputs import stage_inputs

    set_id = f"_runner_test_{uuid.uuid4().hex}"
    _full_lap_source(tmp_path / "src")
    set_dir = REPO / "outputs" / "world_inputs" / set_id
    stage_inputs(
        REPO,
        set_id=set_id,
        ggv=tmp_path / "src" / "ggv" / "ggv_capability.json",
        track_pack_dir=tmp_path / "src" / "pack",
        world_run_dir=tmp_path / "src" / "run",
        driver_code="REF",
        lap_number=2,
        ds_m=5.0,
        curvature_window_m=60.0,
    )
    return f"outputs/world_inputs/{set_id}/qss_inputs.json", set_dir


def _run_qss(relpath: str | None, out_dir: Path) -> subprocess.CompletedProcess:
    args = [
        sys.executable,
        RUNNER,
        "--program",
        "world_qss_vs_replay",
        "--top-knot-policy",
        "cap_at_last_valid",
        "--integrator",
        "implicit_trapezoid",
        "--out-dir",
        str(out_dir),
    ]
    if relpath is not None:
        args += ["--qss-inputs-relpath", relpath]
    return subprocess.run(args, check=False, capture_output=True, text=True, cwd=REPO)


def test_world_qss_vs_replay_has_no_synthetic_fallback(tmp_path):
    out = tmp_path / "run"
    result = _run_qss(None, out)
    assert result.returncode != 0
    assert "qss-inputs-relpath" in result.stderr
    assert not out.exists()


@pytest.mark.parametrize(
    "relpath",
    [
        "contracts/lab/v1/fixtures/world_ggv_capability_v1.json",
        "outputs/world_inputs/set/../../../etc/qss_inputs.json",
        "/etc/outputs/world_inputs/set/qss_inputs.json",
        "outputs/world_inputs/set/other.json",
    ],
)
def test_world_qss_vs_replay_refuses_paths_outside_the_registration(tmp_path, relpath):
    result = _run_qss(relpath, tmp_path / "run")
    assert result.returncode != 0
    assert "qss_inputs.json" in result.stderr or "outputs/world_inputs" in result.stderr


def test_registered_world_qss_vs_replay_writes_deterministic_comparison(tmp_path):
    relpath, set_dir = _stage_runner_set(tmp_path)
    try:
        first = tmp_path / "first"
        second = tmp_path / "second"
        for out in (first, second):
            result = _run_qss(relpath, out)
            assert result.returncode == 0, result.stderr
        bytes_first = (first / "qss_world_comparison.json").read_bytes()
        assert bytes_first == (second / "qss_world_comparison.json").read_bytes()

        payload = json.loads(bytes_first)
        assert payload["schema"] == "parc.lab.qss_world_comparison/1"
        assert payload["graph_id"] == "world_ggv_qss_vs_world_replay"
        assert payload["graph_version"] == "1"
        assert payload["verdict"] == "NOT_REVIEWED"
        assert payload["outputs"]["qss"]["lap_time_s"] > 0
        comparison = payload["outputs"]["comparison"]
        assert comparison["n_dropped"] == 0
        assert comparison["verdict"] == "NOT_REVIEWED"
        assert set(payload["configuration"]) >= {
            "graph_catalog",
            "qss_registration",
            "qss_ggv",
            "qss_geometry",
        }
        assert payload["parameters"]["ds_m"] == 5.0
        assert payload["parameters"]["curvature_window_m"] == 60.0
        assert "MEASURED" not in json.dumps(payload["provenance"])
        assert payload["provenance"]["evidence_class"] == ["MODELLED", "ASSUMED"]
        assert "outputs/world_inputs" in payload["inputs"]["qss_registration"]["relpath"]
        assert str(tmp_path) not in bytes_first.decode()
    finally:
        shutil.rmtree(set_dir, ignore_errors=True)


def test_tampered_registered_file_stops_the_world_qss_run(tmp_path):
    relpath, set_dir = _stage_runner_set(tmp_path)
    try:
        trace = set_dir / "world_run" / "export" / "traces" / "REF.json"
        trace.write_text("[]", encoding="utf-8")
        result = _run_qss(relpath, tmp_path / "run")
        assert result.returncode != 0
        assert not (tmp_path / "run" / "qss_world_comparison.json").exists()
    finally:
        shutil.rmtree(set_dir, ignore_errors=True)


def test_world_qss_comparison_lists_every_source_file_hash(tmp_path):
    relpath, set_dir = _stage_runner_set(tmp_path)
    try:
        out = tmp_path / "run"
        result = _run_qss(relpath, out)
        assert result.returncode == 0, result.stderr
        payload = json.loads((out / "qss_world_comparison.json").read_text(encoding="utf-8"))

        reg = json.loads((REPO / relpath).read_text(encoding="utf-8"))
        expected = {
            reg["ggv"]["relpath"]: reg["ggv"]["sha256"],
            reg["geometry"]["relpath"]: reg["geometry"]["sha256"],
            reg["geometry"]["pack_manifest_relpath"]: reg["geometry"]["pack_manifest_sha256"],
            reg["world_run"]["run_record"]["relpath"]: reg["world_run"]["run_record"]["sha256"],
            **reg["world_run"]["files"],
        }
        assert payload["source_files"] == dict(sorted(expected.items()))
        for rel, recorded in expected.items():
            actual = "sha256:" + hashlib.sha256((REPO / rel).read_bytes()).hexdigest()
            assert actual == recorded, rel

        assert payload["runtime"] == {
            "python": platform.python_version(),
            "numpy": numpy.__version__,
        }
        assert str(REPO) not in json.dumps(payload["runtime"])
    finally:
        shutil.rmtree(set_dir, ignore_errors=True)
