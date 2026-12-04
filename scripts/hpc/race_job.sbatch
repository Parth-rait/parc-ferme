#!/bin/bash
# One World race + the W3 gate on two CPU cores (rtx partition, no GPU requested). Submit from ~/f1 (so logs/ and outputs/ resolve):
#   cd ~/f1 && mkdir -p logs outputs && NAME=gate58 LAPS=58 CARS=12 SEED=1 sbatch scripts/hpc/race_job.sbatch
# Settings come from environment variables at submit time (sbatch exports them); defaults are the W3 gate run.
# Override resources on the command line when needed, e.g. sbatch --time=02:00:00 --mem=8G ...
# The projection is about 78 min for 12 cars x 58 laps on one core (not measured). The cluster has no cpu partition: CPU work runs on `rtx` without --gres; account general.
#SBATCH --job-name=parc-race
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=03:00:00
#SBATCH --requeue
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -euo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
command -v module >/dev/null 2>&1 && module load node 2>/dev/null || true
export OMP_NUM_THREADS=1  # the race is single-threaded; the second core is headroom for npm/uv/gate

TRACK="${TRACK:-rwanda_official_short}"
CAR="${CAR:-f12026-car}"
LAPS="${LAPS:-58}"
CARS="${CARS:-12}"
SEED="${SEED:-1}"
TRACE_HZ="${TRACE_HZ:-10}"
RULES="${RULES:-rules_2026_v1}"
EVENTS_FILE="${EVENTS_FILE:-config/world/w3_gate_events.json}"
PIT_PLAN="${PIT_PLAN:-config/world/w3_gate_pit_plan.json}"
# FIELD: a field file (e.g. config/world/field_2026.json) replaces the default drivers; TRAFFIC=on adds the traffic-safety speed caps (both default off: every output stays as it was)
FIELD="${FIELD:-}"
TRAFFIC="${TRAFFIC:-off}"
# WRECK_RECOVERY=on: a retired car the World has not taken away is removed from the track after the ASSUMED marshal time (config/world/traffic_safety_defaults.json); default off
WRECK_RECOVERY="${WRECK_RECOVERY:-off}"
# PIT_REPAIR=on: the unscheduled damage stop (needs the pit plan, so W3=on); REPAIR_TYRES=repair_only|repair_plus_tyres picks its tyre policy (default repair_only; only used with PIT_REPAIR=on). Both default off: every output stays as it was
PIT_REPAIR="${PIT_REPAIR:-off}"
REPAIR_TYRES="${REPAIR_TYRES:-}"
EXTRA_ARGS=(--traffic-safety "$TRAFFIC" --wreck-recovery "$WRECK_RECOVERY")
[ "$PIT_REPAIR" = "on" ] && EXTRA_ARGS+=(--pit-repair on)
[ "$PIT_REPAIR" = "on" ] && [ -n "$REPAIR_TYRES" ] && EXTRA_ARGS+=(--repair-tyres "$REPAIR_TYRES")
[ -n "$FIELD" ] && EXTRA_ARGS+=(--field "$FIELD")
# BLUE_FLAGS=on: a lapped car is flagged and gently held below the lapping car on a straight (config/world/blue_flag_defaults.json, ASSUMED); RACECRAFT=on: the AI following-distance / overtake-willingness knobs (config/world/racecraft_defaults.json, ASSUMED). Both default off: every output stays as it was
BLUE_FLAGS="${BLUE_FLAGS:-off}"
RACECRAFT="${RACECRAFT:-off}"
[ "$BLUE_FLAGS" = "on" ] && EXTRA_ARGS+=(--blue-flags on)
[ "$RACECRAFT" = "on" ] && EXTRA_ARGS+=(--racecraft on)
# W3=off runs the same race with no race events and no pit plan (the paired baseline for W3 comparisons)
W3="${W3:-on}"
if [ "$W3" = "off" ]; then W3_ARGS=(--race-events off); else
  W3_ARGS=(--race-events scripted --race-events-file "$F1_DIR/$EVENTS_FILE" --pit-plan "$F1_DIR/$PIT_PLAN"); fi
NAME="${NAME:-race-${SLURM_JOB_ID:-local}}"
OUT="$F1_DIR/outputs/$NAME"

# A finished run (it has manifest.json) is never overwritten. A partial one (a preempted or requeued attempt: QOS general is
# preemptible, PreemptMode requeue) is moved aside, never deleted, and the race starts fresh.
if [ -e "$OUT" ]; then
  if [ -f "$OUT/manifest.json" ]; then echo "race_job: $OUT holds a finished run; this job never overwrites. Pick another NAME." >&2; exit 3; fi
  ASIDE="$OUT.preempted.${SLURM_RESTART_COUNT:-0}"
  n=0; while [ -e "$ASIDE" ]; do n=$((n+1)); ASIDE="$OUT.preempted.${SLURM_RESTART_COUNT:-0}.$n"; done
  mv "$OUT" "$ASIDE"; echo "race_job: partial run moved aside to $ASIDE"
fi
mkdir -p "$F1_DIR/outputs"
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date): $NAME track=$TRACK laps=$LAPS cars=$CARS seed=$SEED"
node --version

( cd world && node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/race-export.ts \
    --track "$TRACK" --car "$CAR" --laps "$LAPS" --cars "$CARS" --seed "$SEED" \
    --rules-profile "$RULES" "${W3_ARGS[@]}" "${EXTRA_ARGS[@]}" --trace-hz "$TRACE_HZ" --progress-laps 5 --out-dir "$OUT" 2>&1 )

uv run --extra lab --extra optim python scripts/w3/run_gate.py "$OUT" "$OUT.verdict.json" --cars "$CARS" || echo "gate verdict is FAIL (see $OUT.verdict.json)"
echo "finished at $(date)"
