#!/bin/bash
# W5 grip fix probe (2026-12-04): three stadium solves. Submit: cd ~/f1 && mkdir -p logs && sbatch -p rtx -A general scripts/hpc/w5_gripfix_probe.sbatch
#SBATCH --job-name=parc-w5-gripprobe
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=01:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
mkdir -p outputs/w5/gripfix_2026-12-04
.venv/bin/python scripts/w5_gripfix_probe.py 2>&1 | grep -v -i "warn" | tee outputs/w5/gripfix_2026-12-04/probe_stadium.txt
