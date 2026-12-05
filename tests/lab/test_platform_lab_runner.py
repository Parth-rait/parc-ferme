import json
import subprocess
import sys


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
