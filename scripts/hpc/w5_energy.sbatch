#!/bin/bash
# W5: energy consistency over the lap for the six styles.  cd ~/f1 && TRACK=monza sbatch scripts/hpc/w5_energy.sbatch
#SBATCH --job-name=parc-w5-energy
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=04:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
.venv/bin/python scripts/w5_energy_styles.py --track "${TRACK:-monza}" --K "${K:-36}" --ds "${DS:-20}" ${EXTRA:-}
