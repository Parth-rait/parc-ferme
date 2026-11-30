#!/bin/bash
# Aggregate job: reads every per-race file the shard jobs wrote and writes
# results.json and report.md in the output folder. Needs every race done.
#
# Run it after the array has finished:
#   cd ~/parc-ferme
#   sbatch scripts/hpc/aggregate_job.sbatch
# or chain it so it starts only when every shard succeeded:
#   sbatch --dependency=afterok:<arrayjobid> scripts/hpc/aggregate_job.sbatch
# (<arrayjobid> is the number printed by "Submitted batch job <id>" for the array.)
# If some shard ended in TIMEOUT or FAILED, afterok never starts this job;
# fix and resubmit the shards, then use afterany only if you accept a partial run.

#SBATCH --job-name=parc-wp-agg
#SBATCH --partition=rtx
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
#SBATCH --time=00:30:00
#SBATCH --output=logs/%x-%j.out

set -euo pipefail

REPO="${REPO:-$HOME/parc-ferme}"
OUT_DIR="${OUT_DIR:-$HOME/parc-ferme/outputs/weekend_prior}"

export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1

if ! command -v module >/dev/null 2>&1; then
    source /etc/profile.d/modules.sh 2>/dev/null || true
fi
module load python
source "$HOME/envs/parc/bin/activate"
export UV_PROJECT_ENVIRONMENT="$HOME/envs/parc-uv"

cd "$REPO"
echo "aggregate on $(hostname) at $(date)"
uv run --no-sync --extra track-a python scripts/compare_weekend_prior.py \
    --aggregate \
    --out-dir "$OUT_DIR"
echo "aggregate finished at $(date); see $OUT_DIR/report.md"
