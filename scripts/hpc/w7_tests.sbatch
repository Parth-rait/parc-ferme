#!/bin/bash
# W7 checks on the cluster (CPU only): the W7 metamorphic, ERS and driver-error suites, the existing
# energy OCP test, ruff on the new W7 files, the architecture check, and the W7 report. One job.
# Needs, besides scripts/hpc/sync_to_hpc.sh (which skips tests/): tests/lab/ pushed by hand (the sync filter
# excludes tests/), and the dev, optim and lab extras in .venv. Submit from ~/f1 (no --delete anywhere):
#   cd ~/f1 && sbatch scripts/hpc/w7_tests.sbatch
#SBATCH --job-name=parc-w7
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=01:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
PY=.venv/bin/python
OUT="outputs/w7/${SLURM_JOB_ID:?}"
if [ -e "$OUT" ]; then echo "w7_tests: $OUT exists; refusing to overwrite" >&2; exit 3; fi
mkdir -p "$OUT"
echo "job ${SLURM_JOB_ID} on $(hostname) at $(date)"

echo "== pytest W7 suites and tests/lab/test_energy_ocp.py"
$PY -m pytest tests/lab/test_w7_*.py tests/lab/test_energy_ocp.py \
  -q -rxXs -p no:cacheprovider --junitxml="$OUT/pytest_w7.xml" > "$OUT/pytest_w7.txt" 2>&1
echo "pytest exit $?" | tee -a "$OUT/pytest_w7.txt"
tail -25 "$OUT/pytest_w7.txt"

echo "== ruff (new W7 files only)"
NEW="src/parc/lab/w7_pointmass.py src/parc/lab/ers_segments.py src/parc/lab/driver_error.py tests/lab/test_w7_metamorphic.py tests/lab/test_w7_ers_segments.py tests/lab/test_w7_driver_error.py scripts/w7_report.py"
$PY -m ruff check $NEW > "$OUT/ruff_check.txt" 2>&1; echo "ruff check exit $?" | tee -a "$OUT/ruff_check.txt"
$PY -m ruff format --check $NEW > "$OUT/ruff_format.txt" 2>&1; echo "ruff format exit $?" | tee -a "$OUT/ruff_format.txt"

echo "== architecture check"
$PY scripts/verify_architecture.py > "$OUT/architecture.txt" 2>&1; echo "architecture exit $?" | tee -a "$OUT/architecture.txt"

echo "== W7 report"
$PY scripts/w7_report.py --out "$OUT/w7_report.json" > "$OUT/w7_report.log" 2>&1; echo "report exit $?"
echo "finished at $(date)"
