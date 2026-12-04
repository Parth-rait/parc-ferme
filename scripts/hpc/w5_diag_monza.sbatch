#!/bin/bash
# W5 diagnostics, Monza K96 ds10 qualifying cold start, 75 m/s cap. Base B0 = corridor 4 m, extra margin 0, smoothing 1e-5,
# sigma 8, subsample 2. One factor changes per experiment. Four lanes run in parallel (8 CPUs, 32 GB).
#SBATCH --job-name=parc-w5-diagM
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=12:00:00
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
mkdir -p logs outputs/w5/diagnostics_2026-12-03
PY=.venv/bin/python
CH="scripts/w5_convergence_chain.py --out-dir outputs/w5/diagnostics_2026-12-03"
( $PY $CH --track monza --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --tag mon_K96_ds10_B0_base
  $PY $CH --track monza --ds 10 --ks 96 --cold --corridor-ds 2 --extra-margin 0.03 --tag mon_K96_ds10_D_margin ) &
( $PY $CH --track monza --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --adaptive 5 --tag mon_K96_ds10_A_adaptive ) &
( $PY $CH --track monza --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --smooth 1e-2 --tag mon_K96_ds10_B_reg1e-2
  $PY $CH --track monza --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --smooth 1 --tag mon_K96_ds10_B_reg1 ) &
( $PY $CH --track monza --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --sigma 4 --tag mon_K96_ds10_C_sigma4 ) &
wait
echo "ALL DONE $SLURM_JOB_ID"
