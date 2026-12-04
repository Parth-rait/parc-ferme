#!/bin/bash
# W6 corpus shard: the 378 races of `plan --phase full`, split into 6 shards by W6_SHARD (0..5). One job per shard:
#   cd ~/f1 && mkdir -p logs && sbatch -p rtx -A general --export=ALL,W6_SHARD=0 scripts/hpc/w6_corpus_job.sbatch
# Runs 16 races at a time, one core each (OMP_NUM_THREADS=1). Races are queued by tier: baseline cell first,
# then the one-factor cells, then the C1/C2 grids, then C3. Raw output goes to scratch and is never deleted.
# Each trace also gets a lossless gzip beside it (gzip -c; round trip checked by sha256). Summaries (everything
# except traces) are copied to home with --skip-old-files. A run dir with w6_run.json is skipped by the runner.
# Shard 0 also re-runs 2 races into REPRO for the reproducibility check. CPU only.
#SBATCH --job-name=parc-w6c
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=16
#SBATCH --mem=24G
#SBATCH --time=11:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
command -v module >/dev/null 2>&1 && module load node 2>/dev/null || true
export OMP_NUM_THREADS=1 PYTHONPATH=src
PY=.venv/bin/python
SHARD="${W6_SHARD:?set W6_SHARD to 0..5}"
NSHARD=6
RAW=/scratch/parth.rait.pg26/f1_w6_corpus/runs
REPRO=/scratch/parth.rait.pg26/f1_w6_corpus/repro
HOMEOUT=$HOME/f1/outputs/w6/corpus
mkdir -p "$RAW" "$REPRO" "$HOMEOUT/runs" "$HOMEOUT/shard_logs" "$HOMEOUT/shards"
export LOG="$HOMEOUT/shard_logs/shard_${SHARD}_${SLURM_JOB_ID:-local}.txt"
export RAW REPRO HOMEOUT SHARD PY
echo "job ${SLURM_JOB_ID:-none} shard $SHARD on $(hostname) at $(date)" | tee -a "$LOG"
node --version >> "$LOG" 2>&1

SHARDFILE="$HOMEOUT/shards/shard_${SHARD}.txt"
$PY scripts/w6_make_corpus.py plan --phase full > "$HOMEOUT/shards/plan_full.jsonl" || exit 3
$PY - "$HOMEOUT/shards/plan_full.jsonl" "$SHARD" "$NSHARD" "$SHARDFILE" <<'PYEOF' || exit 3
import json, sys
plan_path, shard, nshard, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
runs = [json.loads(line) for line in open(plan_path)]
assert len(runs) == 378, len(runs)
def tier(r):
    c = r["cell"]
    key = (c.get("cars"), c.get("compound"), c.get("timing"), c.get("events"), c.get("driver_error"))
    if key == (12, "MH", 0.5, "none", "base"):
        return 0   # B0 baseline
    if key in {(12, "MH", 0.5, "random", "base"), (6, "MH", 0.5, "none", "base"),
               (12, "MH", 0.5, "none", "consistent"), (12, "MH", 0.5, "none", "inconsistent")}:
        return 1   # one-factor cells
    if c.get("cars") == 6 and c.get("driver_error") != "base":
        return 3   # C3
    return 2       # C1 and C2 grids
runs.sort(key=lambda r: (tier(r), -r["laps"] * r["cars"], r["circuit"], r["seed"], json.dumps(r["cell"], sort_keys=True)))
mine = [r for i, r in enumerate(runs) if i % nshard == shard]   # keeps the tier order within the shard
lines = [r["run_id"] for r in mine]
if shard == 0:
    cheapest_any = min(runs, key=lambda r: (r["laps"] * r["cars"], r["run_id"]))
    random_cells = [r for r in runs if r["cell"]["events"] == "random"]
    rand_cheap = min(random_cells, key=lambda r: (r["laps"] * r["cars"], r["run_id"]))
    lines += ["REPRO:" + cheapest_any["run_id"], "REPRO:" + rand_cheap["run_id"]]
open(out, "w").write("\n".join(lines) + "\n")
print(f"shard {shard}: {len(mine)} races, {len(lines)} queued items")
PYEOF

w6_gzip() {
  local d="$1/export/traces" f raw gzs st verify="$1/trace_verify.txt"
  [ -d "$d" ] || return 0
  : > "$verify.new"
  for f in "$d"/*.json; do
    [ -f "$f" ] || continue
    if [ ! -s "$f.gz" ]; then gzip -n -6 -c "$f" > "$f.gz.tmp" && mv "$f.gz.tmp" "$f.gz"; fi
    raw=$(sha256sum "$f" | cut -d' ' -f1)
    gzs=$(gzip -dc "$f.gz" | sha256sum | cut -d' ' -f1)
    if [ "$raw" = "$gzs" ]; then st=OK; else st=MISMATCH; fi
    echo "$raw  $(basename "$f")  gz_roundtrip=$st" >> "$verify.new"
  done
  mv "$verify.new" "$verify"
}

w6_one() {
  local item="$1" outdir rid rc
  if [[ "$item" == REPRO:* ]]; then outdir="$REPRO"; rid="${item#REPRO:}"; else outdir="$RAW"; rid="$item"; fi
  $PY scripts/w6_make_corpus.py run --phase full --outdir "$outdir" --only "$rid" >> "$LOG" 2>&1
  rc=$?
  w6_gzip "$outdir/$rid"
  if [ "$outdir" = "$RAW" ] && [ -d "$RAW/$rid" ]; then
    tar -C "$RAW" --exclude=traces -cf - "$rid" | tar -C "$HOMEOUT/runs" --skip-old-files -xf - >> "$LOG" 2>&1
  fi
  echo "ITEM $item rc=$rc $(date +%T)" >> "$LOG"
}
export -f w6_one w6_gzip

xargs -P 16 -I{} bash -c 'w6_one "$1"' _ {} < "$SHARDFILE"
echo "shard $SHARD finished at $(date)" | tee -a "$LOG"
