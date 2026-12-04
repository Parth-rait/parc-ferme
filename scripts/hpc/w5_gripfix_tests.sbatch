#!/bin/bash
# W5 grip fix (2026-12-04): new grip-model tests plus the existing W5 spline and verifier tests. CPU only, 1 h.
#   cd ~/f1 && mkdir -p logs outputs/w5/gripfix_2026-12-04 && sbatch -p rtx -A general scripts/hpc/w5_gripfix_tests.sbatch
#SBATCH --job-name=parc-w5-gripfix-tests
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
PY=.venv/bin/python
mkdir -p outputs/w5/gripfix_2026-12-04
$PY -m pytest tests/lab/test_w5_gripfix.py tests/lab/test_w5_spline_line.py tests/lab/test_w5_verify_lap.py -q -s -p no:cacheprovider 2>&1 | tail -80 | tee outputs/w5/gripfix_2026-12-04/pytest_gripfix.txt
