#!/bin/bash
# W5 diagnostics, resumed (owner, after quota fix): Monza K96 ds10 cold qss start, 75 m/s cap.
# Lane 1: A adaptive constraint insertion (base B0 = corridor 4 m, extra margin 0; rounds 0 to 5, rounds written as they finish).
# Lane 2: D corridor 2 m plus extra margin 0.03. No per-station traces. CPU only.
#SBATCH --job-name=parc-w5-AD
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
mkdir -p logs outputs/w5/diagnostics_2026-12-03
PY=.venv/bin/python
CH="scripts/w5_convergence_chain.py --out-dir outputs/w5/diagnostics_2026-12-03"
( $PY $CH --track monza --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --adaptive 5 --tag mon_K96_ds10_A_adaptive ) &
( $PY $CH --track monza --ds 10 --ks 96 --cold --corridor-ds 2 --extra-margin 0.03 --tag mon_K96_ds10_D_margin ) &
wait
echo "ALL DONE $SLURM_JOB_ID"
