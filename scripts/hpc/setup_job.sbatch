#!/bin/bash
# The one-time environment setup as a batch job (CPU only on the rtx partition, no --gres). Submit from ~/f1:
#   cd ~/f1 && mkdir -p logs outputs && sbatch scripts/hpc/setup_job.sbatch
#SBATCH --job-name=parc-setup
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=01:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -euo pipefail
exec bash "${F1_DIR:-$HOME/f1}/scripts/hpc/setup_world_env.sh"
