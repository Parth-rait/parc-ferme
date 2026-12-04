#!/bin/bash
# W6 tests only (CPU, one core, no GPU): split checks, corpus planner, synthetic recovery, one-stop oracle, paired MC.
# Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh:
#   cd ~/f1 && mkdir -p logs outputs/w6/tests && sbatch scripts/hpc/w6_tests_job.sbatch
#SBATCH --job-name=parc-w6t
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=00:30:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
PY=.venv/bin/python
OUT=outputs/w6/tests
mkdir -p "$OUT"
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"
$PY -m pytest tests/runs/test_w6_splits.py tests/runs/test_w6_corpus.py \
  tests/lab/test_w6_synthetic_recovery.py tests/lab/test_w6_one_stop_oracle.py tests/lab/test_w6_paired_mc.py \
  -q -p no:cacheprovider 2>&1 | tee "$OUT/pytest_${SLURM_JOB_ID:-local}.txt" | tail -60
status=${PIPESTATUS[0]}
echo "pytest exit $status"
exit "$status"
