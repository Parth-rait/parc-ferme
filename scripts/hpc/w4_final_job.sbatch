#!/bin/bash
# W4 final integration (2026-12-03) on the cluster: regenerate the Red Bull Ring pack under its new id spielberg_tumftm
# (only that id), check the other packs are untouched, then the World patch tests, the W4 track tests, the canonical race
# hash, verify-track-pack, a 2-car 4-lap pit smoke and the clean-lap tests (every circuit, both cars) on spielberg_tumftm
# and monza. Writes only to a fresh outputs/w4_hpc/final_2026-12-03/ (an old one is moved aside, never deleted).
#   cd ~/f1 && mkdir -p logs && sbatch scripts/hpc/w4_final_job.sbatch
# Needs, besides scripts/hpc/sync_to_hpc.sh: tests/world/, data/sources/tumftm/ and .parc/handoff/W4_INVENTORY.json (rsync'ed by hand).
#SBATCH --job-name=parc-w4-final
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
OUT=outputs/w4_hpc/final_2026-12-03
if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then mv "$OUT" "$OUT.prev.$(date +%s)"; fi
mkdir -p "$OUT"
PY=.venv/bin/python
NODE=(node --disable-warning=THREE_CJS_DEPRECATED --import tsx)
T=spielberg_tumftm
PACKS="rwanda_official_short rwanda_official monza silverstone spa catalunya spielberg"

snap() { for p in $PACKS; do find "world/public/tracks/$p" -type f -print0 2>/dev/null | sort -z | xargs -0 sha256sum; done; }

echo "== packs before"; snap > "$OUT/packs_before.sha256"; wc -l < "$OUT/packs_before.sha256"
echo "== generate $T only"; $PY -m parc.world.track_gen --id "$T" > "$OUT/generate.txt" 2>&1; echo "exit $?"; cut -c1-200 "$OUT/generate.txt" | tail -3
echo "== packs after"; snap > "$OUT/packs_after.sha256"; diff "$OUT/packs_before.sha256" "$OUT/packs_after.sha256" > "$OUT/packs_diff.txt"; echo "diff lines: $(wc -l < "$OUT/packs_diff.txt")"
echo "== other packs changed (must be 0):"; grep -v "tracks/$T/" "$OUT/packs_diff.txt" | grep -c "^[<>]" || true
ls -la "world/public/tracks/$T" | cut -c1-160

echo "== pytest test_world_patches"; $PY -m pytest tests/world/test_world_patches.py -q -p no:cacheprovider 2>&1 | tee "$OUT/pytest_world_patches.txt" | tail -12
echo "== pytest test_w4_tracks"; $PY -m pytest tests/world/test_w4_tracks.py -q -p no:cacheprovider 2>&1 | tee "$OUT/pytest_w4_tracks.txt" | tail -12
echo "== canonical race hash"; (cd world && "${NODE[@]}" scripts/parc/verify-race-canonical.ts) > "$OUT/canonical.txt" 2>&1; echo "exit $?"; grep -E "sha256:|FAIL|citation" "$OUT/canonical.txt" | cut -c1-220 | head -8
for t in $T monza; do
  echo "== verify-track-pack $t"; (cd world && "${NODE[@]}" scripts/parc/verify-track-pack.ts "$t" "$( [ $t = monza ] && echo 5793 || echo 4318 )") > "$OUT/verify_$t.json" 2>&1; echo "exit $?"; tail -1 "$OUT/verify_$t.json" | cut -c1-300
done
for t in $T monza; do
  echo "== pit smoke $t"; D="$OUT/pit_$t"
  (cd world && "${NODE[@]}" scripts/parc/race-export.ts --track "$t" --laps 4 --cars 2 --seed 1 --car f12026-car --rules-profile rules_2026_v1 --race-events scripted --race-events-file ../config/world/w4_smoke_events.json --pit-plan ../config/world/w4_smoke_pit_plan.json --out-dir "../$D") > "$OUT/pit_$t.stdout.txt" 2>&1; echo "exit $?"
  $PY scripts/w3/run_gate.py "$D" "$D.verdict.json" --cars 2 2>&1 | grep -E "energy_reconcile|pit_audit|race_stability" | cut -c1-160
done
echo "== pytest test_w4_world (clean laps, both cars, all circuits)"; $PY -m pytest tests/world/test_w4_world.py -q -p no:cacheprovider 2>&1 | tee "$OUT/pytest_w4_world.txt" | tail -15
mkdir -p "$OUT/clean"
for t in $T monza; do for c in f12026-car lc26; do [ -d "outputs/w4/${t}_${c}" ] && cp -r "outputs/w4/${t}_${c}" "$OUT/clean/"; done; done
echo "== old spielberg clean laps (W4 job 19486, id 'spielberg', for comparison)"; cat outputs/w4_hpc/clean_laps/w4_results.json 2>/dev/null | cut -c1-400 | head -c 1500; echo
echo "== best laps"; for d in "$OUT"/clean/*/; do echo "$(basename "$d"): $(python3 -c "import json,sys;r=json.load(open(sys.argv[1]+'/race.json'));c=r['cars'][0];print('best_ms', min(c['lap_times_ms']) if c['lap_times_ms'] else None, 'incidents', c['incidents'])" "$d" 2>&1 | tail -1)"; done
echo finished
