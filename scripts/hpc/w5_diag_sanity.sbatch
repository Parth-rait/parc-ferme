#!/bin/bash
# W5 diagnostics, step 0: sanity. K24 ds20 cold, corridor 4 m, no extra margin: must reproduce the r3 OCP 101.7055.
#SBATCH --job-name=parc-w5-sanity
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=01:00:00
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
$PY $CH --track monza --ds 20 --ks 24 --cold --corridor-ds 4 --extra-margin 0 --tag sanity_K24_ds20_cold
