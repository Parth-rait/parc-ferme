#!/bin/bash
# W4 checks on the cluster (the owner runs all tests and simulations on the HPC): the World pytest suite including the W4 track
# and clean-lap tests, the canonical race hash, and a 2-car 4-lap pit smoke per circuit with the W3 gate verdict.
#   cd ~/f1 && mkdir -p logs && sbatch scripts/hpc/w4_job.sbatch
# Needs, besides the usual sync (scripts/hpc/sync_to_hpc.sh): tests/, data/sources/tumftm/ and .parc/handoff/W4_INVENTORY.json (rsync'ed by hand).
#SBATCH --job-name=parc-w4
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=02:30:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
export OMP_NUM_THREADS=1
OUT=outputs/w4_hpc
mkdir -p "$OUT"
PY=.venv/bin/python
NODE=(node --disable-warning=THREE_CJS_DEPRECATED --import tsx)

echo "== regenerate packs (deterministic)"; $PY -m parc.world.track_gen | cut -c1-160
echo "== pytest tests/world"; $PY -m pytest tests/world -q -p no:cacheprovider 2>&1 | tee "$OUT/pytest_world.txt" | tail -15
echo "== canonical race hash"; (cd world && "${NODE[@]}" scripts/parc/verify-race-canonical.ts) > "$OUT/canonical.txt" 2>&1; grep -E "dcad55fe|FAIL|failed" "$OUT/canonical.txt" | cut -c1-200 | head -6
for t in rwanda_official_short monza silverstone spa catalunya spielberg; do
  echo "== pit smoke $t"
  D="$OUT/pit_$t"
  [ -e "$D" ] && mv "$D" "$D.prev.$(date +%s)"
  (cd world && "${NODE[@]}" scripts/parc/race-export.ts --track "$t" --laps 4 --cars 2 --seed 1 --car f12026-car --rules-profile rules_2026_v1 \
     --race-events scripted --race-events-file ../config/world/w4_smoke_events.json --pit-plan ../config/world/w4_smoke_pit_plan.json --out-dir "../$D" > "../$OUT/pit_$t.stdout.txt" 2>&1)
  $PY scripts/w3/run_gate.py "$D" "$D.verdict.json" --cars 2 2>&1 | grep -E "energy_reconcile|pit_audit|race_stability" | cut -c1-160
done
echo "== summary"; $PY scripts/w4/summarise.py 2>&1 | tail -8
echo finished
