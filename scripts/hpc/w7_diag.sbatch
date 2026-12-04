#!/bin/bash
# W7 diagnostic (CPU, minutes): sweep convergence of the point-mass lap. Submit from ~/f1:
#   cd ~/f1 && sbatch scripts/hpc/w7_diag.sbatch
#SBATCH --job-name=parc-w7diag
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
#SBATCH --time=00:30:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
OUT="outputs/w7/diag_${SLURM_JOB_ID:?}"
if [ -e "$OUT" ]; then echo "exists: $OUT" >&2; exit 3; fi
mkdir -p "$OUT"
.venv/bin/python scripts/w7_diag.py > "$OUT/diag.json" 2> "$OUT/diag.err"; echo "exit $?"
