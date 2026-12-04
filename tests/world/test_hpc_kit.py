"""The HPC run kit (scripts/hpc): the scripts parse, their #SBATCH lines are well formed, and every project path they use exists.

Nothing here connects to the cluster; it is a local dry check."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HPC = ROOT / "scripts" / "hpc"
SCRIPTS = [
    "sync_to_hpc.sh",
    "setup_world_env.sh",
    "race_job.sbatch",
    "race_array.sbatch",
    "setup_job.sbatch",
]


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_script_parses_with_bash_n(name):
    r = subprocess.run(["bash", "-n", str(HPC / name)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("name", ["race_job.sbatch", "race_array.sbatch"])
def test_the_sbatch_header_is_a_cpu_job_with_valid_resources(name):
    text = (HPC / name).read_text()
    d = dict(re.findall(r"^#SBATCH --([a-z-]+)=(\S+)$", text, re.M))
    assert text.startswith("#!/bin/bash") and d["partition"] == "rtx" and d["account"] == "general"
    assert d["cpus-per-task"] == "2" and re.fullmatch(r"\d+G", d["mem"])
    assert (
        re.fullmatch(r"\d\d:\d\d:\d\d", d["time"]) and d["time"] <= "04:00:00"
    )  # the course class limit
    assert d["output"].startswith("logs/") and d["error"].startswith("logs/")
    assert "gres" not in d  # a CPU race never asks for a GPU


def test_every_path_the_kit_uses_exists_in_the_project():
    job = (HPC / "race_job.sbatch").read_text()
    for default in re.findall(r'(?:EVENTS_FILE|PIT_PLAN)="\$\{[A-Z_]+:-([^}]+)\}"', job):
        assert (ROOT / default).is_file(), default
    for rel in [
        "world/scripts/parc/race-export.ts",
        "scripts/w3/run_gate.py",
        "world/package-lock.json",
        "contracts/ts/package-lock.json",
        "uv.lock",
        "pyproject.toml",
        "README.md",  # pyproject names it as the readme, so uv sync needs it
        "scripts/hpc/race_job.sbatch",
    ]:
        assert (ROOT / rel).exists(), rel
    assert "scripts/hpc/race_job.sbatch" in (HPC / "race_array.sbatch").read_text()
    for flag in ("--pit-plan", "--race-events-file", "--rules-profile", "--out-dir", "--trace-hz"):
        assert flag in job
        assert flag in (ROOT / "world/scripts/parc/race-export.ts").read_text()


def test_the_setup_runs_only_in_a_job_and_installs_without_scripts():
    s = (HPC / "setup_world_env.sh").read_text()
    assert "SLURM_JOB_ID" in s and "npm ci --ignore-scripts" in s
    assert "uv sync --extra lab --extra optim --extra dev" in s
    assert "sudo" not in s and "--delete" not in (HPC / "sync_to_hpc.sh").read_text().replace(
        "never passes --delete", ""
    )


@pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")
def test_the_sync_filter_keeps_the_needed_trees_and_drops_node_modules(tmp_path):
    r = subprocess.run(
        [
            "rsync",
            "-a",
            "--dry-run",
            "-v",
            f"--filter=merge {HPC / 'rsync_filter.txt'}",
            f"{ROOT}/",
            f"{tmp_path}/",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    files = r.stdout.splitlines()
    assert not any("node_modules" in f or ".next/" in f for f in files)
    for must in (
        "world/scripts/parc/race-export.ts",
        "config/world/w3_gate_events.json",
        "src/parc/world/w3_gate.py",
        "uv.lock",
        "pyproject.toml",
    ):
        assert must in files, must


def test_a_requeued_race_moves_a_partial_run_aside_and_never_overwrites_a_finished_one():
    job = (HPC / "race_job.sbatch").read_text()
    arr = (HPC / "race_array.sbatch").read_text()
    assert "#SBATCH --requeue" in job and "#SBATCH --requeue" in arr
    assert "manifest.json" in job and "mv " in job and "rm " not in job and ".preempted." in job
    assert (
        "#SBATCH --account=general" in job and "--qos" not in job
    )  # the course QOS is the owner's allocation
