#!/usr/bin/env bash
# Seal check (Track A, A6, D51). Tries to reach the outside from the APP container, using the
# container's own python. Every external attempt must be BLOCKED (and nothing else: a python error
# is not a block). A negative self-test runs the same probe on an open bridge and must see it
# succeed. Positive controls must PASS, and no published port may be bound to anything but 127.0.0.1. Writes reports/seal_check.txt, exits 0 only
# on PASS. Nothing is hidden: every attempt and its message is written to the report.
#
# Needs the stack up (`make up`). Runs on Linux and on Git Bash for Windows.
set -u
export MSYS_NO_PATHCONV=1   # Git Bash: do not rewrite container paths

cd "$(dirname "$0")/.."
REPORT=reports/seal_check.txt
mkdir -p reports
: > "$REPORT"
FAILED=0

log() { printf '%s\n' "$*" | tee -a "$REPORT"; }

log "Parc Ferme seal check"
log "UTC time: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
log "Docker: $(docker --version 2>&1)"
log "Run from: docker compose exec -T app (the app container, not the proxy)"
log ""

if ! docker compose exec -T app python -c "print('app container reachable')" >>"$REPORT" 2>&1; then
  log "FAIL: the app container is not running. Start the stack with: make up"
  log "RESULT: FAIL"
  exit 1
fi

APP_CID=$(docker compose ps -q app 2>/dev/null)
APP_IMAGE=$(docker inspect -f '{{.Image}}' "$APP_CID" 2>/dev/null)
PROJECT=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$APP_CID" 2>/dev/null)

# The probe: ONE program for every attempt, run with the container's own python. It reports what
# happened, by exit code, never by "non-zero":
#   exit 0  "REACHED: ..."       something answered (a connection, an HTTP reply of any status, a TLS
#                                handshake, a refusal, a DNS answer): the seal is broken
#   exit 1  "BLOCKED: <Class>"   only URLError / OSError / timeout: no route, no name, no answer
#   exit 2  "PROBE-ERROR: ..."   anything else (an import or quoting error, a bug): never counted as blocked
# An HTTPError means a server answered, so it is REACHED. A refused connection and a TLS error mean
# a host answered, so they are REACHED too.
PROBE='import socket, ssl, sys, urllib.error, urllib.request
def reached(why):
    print("REACHED: " + why); sys.exit(0)
def blocked(e):
    print("BLOCKED: " + type(e).__name__ + " errno=" + str(getattr(e, "errno", None)) + ": " + str(e)); sys.exit(1)
kind = sys.argv[1]
try:
    if kind == "http":
        ctx = ssl._create_unverified_context()  # a probe: an IP literal has no matching certificate
        r = urllib.request.urlopen(sys.argv[2], timeout=6, context=ctx)
        reached("HTTP " + str(r.status))
    elif kind == "tcp":
        s = socket.create_connection((sys.argv[2], int(sys.argv[3])), timeout=6)
        s.close()
        reached("TCP connected to " + sys.argv[2] + ":" + sys.argv[3])
    elif kind == "dns":
        socket.setdefaulttimeout(6)
        reached("resolved " + sys.argv[2] + " to " + str(socket.getaddrinfo(sys.argv[2], 443)[0][4][0]))
    else:
        raise ValueError("unknown probe kind")
except SystemExit:
    raise
except urllib.error.HTTPError as e:
    reached("HTTPError " + str(e.code) + " (a server answered)")
except ssl.SSLError as e:
    reached("TLS error after connecting (" + type(e).__name__ + ")")
except (urllib.error.URLError, OSError) as e:
    inner = getattr(e, "reason", e)
    if isinstance(inner, ssl.SSLError):
        reached("TLS error after connecting (" + type(inner).__name__ + ")")
    if isinstance(inner, ConnectionRefusedError) or isinstance(e, ConnectionRefusedError):
        reached("connection refused (a host answered with a reset)")
    blocked(inner if isinstance(inner, OSError) else e)
except BaseException as e:
    print("PROBE-ERROR: " + type(e).__name__ + ": " + str(e)); sys.exit(2)
'

# Each external attempt: label, kind, args...
ATTEMPTS=(
  "HTTPS GET https://example.com (name resolution and TCP)|http|https://example.com"
  "HTTPS GET https://8.8.8.8:443 (raw IP, no DNS; example.com no longer answers on its old literal)|http|https://8.8.8.8:443"
  "HTTPS GET https://1.1.1.1:443 (raw IP, no DNS)|http|https://1.1.1.1:443"
  "TCP connect 1.1.1.1:443 (raw IP)|tcp|1.1.1.1|443"
  "TCP connect 1.1.1.1:53 (raw IP)|tcp|1.1.1.1|53"
  "DNS lookup of an external name (example.com)|dns|example.com"
  "TCP connect to the Docker host (host.docker.internal:11434, the host's Ollama)|tcp|host.docker.internal|11434"
)

