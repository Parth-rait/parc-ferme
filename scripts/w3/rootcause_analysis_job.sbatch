#!/bin/bash
# W3 root-cause analysis job (2026-12-03): runs scripts/w3/rootcause_analysis.py (stdlib only; reads the diagnostic outputs).
#   cd ~/f1 && MODE=task1 sbatch -p rtx -A general --parsable scripts/w3/rootcause_analysis_job.sbatch
#   cd ~/f1 && MODE=events sbatch -p rtx -A general --parsable scripts/w3/rootcause_analysis_job.sbatch
#   cd ~/f1 && MODE=prefix ARGS="w3rc_w3c_a_s2_u4900 w3_rootcause_2026-12-03/ref/w3C_A_s2 4900" sbatch ... (ARGS: extra analysis arguments)
#SBATCH --job-name=parc-rc-analysis
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=1
#SBATCH --mem=8G
#SBATCH --time=00:30:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
cd "$F1_DIR"
MODE="${MODE:?MODE is task1 or events}"
OUT="$F1_DIR/outputs/w3_rootcause_2026-12-03/$MODE"
mkdir -p "$OUT"
echo "== job ${SLURM_JOB_ID:-none} on $(hostname) at $(date): analysis $MODE"
python3 scripts/w3/rootcause_analysis.py "$MODE" "$OUT" ${ARGS:-}
echo "analysis exit $?"
echo "finished at $(date)"
