"""The TypeScript contract validator (contracts/ts/validate.mjs, Ajv over contracts/jsonschema/v1) on the g-g-v fixture.

Skipped only when node is not installed. The committed fixture must pass; a copy with one required key removed
must fail with exit code 1 and name the missing key.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
VALIDATOR = REPO / "contracts/ts/validate.mjs"
FIXTURE = REPO / "tests/world/fixtures/ggv/ggv_capability.json"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def run_ggv(path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["node", str(VALIDATOR), "ggv", str(path)],
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_committed_ggv_fixture_passes():
    proc = run_ggv(FIXTURE)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "VALID: ggv" in proc.stdout


def test_corrupted_copy_fails_and_names_the_missing_key(tmp_path):
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    del doc["envelope"]
    bad = tmp_path / "ggv_capability_corrupt.json"
    bad.write_text(json.dumps(doc), encoding="utf-8")
    proc = run_ggv(bad)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "INVALID" in proc.stderr
    assert "envelope" in proc.stderr
