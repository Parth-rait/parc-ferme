#!/bin/bash
# W5 World-side checks (after the owner-approved labTargets hook): the Lab-targets verification, the canonical race hash
# (must stay dcad55fe...), and the g-g-v exporter contract tests.  cd ~/f1 && mkdir -p logs && sbatch scripts/hpc/w5_world_checks.sbatch
#SBATCH --job-name=parc-w5-world
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:30:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH" OMP_NUM_THREADS=1
OUT=outputs/w5/world_checks; mkdir -p "$OUT"
NODE=(node --disable-warning=THREE_CJS_DEPRECATED --import tsx)
echo "== verify-lab-targets"; (cd world && "${NODE[@]}" scripts/parc/verify-lab-targets.ts) 2>&1 | tee "$OUT/verify_lab_targets.txt" | tail -25
echo "== canonical race hash"; (cd world && "${NODE[@]}" scripts/parc/verify-race-canonical.ts) > "$OUT/canonical.txt" 2>&1; grep -E "dcad55fe|FAIL|failed" "$OUT/canonical.txt" | cut -c1-220 | head -8
echo "== verify-rules-hooks"; (cd world && "${NODE[@]}" scripts/parc/verify-rules-hooks.ts) 2>&1 | tee "$OUT/verify_rules_hooks.txt" | tail -8 | cut -c1-200
echo "== pytest world patches + w4/world"; .venv/bin/python -m pytest tests/world/test_world_patches.py tests/world/test_ggv_export.py -q -p no:cacheprovider 2>&1 | tail -8 | tee "$OUT/pytest_world.txt"
