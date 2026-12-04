#!/bin/bash
# One diagnostic race (world/scripts/parc/diag-stability.ts): no replay export, only the stability counts and the spin pre-traces.
#   cd ~/f1 && NAME=diag_x LAPS=58 CARS=12 SEED=2 EXTRA="--rules on --plan-aware" sbatch --parsable --time=02:00:00 scripts/hpc/diag_job.sbatch
# Writes outputs/$NAME.json (full) and outputs/$NAME.summary.json.
#SBATCH --job-name=parc-diag
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -euo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
command -v module >/dev/null 2>&1 && module load node 2>/dev/null || true
export OMP_NUM_THREADS=1
NAME="${NAME:?NAME is required}"
LAPS="${LAPS:-58}"; CARS="${CARS:-12}"; SEED="${SEED:-2}"; EXTRA="${EXTRA:---rules on}"
OUT="$F1_DIR/outputs/$NAME.json"
[ -e "$OUT" ] && { echo "diag_job: $OUT exists; pick another NAME" >&2; exit 3; }
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date): $NAME laps=$LAPS cars=$CARS seed=$SEED $EXTRA"
( cd world && node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/diag-stability.ts --laps "$LAPS" --cars "$CARS" --seed "$SEED" $EXTRA --out "$OUT" )
echo "finished at $(date)"
