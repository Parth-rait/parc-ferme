#!/bin/bash
# W5: drive the Lab plans (${PLANS:-outputs/w5/spline/plans_r3}/*.json) on their tracks in the World with lab-plan-drive.ts and write the
# tracking reports to outputs/w5/spline/drive/.  cd ~/f1 && mkdir -p logs && sbatch scripts/hpc/w5_world_drive.sbatch
# Needs the hook (world/src patched, PATCHES.json), tests/world/fixtures/ggv/ggv_capability.json and the plans on the cluster.
#SBATCH --job-name=parc-w5-drive
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=03:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH" OMP_NUM_THREADS=1
NODE=(node --disable-warning=THREE_CJS_DEPRECATED --import tsx)
OUT=outputs/w5/spline/drive_${TAG:-r3}; mkdir -p "$OUT"
declare -A PACK=([rise]=rwanda_official_short [monza]=monza [silverstone]=silverstone [spa]=spa [catalunya]=catalunya [spielberg]=spielberg)
for f in ${PLANS:-outputs/w5/spline/plans_r3}/*.json; do
  b=$(basename "$f" .json); t=${b%%_*}
  echo "== $b on ${PACK[$t]}"
  (cd world && "${NODE[@]}" scripts/parc/lab-plan-drive.ts --plan "../$f" --track "${PACK[$t]}" --ggv ../tests/world/fixtures/ggv/ggv_capability.json --out "../$OUT/$b.json") 2>&1 | tail -22
done
