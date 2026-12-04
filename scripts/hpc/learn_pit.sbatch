#!/bin/bash
# EXPERIMENTAL learning pit agents (Q-learning, REINFORCE) on the simplified Lab toy race model. MODELLED / ASSUMED.
# Not the World. ONE job: pytest on tests/learn, a smoke run, then 8 parallel training runs (4 seeds x 2 agents),
# then a summary. Fails fast at each step. Refuses to overwrite an existing results directory.
# Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh:
#   cd ~/f1 && mkdir -p logs && sbatch -p rtx -A general scripts/hpc/learn_pit.sbatch
#SBATCH --job-name=parc-learn
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONPATH=src
PY=.venv/bin/python
OUT=outputs/learn/pit_2026-12-04_fix1
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"

if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then
  echo "refusing to overwrite existing $OUT"; exit 3
fi

echo "== pytest tests/learn"
mkdir -p "outputs/learn/pit_tests_${SLURM_JOB_ID:-local}"
$PY -m pytest tests/learn -q -p no:cacheprovider 2>&1 | tee "outputs/learn/pit_tests_${SLURM_JOB_ID:-local}/pytest.txt" | tail -40
if [ "${PIPESTATUS[0]}" -ne 0 ]; then echo "learn tests failed: no training run"; exit 2; fi

mkdir -p "$OUT/smoke"
echo "== smoke (both agents, 2000 episodes, 10 held-out seeds)"
for AG in q_learning reinforce; do
  $PY -m parc.learn.train run --agent "$AG" --agent-seed 0 --episodes 2000 --eval-seeds 10 \
    --out "$OUT/smoke/$AG.json" || { echo "smoke failed: $AG"; exit 4; }
done

mkdir -p "$OUT/runs"
echo "== full training: 4 seeds x 2 agents, 50000 episodes, 200 held-out seeds"
pids=()
for AG in q_learning reinforce; do
  for S in 0 1 2 3; do
    $PY -m parc.learn.train run --agent "$AG" --agent-seed "$S" --episodes 50000 --eval-seeds 200 \
      --out "$OUT/runs/${AG}_seed${S}.json" > "$OUT/runs/${AG}_seed${S}.log" 2>&1 &
    pids+=($!)
  done
done
fail=0
for p in "${pids[@]}"; do wait "$p" || fail=1; done
if [ "$fail" -ne 0 ]; then echo "one or more training runs failed; see $OUT/runs/*.log"; exit 5; fi

echo "== summary"
$PY -m parc.learn.train summarize --dir "$OUT/runs" --out "$OUT/summary.json" || exit 6
echo "finished at $(date)"
