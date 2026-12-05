#!/bin/bash
# W5 K-sweep at ds 5 under the D settings (2026-12-05): legacy grip model, extra margin 0.03, corridor 2 m, qualifying,
# 75 m/s envelope cap (unchanged). Same solver as w5_dsweep.sbatch; only the mesh, output dir and start speed are parameters.
# Pass TRACK, TAG, KS, DS, SPEED:
#   sbatch --export=ALL,TRACK=monza,TAG=ks_mon_ds5,KS=192:256:320,DS=5 scripts/hpc/w5_ksweep.sbatch
#   sbatch --export=ALL,TRACK=monza,TAG=ks_mon_ds5_s09,KS=320,DS=5,SPEED=0.9 scripts/hpc/w5_ksweep.sbatch
#SBATCH --job-name=parc-w5-ksweep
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
OUT=outputs/w5/ksweep_2026-12-05
mkdir -p logs "$OUT"
START=(--cold); [ -n "${WARM:-}" ] && START=(--warm-line "$WARM")
.venv/bin/python scripts/w5_convergence_chain.py --track "$TRACK" --ds "${DS:-5}" --ks "${KS//:/,}" "${START[@]}" --grip-model legacy \
  --extra-margin 0.03 --corridor-ds 2 --grip-backoff 1.0 --speed-scale "${SPEED:-0.995}" --out-dir "$OUT" --tag "$TAG"
