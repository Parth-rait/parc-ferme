#!/bin/bash
# W3 root-cause step 1 (2026-12-03): the canonical race hash with every diagnostic flag OFF. The hash must stay a484ec01...
# (verify-race-canonical.ts runs its own 2-car, 1-lap race; the same invocation printed a484ec01 in W4 jobs 19550 and 19568).
#   cd ~/f1 && sbatch -p rtx -A general --parsable scripts/w3/rootcause_verify_job.sbatch
#SBATCH --job-name=parc-rc-verify
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
command -v module >/dev/null 2>&1 && module load node 2>/dev/null || true
export OMP_NUM_THREADS=1
OUTDIR="$F1_DIR/outputs/w3_rootcause_2026-12-03/verify"
mkdir -p "$OUTDIR"
echo "== job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"
( cd world && node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-race-canonical.ts ) > "$OUTDIR/canonical_verify.txt" 2>&1
echo "verify exit $?"
grep -E "^(PASS|FAIL)|sha256:|FAIL" "$OUTDIR/canonical_verify.txt" | cut -c1-220 | head -40
echo "finished at $(date)"