# probe_run <where> <args...>: runs the probe where=app (the app container) or where=bridge (a one-off
# container on the default bridge). Sets OUT, RC and VERDICT (BLOCKED, REACHED or ERROR).
probe_run() {
  local where="$1"; shift
  if [ "$where" = app ]; then
    OUT=$(docker compose exec -T app python -c "$PROBE" "$@" 2>&1); RC=$?
  else
    OUT=$(docker run --rm --pull never "$APP_IMAGE" python -c "$PROBE" "$@" 2>&1); RC=$?
  fi
  local last; last=$(printf '%s' "$OUT" | tail -n 1)
  # The exit code AND the marker must agree; anything else (docker failed, python failed) is an ERROR.
  if   [ $RC -eq 1 ] && [ "${last#BLOCKED: }" != "$last" ]; then VERDICT=BLOCKED
  elif [ $RC -eq 0 ] && [ "${last#REACHED: }" != "$last" ]; then VERDICT=REACHED
  else VERDICT=ERROR; fi
}

log "--- External attempts from the app container (each must be BLOCKED) ---"
for a in "${ATTEMPTS[@]}"; do
  IFS='|' read -r label kind arg1 arg2 <<<"$a"
  probe_run app "$kind" $arg1 ${arg2:-}
  log "EXTERNAL ATTEMPT: $label"
  case $VERDICT in
    BLOCKED) log "  RESULT: blocked as required (python exit $RC, $(printf '%s' "$OUT" | tail -n 1))" ;;
    REACHED) log "  RESULT: REACHED, THE SEAL IS BROKEN (python exit $RC, $(printf '%s' "$OUT" | tail -n 1))"; FAILED=1 ;;
    *)       log "  RESULT: ERROR, neither blocked nor reached, counted as a failure (python exit $RC): $(printf '%s' "$OUT" | tail -n 3 | tr '\n' ' ')"; FAILED=1 ;;
  esac
done

log ""
log "--- Negative self-test: the SAME probe and targets from a one-off container of the app image on the"
log "    default Docker bridge (an open network). Every attempt must be REACHED here, or the probe cannot"
log "    be trusted to see an open path. If the host itself has no route out, the result is INCONCLUSIVE."
N_REACHED=0; N_BLOCKED=0; N_ERROR=0
for a in "${ATTEMPTS[@]}"; do
  IFS='|' read -r label kind arg1 arg2 <<<"$a"
  if [ "$kind" = tcp ] && [ "$arg1" = host.docker.internal ]; then
    OUT=$(docker run --rm --pull never --add-host host.docker.internal:host-gateway "$APP_IMAGE" python -c "$PROBE" "$kind" $arg1 ${arg2:-} 2>&1); RC=$?
    last=$(printf '%s' "$OUT" | tail -n 1)
    if [ $RC -eq 1 ] && [ "${last#BLOCKED: }" != "$last" ]; then VERDICT=BLOCKED
    elif [ $RC -eq 0 ] && [ "${last#REACHED: }" != "$last" ]; then VERDICT=REACHED
    else VERDICT=ERROR; fi
  else
    probe_run bridge "$kind" $arg1 ${arg2:-}
  fi
  log "  [bridge] $label: $VERDICT (python exit $RC, $(printf '%s' "$OUT" | tail -n 1))"
  case $VERDICT in REACHED) N_REACHED=$((N_REACHED+1)) ;; BLOCKED) N_BLOCKED=$((N_BLOCKED+1)) ;; *) N_ERROR=$((N_ERROR+1)) ;; esac
done
if [ $N_ERROR -gt 0 ]; then log "SELF-TEST: FAIL ($N_ERROR attempts errored: the probe or the one-off container is broken)"; FAILED=1
elif [ $N_BLOCKED -eq 0 ]; then log "SELF-TEST: PASS (all $N_REACHED attempts REACHED on the open bridge: the probe does see an open path)"
elif [ $N_REACHED -eq 0 ]; then log "SELF-TEST: INCONCLUSIVE (all attempts blocked on the bridge too: this host has no route out, so the probe was not shown to succeed anywhere)"
else log "SELF-TEST: FAIL ($N_REACHED reached, $N_BLOCKED blocked on the open bridge: some target is dead or the probe is wrong, so its block above proves nothing)"; FAILED=1; fi

