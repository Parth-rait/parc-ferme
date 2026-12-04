#!/bin/bash
# Full check suite on the cluster, CPU only, one job: pytest of all of tests/, the canonical race hash, verify-rules-hooks.ts
# and verify-lab-targets.ts. Writes only to a fresh outputs/hpc_checks_2026-12-03/ (an old one is moved aside, never deleted).
#   cd ~/f1 && mkdir -p logs && sbatch scripts/hpc/full_checks.sbatch
# Needs, besides scripts/hpc/sync_to_hpc.sh (which skips tests/, data/ and .parc/): tests/, data/ and .parc/handoff/W4_INVENTORY.json
# rsync'ed by hand.
#SBATCH --job-name=parc-full-checks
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
export OMP_NUM_THREADS=1
OUT=outputs/hpc_checks_2026-12-03
if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then mv "$OUT" "$OUT.prev.$(date +%s)"; fi
mkdir -p "$OUT"
PY=.venv/bin/python
NODE=(node --disable-warning=THREE_CJS_DEPRECATED --import tsx)
SUMMARY="$OUT/summary.txt"
: > "$SUMMARY"

echo "== pytest tests/ (whole folder)"
$PY -m pytest tests/ -q -p no:cacheprovider -rfE --junitxml="$OUT/pytest_junit.xml" > "$OUT/pytest_all.txt" 2>&1
PYTEST_EXIT=$?
echo "pytest exit $PYTEST_EXIT" | tee -a "$SUMMARY"
tail -1 "$OUT/pytest_all.txt" | tee -a "$SUMMARY"

echo "== canonical race hash"
(cd world && "${NODE[@]}" scripts/parc/verify-race-canonical.ts) > "$OUT/canonical.txt" 2>&1
CANON_EXIT=$?
echo "verify-race-canonical exit $CANON_EXIT" | tee -a "$SUMMARY"
grep -E "^(PASS|FAIL)" "$OUT/canonical.txt" | awk '{print $1}' | sort | uniq -c | tee -a "$SUMMARY"
grep -E "sha256:" "$OUT/canonical.txt" | head -2 | tee -a "$SUMMARY"

echo "== verify-rules-hooks"
(cd world && "${NODE[@]}" scripts/parc/verify-rules-hooks.ts) > "$OUT/verify_rules_hooks.txt" 2>&1
RH_EXIT=$?
echo "verify-rules-hooks exit $RH_EXIT" | tee -a "$SUMMARY"
grep -c "^ok " "$OUT/verify_rules_hooks.txt" | sed 's/^/ok lines: /' | tee -a "$SUMMARY"
grep -c "^FAIL" "$OUT/verify_rules_hooks.txt" | sed 's/^/FAIL lines: /' | tee -a "$SUMMARY"

echo "== verify-lab-targets"
(cd world && "${NODE[@]}" scripts/parc/verify-lab-targets.ts) > "$OUT/verify_lab_targets.txt" 2>&1
LT_EXIT=$?
echo "verify-lab-targets exit $LT_EXIT" | tee -a "$SUMMARY"
grep -c "^ok " "$OUT/verify_lab_targets.txt" | sed 's/^/ok lines: /' | tee -a "$SUMMARY"
grep -c "^FAIL" "$OUT/verify_lab_targets.txt" | sed 's/^/FAIL lines: /' | tee -a "$SUMMARY"

echo "== done" | tee -a "$SUMMARY"
echo finished
