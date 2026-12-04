#!/bin/bash
# EXPERIMENTAL long Q-learning run on the simplified Lab toy race model. MODELLED / ASSUMED. Not the World.
# ONE job: 4 Q-learning seeds x 300000 episodes (epsilon decays over the first 70%), same held-out protocol.
# Refuses to overwrite an existing results directory.
# Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh:
#   cd ~/f1 && sbatch -p rtx -A general scripts/hpc/learn_pit_long.sbatch
#SBATCH --job-name=parc-learn-long
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONPATH=src
PY=.venv/bin/python
OUT=outputs/learn/pit_2026-12-04_long
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"

if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then
  echo "refusing to overwrite existing $OUT"; exit 3
fi
mkdir -p "$OUT/runs"

pids=()
for S in 0 1 2 3; do
  $PY -m parc.learn.train run --agent q_learning --agent-seed "$S" --episodes 300000 --eval-seeds 200 \
    --out "$OUT/runs/q_learning_seed${S}.json" > "$OUT/runs/q_learning_seed${S}.log" 2>&1 &
  pids+=($!)
done
fail=0
for p in "${pids[@]}"; do wait "$p" || fail=1; done
if [ "$fail" -ne 0 ]; then echo "one or more runs failed; see $OUT/runs/*.log"; exit 5; fi

$PY -m parc.learn.train summarize --dir "$OUT/runs" --out "$OUT/summary.json" || exit 6
echo "finished at $(date)"
