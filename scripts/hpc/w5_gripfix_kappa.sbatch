#!/bin/bash
# W5 grip fix (2026-12-04): OCP vs verifier curvature on the stadium. CPU only, 30 min.
#SBATCH --job-name=parc-w5-gripkappa
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=00:30:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
mkdir -p outputs/w5/gripfix_2026-12-04
.venv/bin/python scripts/w5_gripfix_kappa.py 2>&1 | grep -v -i warn | tee outputs/w5/gripfix_2026-12-04/kappa_stadium.txt
