#!/bin/bash
# W3 root-cause task 2 (2026-12-03): the W3 gate test on the HPC, then the gate on the six existing W3 race exports into NEW
# verdict files (existing verdicts are never touched). Records the race.json sha256 before and after: the gate reads race.json only.
#   cd ~/f1 && sbatch -p rtx -A general --parsable scripts/w3/rootcause_task2_job.sbatch
#SBATCH --job-name=parc-rc2
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"
OUTROOT="$F1_DIR/outputs/w3_rootcause_2026-12-03/task2"
mkdir -p "$OUTROOT"
RUNS=(w3C_A_s1 w3C_A_s2 w3C_B_s1 w3C_B_s2 w3B_repair_tyres_s1 w3B_repair_tyres_s2)

echo "== job ${SLURM_JOB_ID:-none} on $(hostname) at $(date)"
for r in "${RUNS[@]}"; do sha256sum "outputs/$r/race.json"; done > "$OUTROOT/race_json_sha_before.txt"

echo "== pytest tests/world/test_w3_gate.py"
uv run --extra lab --extra optim --extra dev pytest tests/world/test_w3_gate.py -q > "$OUTROOT/pytest_w3_gate.txt" 2>&1
echo "pytest exit $?" | tee -a "$OUTROOT/pytest_w3_gate.txt"

echo "== gate on the six exports (new verdict files)"
for r in "${RUNS[@]}"; do
  uv run --extra lab --extra optim python scripts/w3/run_gate.py "outputs/$r" "$OUTROOT/$r.verdict.json" --cars 12 > "$OUTROOT/$r.gate_stdout.txt" 2>&1
  echo "$r gate exit $?"
done

for r in "${RUNS[@]}"; do sha256sum "outputs/$r/race.json"; done > "$OUTROOT/race_json_sha_after.txt"
diff "$OUTROOT/race_json_sha_before.txt" "$OUTROOT/race_json_sha_after.txt" && echo "race.json sha unchanged" || echo "race.json sha CHANGED"
echo "finished at $(date)"
