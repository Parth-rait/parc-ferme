#!/bin/bash
# W6 pilot: the W6 tests, then the six 5-lap pilot races (one per circuit, 12 cars, seed 9001). Pilot output is timing and
# storage evidence only and is never fitted (config/lab/w6_split_PROPOSED.json excluded_roles.pilot). CPU only, one core per race.
# Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh:
#   cd ~/f1 && mkdir -p logs outputs/w6 && sbatch scripts/hpc/w6_pilot_job.sbatch
#SBATCH --job-name=parc-w6p
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
command -v module >/dev/null 2>&1 && module load node 2>/dev/null || true
export OMP_NUM_THREADS=1 PYTHONPATH=src
PY=.venv/bin/python
TESTS=outputs/w6/tests
OUT=outputs/w6/pilot
mkdir -p "$TESTS" "$OUT"
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"
node --version

$PY -m pytest tests/runs/test_w6_splits.py tests/runs/test_w6_corpus.py \
  tests/lab/test_w6_synthetic_recovery.py tests/lab/test_w6_one_stop_oracle.py tests/lab/test_w6_paired_mc.py \
  -q -p no:cacheprovider 2>&1 | tee "$TESTS/pytest_${SLURM_JOB_ID:-local}.txt" | tail -40
if [ "${PIPESTATUS[0]}" -ne 0 ]; then echo "W6 tests failed: pilot not run"; exit 2; fi

$PY -m pytest tests/runs -q -p no:cacheprovider 2>&1 | tail -3   # the existing run-platform tests still pass

echo "== pilot plan"
$PY scripts/w6_make_corpus.py plan --phase pilot | tee "$OUT/plan_${SLURM_JOB_ID:-local}.jsonl" | wc -l
echo "== pilot runs"
$PY scripts/w6_make_corpus.py run --phase pilot --outdir "$PWD/$OUT" 2>&1 | tail -20
echo "finished at $(date)"
