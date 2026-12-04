#!/bin/bash
# W5: generate verified plans.  cd ~/f1 && TRACKS=rise,monza STYLES=race_pace,qualifying K=48 DS=20 TAG=r3 sbatch scripts/hpc/w5_plans.sbatch
#SBATCH --job-name=parc-w5-plans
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
.venv/bin/python scripts/w5_make_plans.py --tracks "${TRACKS:-rise,monza,silverstone,spa,catalunya,spielberg}" --styles "${STYLES:-race_pace,qualifying}" --K "${K:-48}" --ds "${DS:-20}" --tag "${TAG:-r3}"
