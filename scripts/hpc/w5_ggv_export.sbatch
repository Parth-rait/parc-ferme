#!/bin/bash
# W5: re-run the World's own g-g-v capability exporter (world/scripts/parc/ggv-export.ts, unchanged) with knots up to 100 m/s.
# The exporter measures the pinned F12026CarSim; above the car's top speed it cannot reach a steady point and drops the knot
# with a stated reason. Output goes to a NEW directory (the exporter refuses a non-empty one).
#   cd ~/f1 && mkdir -p logs && SPEEDS=15,25,35,45,55,65,75,80,85,88,90,95,100 OUT=outputs/w5/ggv_to100 sbatch scripts/hpc/w5_ggv_export.sbatch
#SBATCH --job-name=parc-w5-ggv
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH" OMP_NUM_THREADS=1
OUT="${OUT:-outputs/w5/ggv_to100}"
(cd world && node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/ggv-export.ts --out-dir "../$OUT" --speeds "${SPEEDS:-15,25,35,45,55,65,75,80,85,88,90,95,100}")
