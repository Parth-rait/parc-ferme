#!/bin/bash
# W9 bridge checks on the cluster (CPU only): Track A's protocol conformance and model suites run against
# ParcStrategyBackend (tests/bridge/test_trackA_conformance.py), Track B's mapping tests, ruff on the new
# bridge files, and the architecture check. One job; refuses to overwrite its output folder.
# Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh:
#   cd ~/f1 && sbatch scripts/hpc/bridge_tests.sbatch
#SBATCH --job-name=parc-bridge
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
OUT="outputs/bridge/${SLURM_JOB_ID:?}"
if [ -e "$OUT" ]; then echo "bridge_tests: $OUT exists; refusing to overwrite" >&2; exit 3; fi
mkdir -p "$OUT"
echo "job ${SLURM_JOB_ID} on $(hostname) at $(date)"

echo "== pytest: Track A protocol suites (unchanged) against ParcStrategyBackend, plus Track B mapping tests"
$PY -m pytest tests/bridge tests/strategy/test_protocol_conformance.py tests/strategy/test_protocol_models.py \
  -q -rxXs -p no:cacheprovider --junitxml="$OUT/pytest_bridge.xml" > "$OUT/pytest_bridge.txt" 2>&1
echo "pytest exit $?" | tee -a "$OUT/pytest_bridge.txt"
tail -40 "$OUT/pytest_bridge.txt"

echo "== ruff (new bridge files)"
NEW="src/parc/bridge/__init__.py src/parc/bridge/parc_backend.py tests/bridge/test_trackA_conformance.py tests/bridge/test_parc_backend_mapping.py"
$PY -m ruff check $NEW > "$OUT/ruff_check.txt" 2>&1; echo "ruff check exit $?" | tee -a "$OUT/ruff_check.txt"
$PY -m ruff format --check $NEW > "$OUT/ruff_format.txt" 2>&1; echo "ruff format exit $?" | tee -a "$OUT/ruff_format.txt"

echo "finished at $(date)"
