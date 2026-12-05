#!/bin/bash
# EXPERIMENTAL learn-crash: CEM over the racecraft knobs on 3-lap, 12-car World races, then the held-out evaluation.
# ONE job, 16 cores, <=4 h, resumable (--requeue; state.json per generation). Submit from ~/f1 after the smoke job passes:
#   cd ~/f1 && sbatch -p rtx -A general scripts/hpc/learn_crash.sbatch
# Settings live in config/learn/crash_search.json (ASSUMED). Output: outputs/learn/crash_2026-12-04/
#SBATCH --job-name=parc-learn-crash
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=16
#SBATCH --mem=48G
#SBATCH --time=03:45:00
#SBATCH --requeue
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -euo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
command -v module >/dev/null 2>&1 && module load node 2>/dev/null || true
export OMP_NUM_THREADS=1
OUT="$F1_DIR/outputs/learn/crash_2026-12-04"
mkdir -p "$OUT/logs"
PY="python3"; [ -x .venv/bin/python ] && PY=".venv/bin/python"
echo "learn_crash job ${SLURM_JOB_ID:-none} on $(hostname) at $(date) python=$PY"
# the smoke job must have passed the canonical hash check first
grep -q CANONICAL_HASH_OK "$OUT/smoke/verify_race_canonical.txt" 2>/dev/null || { echo "smoke check missing; run learn_crash_smoke.sbatch first" >&2; exit 5; }
PYTHONPATH=src "$PY" -m parc.learn.crash_search --config config/learn/crash_search.json --out "$OUT" --world world --f1-dir "$F1_DIR"
echo "finished at $(date)"
