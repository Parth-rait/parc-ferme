#!/bin/bash
# UI drop-in checks (2026-12-04): TypeScript type-check, the UI check script, and the canonical race hash (must stay
# a484ec01 on the cluster, i.e. the design passes did not touch the simulation). CPU only; writes a fresh output folder.
#   cd ~/f1 && mkdir -p logs && sbatch -p rtx -A general scripts/hpc/ui_checks.sbatch
#SBATCH --job-name=parc-ui-checks
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
OUT="outputs/ui_checks_2026-12-04_${SLURM_JOB_ID:-local}"
mkdir -p "$OUT"
cd world
echo "== tsc"; npx tsc --noEmit -p . > "../$OUT/tsc.txt" 2>&1; echo "tsc exit $?" | tee -a "../$OUT/summary.txt"
echo "== check-ui"; node scripts/check-ui.mjs > "../$OUT/check_ui.txt" 2>&1; echo "check-ui exit $?" | tee -a "../$OUT/summary.txt"
echo "== canonical"; node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-race-canonical.ts > "../$OUT/canonical.txt" 2>&1
echo "canonical exit $?" | tee -a "../$OUT/summary.txt"; grep -E "sha256:|FAIL" "../$OUT/canonical.txt" | head -5 | tee -a "../$OUT/summary.txt"
node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-lab-targets.ts > "../$OUT/lab_targets.txt" 2>&1; echo "lab-targets exit $?" | tee -a "../$OUT/summary.txt"
