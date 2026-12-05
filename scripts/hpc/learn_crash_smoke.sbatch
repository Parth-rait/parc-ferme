#!/bin/bash
# EXPERIMENTAL learn-crash SMOKE (one job, 4 cores, <=45 min): the required canonical hash check, the race-export edit checks,
# and timed single episodes that size scripts/hpc/learn_crash.sbatch. Submit from ~/f1:
#   cd ~/f1 && sbatch -p rtx -A general scripts/hpc/learn_crash_smoke.sbatch
#SBATCH --job-name=parc-learn-smoke
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=00:45:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -euo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
command -v module >/dev/null 2>&1 && module load node 2>/dev/null || true
export OMP_NUM_THREADS=1
NODE=(node --disable-warning=THREE_CJS_DEPRECATED --import tsx)
OUT="$F1_DIR/outputs/learn/crash_2026-12-04/smoke"
if [ -f "$OUT/SMOKE_DONE" ]; then echo "smoke already done: $OUT" >&2; exit 3; fi
mkdir -p "$OUT"
echo "smoke job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"

# 1. the required canonical hash (linux-x86_64 seed1 is a484ec01...)
( cd world && "${NODE[@]}" scripts/parc/verify-race-canonical.ts ) > "$OUT/verify_race_canonical.txt" 2>&1 || true
grep -q 'sha256:a484ec01' "$OUT/verify_race_canonical.txt" && echo "CANONICAL_HASH_OK" || { echo "CANONICAL_HASH_MISSING: see $OUT/verify_race_canonical.txt" >&2; exit 4; }

# 2. race-export's own read-only check (reported, not a gate here)
( cd world && timeout 1200 "${NODE[@]}" scripts/parc/verify-race-export.ts ) > "$OUT/verify_race_export.txt" 2>&1 || echo "verify-race-export exit $? (see file)"

race() { # tag track laps seed extra...
  local tag=$1 trk=$2 laps=$3 seed=$4; shift 4
  local t0=$(date +%s)
  ( cd world && "${NODE[@]}" scripts/parc/race-export.ts --track "$trk" --car f12026-car --laps "$laps" --cars 12 --seed "$seed" \
      --damage reduced --rules-profile rules_2026_v1 --race-events off --traffic-safety off --trace-hz 0.01 \
      --out-dir "$OUT/$tag" "$@" ) > "$OUT/$tag.log" 2>&1
  echo "$tag wall_s=$(( $(date +%s) - t0 ))"
}
KNOB="$F1_DIR/config/world/racecraft_defaults.json"

# 3. identity check: --racecraft-file with the default file must give the same race.json as the default
race on_default rwanda_official_short 3 1001 --racecraft on
race on_file    rwanda_official_short 3 1001 --racecraft on --racecraft-file "$KNOB"
cmp "$OUT/on_default/race.json" "$OUT/on_file/race.json" && echo "IDENTITY_OK race.json identical" || echo "IDENTITY_DIFF"
# 4. timing: racecraft off, and the held-out circuit with racecraft off
race off_1001 rwanda_official_short 3 1001 --racecraft off
race off_monza_2001 monza 3 2001 --racecraft off
race on_1001_monza rwanda_official_short 3 1001 --racecraft on --racecraft-file "$KNOB"
grep -c . "$OUT/off_monza_2001/race.json" >/dev/null && echo "monza episode ok"
touch "$OUT/SMOKE_DONE"
echo "smoke finished at $(date)"
