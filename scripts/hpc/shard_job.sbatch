#!/bin/bash
# Slurm array job: 64 shards of the weekend-prior comparison, run as 4 array tasks.
# Each array task runs PROCS_PER_JOB=16 shard processes side by side, so the
# general QOS limit of 4 running jobs is respected while 64 shards run at once.
#
# Submit from the repo folder, after logs/ exists (see scripts/hpc/README.md):
#   cd ~/parc-ferme && mkdir -p logs
#   JID=$(sbatch --parsable scripts/hpc/shard_job.sbatch)
#
# Sbatch directives cannot read shell variables, so the array range below must
# match N_SHARDS / PROCS_PER_JOB - 1 by hand. If you change N_SHARDS or
# PROCS_PER_JOB, change the --array line too.

#SBATCH --job-name=parc-wp
#SBATCH --partition=rtx
#SBATCH --cpus-per-task=16
#SBATCH --mem=96G
# General QOS allows up to 12:00:00; raise if a race is slower than expected.
#SBATCH --time=10:00:00
# 0-3 is N_SHARDS=64 with PROCS_PER_JOB=16 (64 / 16 = 4 array tasks).
#SBATCH --array=0-3
# Relative to the folder you submit from: run sbatch from ~/parc-ferme, with logs/ already created.
#SBATCH --output=logs/%x-%A_%a.out

set -euo pipefail

N_SHARDS="${N_SHARDS:-64}"
PROCS_PER_JOB="${PROCS_PER_JOB:-16}"
REPO="${REPO:-$HOME/parc-ferme}"
OUT_DIR="${OUT_DIR:-$HOME/parc-ferme/outputs/weekend_prior}"

if [ "${SLURM_ARRAY_TASK_ID}" -ge $(( N_SHARDS / PROCS_PER_JOB )) ]; then
    echo "task ${SLURM_ARRAY_TASK_ID} is outside N_SHARDS=${N_SHARDS}; nothing to do."
    exit 0
fi

# Single-threaded numerics: the harness parallelises by shard, not by thread.
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1

if ! command -v module >/dev/null 2>&1; then
    source /etc/profile.d/modules.sh 2>/dev/null || true
fi
module load python
source "$HOME/envs/parc/bin/activate"
# Same project environment setup_env.sh built; it lives outside the repo.
export UV_PROJECT_ENVIRONMENT="$HOME/envs/parc-uv"

cd "$REPO"
mkdir -p "$OUT_DIR" logs

echo "array task ${SLURM_ARRAY_TASK_ID}: shards $(( SLURM_ARRAY_TASK_ID * PROCS_PER_JOB ))..$(( SLURM_ARRAY_TASK_ID * PROCS_PER_JOB + PROCS_PER_JOB - 1 ))/${N_SHARDS} job ${SLURM_ARRAY_JOB_ID} on $(hostname) at $(date)"

pids=()
shards=()
for p in $(seq 0 $(( PROCS_PER_JOB - 1 ))); do
    I=$(( SLURM_ARRAY_TASK_ID * PROCS_PER_JOB + p ))
    # --no-sync: compute nodes do not re-resolve dependencies; setup_env.sh already did that.
    uv run --no-sync --extra track-a python scripts/compare_weekend_prior.py \
        --shard "${I}/${N_SHARDS}" \
        --out-dir "$OUT_DIR" \
        --resume > "logs/shard_${I}.log" 2>&1 &
    pids+=($!)
    shards+=("$I")
done

# Wait for every shard process, then fail the array task if any of them failed.
status=0
for k in "${!pids[@]}"; do
    if wait "${pids[$k]}"; then
        echo "shard ${shards[$k]} finished at $(date)"
    else
        echo "shard ${shards[$k]} FAILED at $(date); see logs/shard_${shards[$k]}.log" >&2
        status=1
    fi
done

exit "$status"
