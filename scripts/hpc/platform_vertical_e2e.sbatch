#!/bin/bash
# Registered World GGV -> Lab QSS graph through Rust -> run/job/artifact registration.
# Submit from ~/f1 with `sbatch scripts/hpc/platform_vertical_e2e.sbatch`.
#SBATCH --job-name=platform-e2e
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=00:20:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -euo pipefail

export PATH="$HOME/rust/bin:$HOME/envs/parc-full/bin:$HOME/f1-tools/node/bin:$PATH"
export CARGO_BUILD_JOBS=4
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-/tmp/${USER}/platform_e2e_${SLURM_JOB_ID}}"
export CARGO_TERM_COLOR=never

REPO="${PARC_REPO_DIR:-$HOME/f1}"
OUT="$REPO/outputs/platform_vertical_e2e_${SLURM_JOB_ID}"
PY="$HOME/envs/parc-full/bin/python"
mkdir -p "$OUT" "$CARGO_TARGET_DIR"

free_port() {
  "$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}

PORT_P=$(free_port)
PL_PID=""
cleanup() {
  [ -z "$PL_PID" ] || kill "$PL_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT

echo "Building platform"
cd "$REPO/platform"
if [ "${SKIP_PLATFORM_TESTS:-0}" != "1" ]; then
  cargo test --offline
fi
cargo build --offline
PLATFORM_BIN="$CARGO_TARGET_DIR/debug/platform"

CATALOG_JSON="$REPO/outputs/catalog/catalog.json"
CATALOG_QUERY="limit=1"
if [ ! -s "$CATALOG_JSON" ]; then
  CATALOG_JSON="$OUT/catalog_fixture.json"
  CATALOG_QUERY="milestone=E2E_test&limit=1"
  "$PY" - "$CATALOG_JSON" <<'PY'
import json, sys
json.dump({"root":"e2e_fixture","entries":[{"id":"e2e-catalog-row","milestone":"E2E_test","kind":"test_run","status":"complete","labels":["SYNTHETIC"],"sources":["fixtures/platform_vertical_e2e"],"link":"fixtures/platform_vertical_e2e"}]}, open(sys.argv[1],"w"))
PY
fi

echo "Starting platform API"
PLATFORM_REPO_DIR="$REPO" \
PLATFORM_OUTPUTS_DIR="$REPO/outputs" \
PLATFORM_LAB_PYTHON="$REPO/.venv/bin/python" \
PLATFORM_CATALOG_JSON="$CATALOG_JSON" \
PLATFORM_HPC_MODE=local \
PLATFORM_HPC_USER="$(id -un)" \
PLATFORM_DATABASE_PATH="$OUT/platform.sqlite" \
PLATFORM_BIND_ADDR="127.0.0.1:$PORT_P" \
"$PLATFORM_BIN" serve > "$OUT/platform.log" 2>&1 &
PL_PID=$!
PL_URL="http://127.0.0.1:$PORT_P"
for _ in $(seq 1 30); do
  if curl -fsS --noproxy '*' --max-time 2 "$PL_URL/api/v1/health" > /dev/null; then break; fi
  sleep 1
done

curl -fsS --noproxy '*' --max-time 5 "$PL_URL/api/v1/lab/catalog?$CATALOG_QUERY" > "$OUT/catalog_response.json"
"$PY" - "$OUT/catalog_response.json" "$CATALOG_JSON" <<'PY'
import json, sys
body=json.load(open(sys.argv[1]))
assert body["available"] and body["total"] > 0
assert len(body["entries"]) == 1 and body["entries"][0].get("id")
print(f"catalog API: connected; {body['total']} entries; source={sys.argv[2]}")
PY

"$PY" - "$OUT/request.json" "$PL_URL" <<'PY'
import json, secrets, sys, time
import urllib.request
destination, base = sys.argv[1:]
with urllib.request.urlopen(base + "/api/v1/lab/graphs", timeout=10) as response:
    catalog = json.load(response)
graph = next(item for item in catalog["graphs"] if item["graph_id"] == "world_ggv_to_qss")
parameters = {name: definition["default"] for name, definition in graph["parameters"].items()}
alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
bits = (int(time.time() * 1000) << 80) | int.from_bytes(secrets.token_bytes(10), "big")
ulid = "".join(alphabet[(bits >> (5 * i)) & 31] for i in range(25, -1, -1))
request = {
  "target_system": "lab",
  "run_request": {
    "schema_version": "1.0", "request_id": "req_" + ulid,
    "run_id": {"value": None, "reason": "Minted by platform"},
    "external_refs": {}, "kind": graph["kind"],
    "engine": {"name": graph["engine"], "version": "1"}, "fidelity": graph["fidelity"],
    "mode": "NOT_APPLICABLE",
    "cut": {"mode": "NOT_APPLICABLE", "event_id": None, "session_id": None, "lap_number": None},
    "scenario": {"track_id": None, "laps": None, "cars": None, "track_length_m": 1200,
      "native_argv": [], "native_request": {"program": graph["graph_id"], "graph_id": graph["graph_id"], "graph_version": graph["version"], "parameters": parameters}},
    "configuration": catalog["configuration"],
    "inputs": [{key: item[key] for key in ("relpath", "sha256", "size_bytes", "media_type")} for item in catalog["input_artifacts"]],
    "execution": {"seed": 0, "replicate_count": 1, "max_runtime_s": 120,
      "resource_profile": "local-small", "output_profile": "summary"},
    "solver": {"name": "qss", "version": "1", "options": {"integrator": parameters["integrator"]}},
    "world_commit": {"value": None, "reason": "Source commit is pinned by the World GGV input."},
    "parent_run_id": {"value": None, "reason": "No parent run"},
    "created_at_utc": None, "notes": "Registered World GGV → Lab envelope → QSS graph; the track line is explicitly synthetic."
  }
}
with open(destination, "w", encoding="utf-8") as output:
    json.dump(request, output)
PY

IDEMPOTENCY_KEY="platform-e2e-${SLURM_JOB_ID}"
curl -fsS --noproxy '*' --max-time 10 -X POST "$PL_URL/api/v1/runs" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $IDEMPOTENCY_KEY" \
  --data-binary "@$OUT/request.json" > "$OUT/submission.json"
curl -fsS --noproxy '*' --max-time 10 -X POST "$PL_URL/api/v1/runs" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $IDEMPOTENCY_KEY" \
  --data-binary "@$OUT/request.json" > "$OUT/replay.json"

RUN_ID=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["run_id"])' "$OUT/submission.json")
JOB_ID=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["job_id"])' "$OUT/submission.json")
"$PY" - "$OUT" "$PL_URL" "$RUN_ID" "$JOB_ID" "$REPO" <<'PY'
import hashlib, json, pathlib, sys, time, urllib.request
out, base, run_id, job_id, repo = sys.argv[1:]
def get(path):
    with urllib.request.urlopen(base + path, timeout=10) as response:
        return json.load(response)
