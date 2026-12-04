#!/bin/bash
# W3 root-cause diagnostic race (2026-12-03): one World race of a named W3 config, with the read-only --diag-* flags of
# world/scripts/parc/diag-w3rc.ts. Mirrors scripts/hpc/race_job.sbatch's arguments; no gate. Never overwrites an existing output.
#   cd ~/f1 && NAME=w3rc_orig_c DIAG="--diag-tick-log on --diag-stop-s 25" CONFIG=orig SEED=1 \
#     sbatch -p rtx -A general --parsable scripts/w3/diag_race_job.sbatch
# CONFIG:
#   orig   the W3 gate as closed (2026-12-02): w3gate_final_s1 args. Racecraft off, blue flags off, pit repair off, the original field.
#   w3c_a  the W3C round's seed-1/2 config (outputs/w3C_A_s*): field_2026_racecraft.json, racecraft on, blue flags on, pit repair on.
#   w3c_b  as w3c_a with config/world/field_2026_spread45.json (outputs/w3C_B_s*).
# DIAG: extra race-export flags (word-split), e.g. "--diag-events on" or "--diag-solo VRS --diag-no-car-contact on".
#SBATCH --job-name=parc-w3rc
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=03:00:00
#SBATCH --requeue
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
echo "start $(date) on $(hostname) TMPDIR=${TMPDIR:-unset}"; df -h /tmp "$HOME" | tail -2
set -euo pipefail
set -x
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
command -v module >/dev/null 2>&1 && module load node 2>/dev/null || true
export OMP_NUM_THREADS=1

TRACK="${TRACK:-rwanda_official_short}"
CAR="${CAR:-f12026-car}"
LAPS="${LAPS:-58}"
CARS="${CARS:-12}"
SEED="${SEED:-1}"
TRACE_HZ="${TRACE_HZ:-10}"
RULES="${RULES:-rules_2026_v1}"
CONFIG="${CONFIG:-orig}"
DIAG="${DIAG:-}"
NAME="${NAME:?NAME is required, e.g. NAME=w3rc_orig_c}"
OUT="$F1_DIR/outputs/$NAME"

case "$CONFIG" in
  orig)  FIELD=""; PIT_PLAN="config/world/w3_gate_pit_plan.json"; RC=off; BF=off; PR=off ;;
  # w3b: outputs/w3B_repair_tyres_s1 config (2026-12-03 check): the original field_2026.json roster with VRS on pole, racecraft
  # and blue flags absent (off), pit repair on, the field2026 pit plan. Use this for the VRS lap-1 question (racecraft OFF).
  w3b)   FIELD="config/world/field_2026.json"; PIT_PLAN="config/world/w3_gate_pit_plan_field2026.json"; RC=off; BF=off; PR=on ;;
  w3c_a) FIELD="config/world/field_2026_racecraft.json"; PIT_PLAN="config/world/w3_gate_pit_plan_field2026.json"; RC=on; BF=on; PR=on ;;
  w3c_b) FIELD="config/world/field_2026_spread45.json"; PIT_PLAN="config/world/w3_gate_pit_plan_field2026.json"; RC=on; BF=on; PR=on ;;
  *) echo "diag_race_job: CONFIG $CONFIG is not orig, w3c_a or w3c_b" >&2; exit 2 ;;
esac

EXTRA_ARGS=(--traffic-safety off --wreck-recovery off)
[ -n "$FIELD" ] && EXTRA_ARGS+=(--field "$FIELD")
[ "$BF" = "on" ] && EXTRA_ARGS+=(--blue-flags on)
[ "$RC" = "on" ] && EXTRA_ARGS+=(--racecraft on)
[ "$PR" = "on" ] && EXTRA_ARGS+=(--pit-repair on)
W3_ARGS=(--race-events scripted --race-events-file "$F1_DIR/config/world/w3_gate_events.json" --pit-plan "$F1_DIR/$PIT_PLAN")
read -r -a DIAG_ARGS <<< "$DIAG"

# A finished run is never overwritten; a partial one is moved aside (never deleted)
if [ -e "$OUT" ]; then
  if [ -f "$OUT/manifest.json" ]; then echo "diag_race_job: $OUT holds a finished run; this job never overwrites. Pick another NAME." >&2; exit 3; fi
  ASIDE="$OUT.preempted.${SLURM_RESTART_COUNT:-0}"
  n=0; while [ -e "$ASIDE" ]; do n=$((n+1)); ASIDE="$OUT.preempted.${SLURM_RESTART_COUNT:-0}.$n"; done
  mv "$OUT" "$ASIDE"; echo "diag_race_job: partial run moved aside to $ASIDE"
fi
mkdir -p "$F1_DIR/outputs"
echo "job ${SLURM_JOB_ID:-none} on $(hostname) at $(date): $NAME config=$CONFIG laps=$LAPS cars=$CARS seed=$SEED diag='$DIAG'"
node --version

( cd world && node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/race-export.ts \
    --track "$TRACK" --car "$CAR" --laps "$LAPS" --cars "$CARS" --seed "$SEED" \
    --rules-profile "$RULES" "${W3_ARGS[@]}" "${EXTRA_ARGS[@]}" "${DIAG_ARGS[@]}" --trace-hz "$TRACE_HZ" --progress-laps 5 --out-dir "$OUT" 2>&1 )

( cd "$OUT" && sha256sum race.json manifest.json 2>/dev/null || true )
echo "finished at $(date)"
