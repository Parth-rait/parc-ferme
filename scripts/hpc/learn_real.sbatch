#!/bin/bash
# EXPERIMENTAL / MODELLED. Pit env calibrated from real 2022 to 2024 races. PRELIMINARY_PARTIAL_DATA until all of
# 2022 to 2024 is built (real_run chooses the mode and labels every output with it).
# ONE job: pytest on tests/learn, then the calibration, per-circuit Q-learning and grading on the clean tables.
# Exits 0 with NO_DATA when no race is built. Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh, after the build job:
#   cd ~/f1 && mkdir -p logs && sbatch -p rtx -A general --dependency=afterok:<build_jobid> scripts/hpc/learn_real.sbatch
#SBATCH --job-name=parc-learn-real
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=03:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONPATH=src
PY="${PY:-$HOME/envs/parc-full/bin/python}"
OUT="outputs/learn/real_2026-12-04/${SLURM_JOB_ID:-local}"
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"

if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then
  echo "refusing to overwrite existing $OUT"; exit 3
fi
if ! $PY -c "import pandas, pyarrow, numpy" 2>/dev/null; then
  echo "venv lacks pandas/pyarrow: run 'uv sync --extra track-a' on the login node first"; exit 4
fi
echo "cache size: $(du -sh data/fastf1_cache 2>/dev/null | cut -f1)  (quota 15 GB)"

mkdir -p "$OUT" logs
echo "== pytest tests/learn"
$PY -m pytest tests/learn -q -p no:cacheprovider > "logs/learn_real-pytest-${SLURM_JOB_ID:-local}.txt" 2>&1
rc=$?; tail -5 "logs/learn_real-pytest-${SLURM_JOB_ID:-local}.txt"
if [ "$rc" -ne 0 ]; then echo "learn tests failed: no calibration run"; exit 2; fi

# built = status says built (refused races also have a status file); features.status is excluded
n_built=$(grep -l '"status": "built"' data/clean/202[234]_*.status.json 2>/dev/null | grep -v features.status | wc -l)
if [ "$n_built" -eq 0 ]; then
  echo "NO DATA: no built 2022 to 2024 races under data/clean. The Track A build runs first."
  echo "tests passed; calibration and training skipped." | tee "$OUT/NO_DATA.txt"
  exit 0
fi
echo "== calibrate + train + grade; built races listed: $n_built"
$PY -m parc.learn.real_run --clean-root data/clean --config-dir config/races --out "$OUT" \
  --episodes 30000 --workers 8 > "logs/learn_real-run-${SLURM_JOB_ID:-local}.log" 2>&1 \
  || { echo "real_run failed"; tail -20 "logs/learn_real-run-${SLURM_JOB_ID:-local}.log"; exit 5; }
tail -30 "logs/learn_real-run-${SLURM_JOB_ID:-local}.log"
echo "finished at $(date)"