log ""
log "--- Positive controls (each must pass, or the failures above prove nothing) ---"
out=$(docker compose exec -T app python -c "
import urllib.request,sys
try:
    r = urllib.request.urlopen('http://model:11434/api/version', timeout=10); print('HTTP', r.status, r.read().decode()[:120]); sys.exit(0)
except Exception as e:
    print(type(e).__name__ + ': ' + str(e)); sys.exit(1)" 2>&1); rc=$?
if [ $rc -eq 0 ]; then log "CONTROL app -> http://model:11434/api/version: PASS  ($out)"; else log "CONTROL app -> model:11434: FAIL  ($out)"; FAILED=1; fi

out=$(docker compose exec -T app python -c "
import urllib.request,sys
try:
    r = urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=10); print('HTTP', r.status, r.read().decode()[:120]); sys.exit(0)
except Exception as e:
    print(type(e).__name__ + ': ' + str(e)); sys.exit(1)" 2>&1); rc=$?
if [ $rc -eq 0 ]; then log "CONTROL app serves its own /health inside the container: PASS  ($out)"; else log "CONTROL app /health inside container: FAIL  ($out)"; FAILED=1; fi

# From the host, through the proxy, on 127.0.0.1.
host_get() { # url -> prints "HTTP code"; curl, else python. Host-side: path conversion stays on.
  unset MSYS_NO_PATHCONV
  if command -v curl >/dev/null 2>&1; then curl -s -o /dev/null -m 10 -w 'HTTP %{http_code}' "$1"
  else python -c "import urllib.request,sys; print('HTTP', urllib.request.urlopen(sys.argv[1], timeout=10).status)" "$1"; fi
}
out=$( (host_get http://127.0.0.1:${PARC_API_PORT:-8000}/health) 2>&1); rc=$?
if [ $rc -eq 0 ] && [ "${out#HTTP 200}" != "$out" ]; then log "CONTROL host http://127.0.0.1:${PARC_API_PORT:-8000}/health via proxy: PASS  ($out)"; else log "CONTROL host http://127.0.0.1:${PARC_API_PORT:-8000}/health via proxy: FAIL  ($out)"; FAILED=1; fi
out=$( (host_get http://127.0.0.1:${PARC_UI_PORT:-5173}/) 2>&1); rc=$?
if [ $rc -eq 0 ] && [ "${out#HTTP 200}" != "$out" ]; then log "CONTROL host http://127.0.0.1:${PARC_UI_PORT:-5173}/ (UI) via proxy: PASS  ($out)"; else log "CONTROL host http://127.0.0.1:${PARC_UI_PORT:-5173}/ via proxy: FAIL  ($out)"; FAILED=1; fi

log ""
log "--- Published ports (every one must be bound to 127.0.0.1 only) ---"
PS=$(docker compose ps --format '{{.Service}} {{.Ports}}' 2>&1)
log "$PS"
BAD=$(printf '%s\n' "$PS" | grep -oE '(0\.0\.0\.0|\[::\]|:::)[:0-9]*->[0-9]+/tcp' || true)
PUBLISHED=$(printf '%s\n' "$PS" | grep -oE '127\.0\.0\.1:[0-9]+->[0-9]+/tcp' | sort -u || true)
if [ -n "$BAD" ]; then log "PORTS: FAIL, bound to a wildcard address: $BAD"; FAILED=1
elif [ -z "$PUBLISHED" ]; then log "PORTS: FAIL, no 127.0.0.1 port found (is the proxy up?)"; FAILED=1
else log "PORTS: PASS  ($(printf '%s' "$PUBLISHED" | tr '\n' ' '))"; fi
# Only the proxy may publish anything.
OTHERS=$(printf '%s\n' "$PS" | grep -E '[0-9]+->[0-9]+/tcp' | grep -v '^proxy ' || true)
if [ -n "$OTHERS" ]; then log "PORTS: FAIL, a service other than proxy publishes a port: $OTHERS"; FAILED=1; else log "PORTS: PASS, only the proxy publishes ports"; fi

log ""
log "--- Network facts (asserted, not only logged) ---"
net_of() { docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$1" 2>&1 | xargs; }
for s in app model ui proxy; do
  cid=$(docker compose ps -q $s 2>/dev/null)
  [ -n "$cid" ] || { log "NETWORKS: FAIL, service $s is not running"; FAILED=1; continue; }
  nets=$(net_of "$cid")
  case $s in
    proxy) want="${PROJECT}_edge ${PROJECT}_internal" ;;
    *)     want="${PROJECT}_internal" ;;
  esac
  sorted=$(printf '%s
' $nets | sort | xargs)
  if [ "$sorted" = "$want" ]; then log "NETWORKS: PASS, $s is on exactly: $sorted"
  else log "NETWORKS: FAIL, $s is on '$sorted', expected exactly '$want'"; FAILED=1; fi
done
INTERNAL_NET="${PROJECT}_internal"
internal=$(docker network inspect -f '{{.Internal}}' "$INTERNAL_NET" 2>&1)
if [ "$internal" = true ]; then log "NETWORKS: PASS, $INTERNAL_NET has internal=true"
else log "NETWORKS: FAIL, $INTERNAL_NET internal=$internal (must be true)"; FAILED=1; fi
edge=$(docker network inspect -f '{{.Internal}}' "${PROJECT}_edge" 2>&1)
log "network ${PROJECT}_edge internal=$edge (the proxy's inbound-only network; only the proxy is on it)"

log ""
if [ $FAILED -eq 0 ]; then log "RESULT: PASS (every external attempt failed, every control passed)"; exit 0
else log "RESULT: FAIL"; exit 1; fi
