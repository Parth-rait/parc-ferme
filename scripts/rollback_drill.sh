#!/usr/bin/env bash
# Rollback drill (Track A, A7). Times how long it takes to go back to a previous version of the stack
# and have it healthy: check out the previous commit in a THROWAWAY git worktree, build and start it
# with docker compose, poll /health through the proxy, print the elapsed seconds, then (optionally)
# bring the current version back. The working tree and its branch are never touched.
#
#   bash scripts/rollback_drill.sh [PREVIOUS_REF]      default: HEAD~1
#   env: PARC_API_PORT (default 8000), DRILL_TIMEOUT_S (default 600), DRILL_RESTORE (default 1: start
#        the current stack again afterwards; set 0 to leave it stopped)
#
# Needs docker compose and a git checkout. Nothing is pushed. It stops the running stack first
# (`docker compose down`), so run it when nobody is using the app. Runs on Linux and Git Bash.
# Writes reports/rollback_drill.txt. Exits 0 only if the previous version became healthy.
set -u
export MSYS_NO_PATHCONV=1

cd "$(dirname "$0")/.."
ROOT=$(pwd)
PREV="${1:-HEAD~1}"
PORT="${PARC_API_PORT:-8000}"
TIMEOUT="${DRILL_TIMEOUT_S:-600}"
REPORT="$ROOT/reports/rollback_drill.txt"
mkdir -p reports
: > "$REPORT"
log() { printf '%s\n' "$*" | tee -a "$REPORT"; }

command -v docker >/dev/null 2>&1 || { echo "docker is not installed"; exit 2; }
docker compose version >/dev/null 2>&1 || { echo "docker compose is not available"; exit 2; }
PREV_SHA=$(git rev-parse --verify "$PREV^{commit}" 2>/dev/null) || { echo "unknown ref: $PREV"; exit 2; }
CUR_SHA=$(git rev-parse HEAD)

log "Parc Ferme rollback drill"
log "UTC time: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
log "Current:  $CUR_SHA"
log "Previous: $PREV_SHA ($PREV)"

WT=$(mktemp -d)/previous
git worktree add --detach "$WT" "$PREV_SHA" >/dev/null 2>&1 || { log "FAIL: could not make a worktree of $PREV_SHA"; exit 1; }
# data/ and reports/ are never committed (the stack mounts them read-only): an override file points
# the previous version's mounts at this checkout's folders instead of copying them.
OVERRIDE="$WT/../drill.override.yaml"
cat > "$OVERRIDE" <<YAML
services:
  app:
    volumes:
      - type: bind
        source: $ROOT/data
        target: /app/data
        read_only: true
      - type: bind
        source: $ROOT/reports
        target: /app/reports
        read_only: true
YAML
# Whatever happens (success, failure, Ctrl-C, kill) the previous version's project is taken down
# (no -v: volumes are kept), the worktree is removed, and, unless DRILL_RESTORE=0, the current stack
# is started again. The trap runs the cleanup once.
STOPPED=0
CLEANED=0
cleanup() {
  [ "$CLEANED" = 1 ] && return
  CLEANED=1
  cd "$ROOT" || true
  (cd "$WT" 2>/dev/null && docker compose -p parc-rollback -f compose.yaml -f "$OVERRIDE" down >>"$REPORT" 2>&1)     || docker compose -p parc-rollback down >>"$REPORT" 2>&1
  git -C "$ROOT" worktree remove --force "$WT" >/dev/null 2>&1
  rm -rf "$(dirname "$WT")"  # the mktemp folder holding the worktree and the override file
  if [ "$STOPPED" = 1 ]; then
    if [ "${DRILL_RESTORE:-1}" = 1 ]; then
      log "Restoring the current version"
      docker compose up -d --build >>"$REPORT" 2>&1 && log "Current version restored" || log "WARNING: restoring the current version failed; run 'make up'"
    else
      log "The previous version is down and the current stack is stopped: run 'make up' to restore it"
    fi
  fi
}
trap cleanup EXIT
trap 'log "Interrupted"; exit 130' INT TERM

START=$(date +%s)
log "Stopping the running stack"
STOPPED=1
docker compose down >>"$REPORT" 2>&1
log "Building and starting the previous version"
if ! (cd "$WT" && docker compose -p parc-rollback -f compose.yaml -f "$OVERRIDE" up -d --build >>"$REPORT" 2>&1); then
  log "FAIL: docker compose up failed for the previous version"
  cleanup  # compose down for parc-rollback, remove the worktree, restore the current stack
  exit 1
fi

# Health check through the proxy on 127.0.0.1, until 200 or the timeout.
health() {
  if command -v curl >/dev/null 2>&1; then curl -s -o /dev/null -m 5 -w '%{http_code}' "http://127.0.0.1:$PORT/health"
  else python -c "import urllib.request as u;print(u.urlopen('http://127.0.0.1:$PORT/health',timeout=5).status)" 2>/dev/null; fi
}
OK=0
while [ $(( $(date +%s) - START )) -lt "$TIMEOUT" ]; do
  [ "$(health)" = "200" ] && { OK=1; break; }
  sleep 2
done
ELAPSED=$(( $(date +%s) - START ))

if [ $OK -eq 1 ]; then
  log "RESULT: PASS, the previous version ($PREV_SHA) answered /health with 200"
  log "ELAPSED_SECONDS: $ELAPSED"
else
  log "RESULT: FAIL, no healthy /health within ${TIMEOUT}s"
  log "ELAPSED_SECONDS: $ELAPSED (timed out)"
fi

# The previous version is taken down, the worktree removed and the current stack restored by the
# EXIT trap (cleanup), so that the same steps run on every path out of the script.
[ $OK -eq 1 ]