for _ in range(120):
    run = get("/api/v1/runs/" + run_id)
    state = run["status"]["execution"]
    if state in ("SUCCEEDED", "FAILED"):
        break
    time.sleep(1)
assert state == "SUCCEEDED", f"first run finished as {state}: {run}"
assert run["status"]["assessment"] == "UNKNOWN"
assert run["status"]["verdict"] == "NOT_REVIEWED"
assert "MODELLED" in run["provenance"]["evidence_class"]
assert "SYNTHETIC" in run["provenance"]["evidence_class"]
artifacts = get("/api/v1/runs/" + run_id + "/artifacts")["artifacts"]
assert len(artifacts) == 1
artifact = artifacts[0]
registered = get("/api/v1/artifacts/" + artifact["artifact_id"])
actual_hash = hashlib.sha256((pathlib.Path(repo) / "outputs" / artifact["relpath"]).read_bytes()).hexdigest()
assert registered["sha256"] == artifact["sha256"] == "sha256:" + actual_hash
job = get("/api/v1/jobs/" + job_id)
assert job["state"] == "SUCCEEDED"
json.dump(run, open(pathlib.Path(out) / "run_record.json", "w"), indent=2)
json.dump({"artifact": artifact, "manifest": registered},
          open(pathlib.Path(out) / "artifact_manifest.json", "w"), indent=2)
print(json.dumps({"run_id": run_id, "job_id": job_id, "execution": state,
                  "artifact_sha256": artifact["sha256"], "stage": "first run verified"}, indent=2))
