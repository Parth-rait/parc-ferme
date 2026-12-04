#!/bin/bash
# (smoke only) W4 follow-ups: re-run the pit smoke on all six circuits; the full job is w4_followups_job.sbatch. Regenerate the five packs, then W4 pytest + patches test, canonical hash, verify-pit,
# verify-track-pack per circuit, the lap-boundary float audit, and a 2-car 4-lap pit smoke on all six circuits (pit_audit + energy_reconcile).
#   cd ~/f1 && mkdir -p logs && sbatch scripts/hpc/w4_followups_smoke.sbatch      (after scripts/hpc/sync_to_hpc.sh)
#SBATCH --job-name=parc-w4s
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:40:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
export OMP_NUM_THREADS=1
OUT=outputs/w4_hpc/followups
mkdir -p "$OUT"
PY=.venv/bin/python
NODE=(node --disable-warning=THREE_CJS_DEPRECATED --import tsx)
TRACKS="rwanda_official_short monza silverstone spa catalunya spielberg"
echo "job $SLURM_JOB_ID"
for t in $TRACKS; do
  echo "== pit smoke $t"
  D="$OUT/pit_$t"
  [ -e "$D" ] && mv "$D" "$D.prev.$(date +%s)"
  [ -e "$D.verdict.json" ] && mv "$D.verdict.json" "$D.verdict.prev.$(date +%s).json"
  (cd world && "${NODE[@]}" scripts/parc/race-export.ts --track "$t" --laps 4 --cars 2 --seed 1 --car f12026-car --rules-profile rules_2026_v1 \
     --race-events scripted --race-events-file ../config/world/w4_smoke_events.json --pit-plan ../config/world/w4_smoke_pit_plan.json --out-dir "../$D" > "../$OUT/pit_$t.stdout.txt" 2>&1)
  $PY scripts/w3/run_gate.py "$D" "$D.verdict.json" --cars 2 2>&1 | grep -E "energy_reconcile|pit_audit|race_stability" | cut -c1-160
done
echo finished
