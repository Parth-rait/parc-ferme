#!/bin/bash
# W4 follow-ups 2026-12-03 on the cluster: regenerate the five packs, then W4 pytest + patches test, canonical hash, verify-pit,
# verify-track-pack per circuit, the lap-boundary float audit, and a 2-car 4-lap pit smoke on all six circuits (pit_audit + energy_reconcile).
#   cd ~/f1 && mkdir -p logs && sbatch scripts/hpc/w4_followups_job.sbatch      (after scripts/hpc/sync_to_hpc.sh)
#SBATCH --job-name=parc-w4f
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:30:00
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
echo "== regenerate packs (deterministic)"; $PY -m parc.world.track_gen | cut -c1-120
echo "== pytest W4 + patches"; $PY -m pytest tests/world/test_w4_tracks.py tests/world/test_w4_world.py tests/world/test_world_patches.py -q -p no:cacheprovider 2>&1 | tee "$OUT/pytest_w4.txt" | tail -12
echo "== canonical race hash"; (cd world && "${NODE[@]}" scripts/parc/verify-race-canonical.ts) > "$OUT/canonical.txt" 2>&1; grep -E "dcad55fe|FAIL|failed" "$OUT/canonical.txt" | cut -c1-200 | head -6
echo "== canonical race, default arguments (seed 1, 5 laps, 5 cars, rwanda_official_short): must stay dcad55fe..."
STAMP=$(date +%s)
(cd world && "${NODE[@]}" scripts/parc/race-canonical.ts --out "../$OUT/canonical_default.$STAMP.json" --audit-out "../$OUT/canonical_default.$STAMP.audit.json" 2>&1 | tail -2) | tee "$OUT/canonical_default.$STAMP.txt"
echo "== ASSETS rows dry run on a scratch copy (ASSETS.md itself is not edited)"
$PY - <<PYEOF 2>&1 | tee "$OUT/assets_dry_run.txt"
import shutil, tempfile
from pathlib import Path
from tests.world.test_world_notices import assets_problems
w = Path(tempfile.mkdtemp()) / "world"; w.mkdir()
(w / "public").symlink_to(Path("world/public").resolve())
rows = [l for l in Path(".parc/handoff/PROPOSED_ASSETS_ROWS.txt").read_text(encoding="utf-8").splitlines() if l.startswith("| ")]
(w / "ASSETS.md").write_text(Path("world/ASSETS.md").read_text(encoding="utf-8").rstrip("\n") + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
print("rows added:", len(rows)); print("problems after adding the rows:", assets_problems(w))
PYEOF
echo "== verify-pit"; (cd world && "${NODE[@]}" scripts/parc/verify-pit.ts) > "$OUT/verify_pit.txt" 2>&1; tail -3 "$OUT/verify_pit.txt"; grep -c FAIL "$OUT/verify_pit.txt"
echo "== lap boundary float audit"; (cd world && "${NODE[@]}" scripts/parc/audit-lap-boundary.ts) > "$OUT/lap_boundary_audit.json" 2>&1; cut -c1-1200 "$OUT/lap_boundary_audit.json"
for t in monza silverstone spa catalunya spielberg; do
  (cd world && "${NODE[@]}" scripts/parc/verify-track-pack.ts "$t") > "$OUT/pack_$t.json" 2>&1; echo "pack $t: $(grep -o '"ok":[a-z]*' "$OUT/pack_$t.json" | head -1)"
done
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