PY
"$PY" - "$OUT/request.json" "$OUT/reproduce_request.json" <<'PY'
import json, secrets, sys, time
source, destination = sys.argv[1:]
request = json.load(open(source))
alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
bits = (int(time.time() * 1000) << 80) | int.from_bytes(secrets.token_bytes(10), "big")
request["run_request"]["request_id"] = "req_" + "".join(
    alphabet[(bits >> (5 * i)) & 31] for i in range(25, -1, -1)
)
json.dump(request, open(destination, "w"))
PY
REPRODUCTION_HTTP_STATUS=$(curl -sS --noproxy '*' --max-time 10 \
  -o "$OUT/reproduction_submission.json" -w '%{http_code}' -X POST "$PL_URL/api/v1/runs" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: platform-e2e-reproduce-${SLURM_JOB_ID}" \
  --data-binary "@$OUT/reproduce_request.json")
if [ "$REPRODUCTION_HTTP_STATUS" != "202" ]; then
  echo "Independent reproduction submission returned HTTP $REPRODUCTION_HTTP_STATUS"
  cat "$OUT/reproduction_submission.json"
  exit 1
fi

"$PY" - "$OUT" "$PL_URL" "$RUN_ID" "$JOB_ID" "$REPO" <<'PY'
import hashlib, json, pathlib, sys, time, urllib.request
out, base, run_id, job_id, repo = sys.argv[1:]
def get(path):
    with urllib.request.urlopen(base + path, timeout=10) as response:
        return json.load(response)
for _ in range(120):
    run = get("/api/v1/runs/" + run_id)
    state = run["status"]["execution"]
    if state in ("SUCCEEDED", "FAILED"):
        break
    time.sleep(1)
assert state == "SUCCEEDED", f"run finished as {state}: {run}"
assert run["status"]["assessment"] == "UNKNOWN"
assert run["status"]["verdict"] == "NOT_REVIEWED"
assert "MODELLED" in run["provenance"]["evidence_class"]
assert "SYNTHETIC" in run["provenance"]["evidence_class"]
assert run["kind"] == "lab_qss"
saved_request = json.load(open(pathlib.Path(out) / "request.json"))["run_request"]
assert run["parameters"]["graph_id"] == saved_request["scenario"]["native_request"]["graph_id"]
assert run["parameters"]["graph_version"] == saved_request["scenario"]["native_request"]["graph_version"]
for name, expected_hash in saved_request["configuration"].items():
    assert run["config_inputs"][name]["hash"] == expected_hash
for expected_input in saved_request["inputs"]:
    assert any(item["relpath"] == expected_input["relpath"] and
               item["sha256"] == expected_input["sha256"] for item in run["inputs"])
artifacts = get("/api/v1/runs/" + run_id + "/artifacts")["artifacts"]
assert len(artifacts) == 1
artifact = artifacts[0]
registered = get("/api/v1/artifacts/" + artifact["artifact_id"])
assert registered["sha256"] == artifact["sha256"]
assert registered["content"]["graph_id"] == "world_ggv_to_qss"
assert registered["content"]["outputs"]["lap_time_s"] > 0
actual_hash = hashlib.sha256((pathlib.Path(repo) / "outputs" / artifact["relpath"]).read_bytes()).hexdigest()
assert "sha256:" + actual_hash == artifact["sha256"]
job = get("/api/v1/jobs/" + job_id)
assert job["state"] == "SUCCEEDED"
replay = json.load(open(pathlib.Path(out) / "replay.json"))
assert replay["run_id"] == run_id and replay["job_id"] == job_id
reproduction_submission = json.load(open(pathlib.Path(out) / "reproduction_submission.json"))
reproduction_run_id = reproduction_submission["run_id"]
reproduction_job_id = reproduction_submission["job_id"]
for _ in range(120):
    reproduction_run = get("/api/v1/runs/" + reproduction_run_id)
    reproduction_state = reproduction_run["status"]["execution"]
    if reproduction_state in ("SUCCEEDED", "FAILED"):
        break
    time.sleep(1)
assert reproduction_state == "SUCCEEDED", f"reproduction finished as {reproduction_state}: {reproduction_run}"
reproduction_artifacts = get("/api/v1/runs/" + reproduction_run_id + "/artifacts")["artifacts"]
assert len(reproduction_artifacts) == 1
reproduction_artifact = reproduction_artifacts[0]
assert reproduction_artifact["sha256"] == artifact["sha256"], "saved graph configuration did not reproduce identical artifact bytes"
reproduction_registered = get("/api/v1/artifacts/" + reproduction_artifact["artifact_id"])
assert reproduction_registered["sha256"] == reproduction_artifact["sha256"]
reproduction_hash = hashlib.sha256((pathlib.Path(repo) / "outputs" / reproduction_artifact["relpath"]).read_bytes()).hexdigest()
assert "sha256:" + reproduction_hash == reproduction_artifact["sha256"]
assert reproduction_registered["content"]["outputs"] == registered["content"]["outputs"]
reproduction_job = get("/api/v1/jobs/" + reproduction_job_id)
assert reproduction_job["state"] == "SUCCEEDED"
json.dump({"run_id": run_id, "job_id": job_id,
           "execution": state, "assessment": run["status"]["assessment"], "verdict": run["status"]["verdict"],
           "provenance": run["provenance"], "artifact": artifact,
           "result": registered["content"]["outputs"],
           "reproduction_run_id": reproduction_run_id,
           "reproduction_job_id": reproduction_job_id,
           "reproduction_artifact_sha256": reproduction_artifact["sha256"]},
          open(pathlib.Path(out) / "summary.json", "w"), indent=2)
print(json.dumps({"run_id": run_id, "job_id": job_id, "execution": state,
                  "artifact_sha256": artifact["sha256"], "result": registered["content"]["outputs"],
                  "provenance": run["provenance"], "reproduction_run_id": reproduction_run_id,
                  "reproduction_artifact_sha256": reproduction_artifact["sha256"]}, indent=2))
PY
echo "E2E evidence: $OUT"
