#!/bin/bash
# W5 convergence chains (2026-12-03). Each non-empty line of JOBLIST is one bash command run as its own process;
# all lines run in parallel (4 per job). Results: outputs/w5/convergence_2026-12-03/.
#   JOBLIST=scripts/hpc/w5_convergence_jobA.txt sbatch scripts/hpc/w5_convergence.sbatch
#SBATCH --job-name=parc-w5-conv
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=7-00:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
mkdir -p outputs/w5/convergence_2026-12-03/lines
while IFS= read -r cmd; do
  [ -z "$cmd" ] && continue
  echo "START: $cmd"
  bash -c "$cmd" &
done < "$JOBLIST"
wait
echo "ALL DONE"
