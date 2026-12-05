#!/bin/bash
# W8 tests on the cluster (CPU only): Track A's conformance suites unchanged against
# ParcStrategyBackend (tests/bridge), Track B's mapping tests, and the read-only run API tests
# (tests/runs_api, fixture outputs only). One job; writes to a new dated folder, never overwrites.
# Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh:
#   cd ~/f1 && sbatch -p rtx -A general scripts/hpc/bridge_w8_tests.sbatch
#SBATCH --job-name=parc-bridge-w8
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --time=00:30:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
PY=${BRIDGE_PY:-$HOME/envs/parc-full/bin/python}
OUT="outputs/bridge_w8/${SLURM_JOB_ID:?}"
if [ -e "$OUT" ]; then echo "bridge_w8_tests: $OUT exists; refusing to overwrite" >&2; exit 3; fi
mkdir -p "$OUT"
echo "job ${SLURM_JOB_ID} on $(hostname) at $(date)"

echo "== pytest: Track A conformance (unchanged suite) against ParcStrategyBackend"
$PY -m pytest tests/bridge/test_trackA_conformance.py tests/strategy/test_protocol_conformance.py \
  -q -rfEXxs -p no:cacheprovider > "$OUT/pytest_conformance.txt" 2>&1
echo "conformance pytest exit $?" | tee -a "$OUT/pytest_conformance.txt"

echo "== pytest: Track B mapping tests and run API"
$PY -m pytest tests/bridge/test_parc_backend_mapping.py tests/runs_api \
  -q -rfEXxs -p no:cacheprovider > "$OUT/pytest_w8.txt" 2>&1
echo "w8 pytest exit $?" | tee -a "$OUT/pytest_w8.txt"

echo "== ruff (new W8 files)"
NEW="src/parc/bridge/parc_backend.py tests/bridge/test_trackA_conformance.py src/parc/runs_api/app.py tests/runs_api/test_runs_api.py"
$PY -m ruff check $NEW > "$OUT/ruff_check.txt" 2>&1; echo "ruff check exit $?" | tee -a "$OUT/ruff_check.txt"

echo "finished at $(date)"
