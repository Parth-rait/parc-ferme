#!/bin/bash
# Track A per-race build for the 2022 to 2024 races already in the FastF1 cache (ingest, eligibility, clean, features).
# Offline: never downloads, never re-fetches. Skips races not yet in the cache and races already built.
# Always exits 0 so the dependent learn job (afterok) still runs on whatever is built. Summary in OUT/build_summary.json.
# Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh:
#   cd ~/f1 && mkdir -p logs && sbatch -p rtx -A general scripts/hpc/trackA_build.sbatch
#SBATCH --job-name=parc-trackA-build
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=4
#SBATCH --mem=24G
#SBATCH --time=04:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONPATH=src
PY="${PY:-$HOME/envs/parc-full/bin/python}"
OUT="outputs/learn/trackA_build_2026-12-04/${SLURM_JOB_ID:-local}"
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"

if ! $PY -c "import pandas, pyarrow, fastf1" 2>/dev/null; then
  echo "venv lacks pandas/pyarrow/fastf1: nothing built"; exit 0
fi
mkdir -p "$OUT" || exit 0
$PY scripts/hpc/trackA_build.py --out "$OUT" --workers 4 --stop-after-s 12600 --home-cap-gb 13 \
  > "$OUT/driver.log" 2>&1
echo "driver exit $?"
tail -25 "$OUT/driver.log"
echo "finished at $(date)"
exit 0
