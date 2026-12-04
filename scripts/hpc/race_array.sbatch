#!/bin/bash
# The same race for several seeds in parallel: one array task per seed, two cores each.
#   cd ~/f1 && mkdir -p logs outputs && NAME=gate58 SEED_BASE=1 sbatch --array=0-3 scripts/hpc/race_array.sbatch
# Task k runs seed SEED_BASE+k and writes outputs/<NAME>_s<seed>. Other settings as in race_job.sbatch.
# Keep the array small: ~300 users share three 128-core nodes (use --array=0-3%2 to run at most two at once).
#SBATCH --job-name=parc-race-arr
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=03:00:00
#SBATCH --requeue
#SBATCH --output=logs/%x-%A_%a.out
#SBATCH --error=logs/%x-%A_%a.err
set -euo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
SEED_BASE="${SEED_BASE:-1}"
export SEED=$(( SEED_BASE + ${SLURM_ARRAY_TASK_ID:?run this with sbatch --array=...} ))
export NAME="${NAME:-race}_s${SEED}"
exec bash "$F1_DIR/scripts/hpc/race_job.sbatch"
