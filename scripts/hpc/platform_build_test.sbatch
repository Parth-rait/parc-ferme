#!/bin/bash
# Platform (Rust) offline build and tests on a compute node. Crates must already be fetched on the login node:
#   ssh HOST 'cd ~/f1/platform && PATH=$HOME/rust/bin:$PATH cargo fetch'
# Submit from ~/f1 after syncing platform/ and contracts/platform/:
#   ssh HOST 'cd ~/f1 && sbatch --parsable -p rtx -A general scripts/hpc/platform_build_test.sbatch'
# Writes outputs/platform_tests/<jobid>/ (build.txt, test.txt, summary.txt; then the end-to-end files when the
# build and tests pass: trackA_*.log/json, platform_serve.log, systems.json, portal_overview.json, e2e_summary.txt).
# Refuses to overwrite that folder.
#SBATCH --job-name=platform-test
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=00:45:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
export PATH=$HOME/rust/bin:$PATH
export CARGO_BUILD_JOBS=4
# Node-local target: cargo's rlib writes fail on /scratch (Lustre, "Bad address (os error 14)", job 20275).
export CARGO_TARGET_DIR=/tmp/parth.rait.pg26/platform_target_${SLURM_JOB_ID:-local}
export CARGO_TERM_COLOR=never
JOB=${SLURM_JOB_ID:?}
OUT="$HOME/f1/outputs/platform_tests/$JOB"
if [ -e "$OUT" ]; then echo "platform_build_test: $OUT exists; refusing to overwrite" >&2; exit 3; fi
mkdir -p "$OUT" "$CARGO_TARGET_DIR"
echo "job $JOB on $(hostname) at $(date)"
{
  echo "cc: $(cc --version | head -1)"
  echo "cargo: $(cargo --version)"
  echo "rustc: $(rustc --version)"
  echo "target: $CARGO_TARGET_DIR ($(df -h /tmp | tail -1))"
} | tee "$OUT/toolchain.txt"

cd "$HOME/f1/platform" || exit 2
echo "== cargo build --offline"
cargo build --offline > "$OUT/build.txt" 2>&1
BUILD_RC=$?
tail -5 "$OUT/build.txt"

echo "== cargo test --offline --no-fail-fast"
cargo test --offline --no-fail-fast > "$OUT/test.txt" 2>&1
TEST_RC=$?
grep -E '^test result:|Running |FAILED|panicked' "$OUT/test.txt" > "$OUT/summary.txt"
{
  echo "build_rc=$BUILD_RC"
  echo "test_rc=$TEST_RC"
  awk '/^test result:/ {p += $4; f += $6} END {printf "total passed=%d failed=%d\n", p, f}' "$OUT/test.txt"
} | tee -a "$OUT/summary.txt"

# End-to-end: Track A's real FastAPI (the integration copy) answers /health, the platform serves /api/v1/systems
# with PLATFORM_HPC_MODE=local. Read-only; both processes are stopped on exit.
if [ "$BUILD_RC" -eq 0 ] && [ "$TEST_RC" -eq 0 ]; then
  echo "== e2e: Track A API, platform serve, /api/v1/systems"
  PY=${E2E_PY:-$HOME/envs/parc-full/bin/python}
  PLATFORM_BIN="$CARGO_TARGET_DIR/debug/platform"
  free_port() { "$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
  PORT_A=$(free_port)
  PORT_P=$(free_port)
  echo "trackA port $PORT_A, platform port $PORT_P"
  UV_PID=""
  PL_PID=""
  stop_e2e() {
    [ -n "$PL_PID" ] && kill "$PL_PID" 2>/dev/null
    [ -n "$UV_PID" ] && kill "$UV_PID" 2>/dev/null
    wait 2>/dev/null
  }
  trap stop_e2e EXIT
  (cd "$HOME/f1_integration" && PYTHONPATH=src "$PY" -c 'import parc.api.app as a; print("parc.api.app from", a.__file__)') > "$OUT/trackA_import.txt" 2>&1
  (cd "$HOME/f1_integration" && PYTHONPATH=src exec "$PY" -m uvicorn parc.api.app:app --port "$PORT_A") > "$OUT/trackA_uvicorn.log" 2>&1 &
  UV_PID=$!
  for i in $(seq 1 90); do
    curl -fsS --noproxy '*' --max-time 2 "http://127.0.0.1:$PORT_A/health" > "$OUT/trackA_health.json" 2>/dev/null && break
    sleep 1
  done
  echo "trackA /health: $(cat "$OUT/trackA_health.json" 2>/dev/null || echo NO RESPONSE)"

  PLATFORM_PITWALL_URL="http://127.0.0.1:$PORT_A" \
  PLATFORM_HPC_MODE=local \
  PLATFORM_HPC_USER=parth.rait.pg26 \
  PLATFORM_OUTPUTS_DIR="$HOME/f1/outputs" \
  PLATFORM_WORLD_DIR="$HOME/f1/world" \
  PLATFORM_NODE_BIN="$HOME/f1-tools/node/bin/node" \
  PLATFORM_DATABASE_PATH="$CARGO_TARGET_DIR/e2e.sqlite" \
  PLATFORM_BIND_ADDR="127.0.0.1:$PORT_P" \
  "$PLATFORM_BIN" serve > "$OUT/platform_serve.log" 2>&1 &
  PL_PID=$!
  for i in $(seq 1 30); do
    curl -fsS --noproxy '*' --max-time 2 "http://127.0.0.1:$PORT_P/api/v1/health" > /dev/null 2>&1 && break
    sleep 1
  done
  curl -sS --noproxy '*' --max-time 15 "http://127.0.0.1:$PORT_P/api/v1/systems" > "$OUT/systems.json"
  echo "systems curl rc=$?"
  curl -sS --noproxy '*' --max-time 15 "http://127.0.0.1:$PORT_P/api/v1/portal/overview" > "$OUT/portal_overview.json"
  echo "overview curl rc=$?"
  stop_e2e
  trap - EXIT
  "$PY" - "$OUT" > "$OUT/e2e_summary.txt" 2>&1 <<'PYEOF'
import json, sys
out = sys.argv[1]
doc = json.load(open(out + "/systems.json"))
for s in doc["systems"]:
    print(f'{s["id"]:8} {s["state"]:10} last_checked={s["last_checked"]} reason={s["reason"]}')
print("capabilities:", {s["id"]: s["capabilities"] for s in doc["systems"]})
PYEOF
  cat "$OUT/e2e_summary.txt"
else
  echo "e2e skipped: build_rc=$BUILD_RC test_rc=$TEST_RC"
fi
echo "finished at $(date)"
