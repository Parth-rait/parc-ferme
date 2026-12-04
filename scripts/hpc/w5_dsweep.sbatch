#!/bin/bash
# W5 K-convergence under the D settings (2026-12-04): legacy grip model, extra margin 0.03, corridor 2 m, ds10,
# qualifying, 75 m/s envelope cap. One chain per job (cold first K, warm-started next K). Pass TRACK, TAG, KS, BACKOFF:
#   sbatch --export=ALL,TRACK=monza,TAG=dsw_mon,KS=96:144:192,BACKOFF=1.0 scripts/hpc/w5_dsweep.sbatch
#SBATCH --job-name=parc-w5-dsweep
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=12:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
mkdir -p outputs/w5/dsweep_2026-12-04
.venv/bin/python scripts/w5_convergence_chain.py --track "$TRACK" --ds 10 --ks "${KS//:/,}" --cold --grip-model legacy \
  --extra-margin 0.03 --corridor-ds 2 --grip-backoff "${BACKOFF:-1.0}" --out-dir outputs/w5/dsweep_2026-12-04 --tag "$TAG"
