#!/bin/bash
# Platform contract v1 checks on the cluster (CPU only): every schema is a valid draft 2020-12 schema, every
# golden fixture validates, the negative cases fail, and the label mapping uses platform values only
# (tests/contracts/test_platform_v1.py). Reads contracts/ only. One job; refuses to overwrite its output folder.
# Submit from ~/f1 after scripts/hpc/sync_to_hpc.sh:
#   cd ~/f1 && sbatch -p rtx -A general scripts/hpc/contracts_platform_v1.sbatch
#SBATCH --job-name=parc-contracts
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --time=00:15:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export OMP_NUM_THREADS=1
PY=${CONTRACTS_PY:-$HOME/envs/parc-full/bin/python}
OUT="outputs/contracts/${SLURM_JOB_ID:?}"
if [ -e "$OUT" ]; then echo "contracts_platform_v1: $OUT exists; refusing to overwrite" >&2; exit 3; fi
mkdir -p "$OUT"
echo "job ${SLURM_JOB_ID} on $(hostname) at $(date)"
echo "python: $($PY -c 'import sys; print(sys.version.split()[0])')"
echo "jsonschema: $($PY -c 'import jsonschema; print(jsonschema.__version__)')"

echo "== pytest: platform v1 contracts"
$PY -m pytest tests/contracts -q -rxXs -p no:cacheprovider --junitxml="$OUT/pytest_contracts.xml" \
  > "$OUT/pytest_contracts.txt" 2>&1
echo "pytest exit $?" | tee -a "$OUT/pytest_contracts.txt"
tail -60 "$OUT/pytest_contracts.txt"

echo "finished at $(date)"
