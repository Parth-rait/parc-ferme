import json
import shutil
import subprocess
import sys
from pathlib import Path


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
                "--program", "world_ggv_to_qss",
                "--top-knot-policy", "cap_at_last_valid",
                "--integrator", "implicit_trapezoid",
                "--world-ggv-relpath", relpath.as_posix(),
                "--out-dir", str(output),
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
