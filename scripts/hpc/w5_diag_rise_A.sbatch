#!/bin/bash
# W5 diagnostics, resumed (owner, after quota fix): RISE K96 ds10 cold qss start, 75 m/s cap, adaptive constraint insertion
# (rounds 0 to 5; base corridor 4 m, extra margin 0). CPU only. No World trace.
#SBATCH --job-name=parc-w5-RA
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
$PY $CH --track rise --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --adaptive 5 --tag rise_K96_ds10_A_adaptive
echo "ALL DONE $SLURM_JOB_ID"
