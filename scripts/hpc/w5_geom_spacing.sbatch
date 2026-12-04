#!/bin/bash
# W5 formulation diagnostics (2026-12-04), CPU only, two lanes:
#  lane 1: geometry check (OCP vs verifier curvature) on the Monza and RISE adaptive lines (no solve, seconds).
#  lane 2: Monza K96 ds10 cold qss start with subsample 5, i.e. enforcement every 2 m (verifier station spacing). Base as B0.
#SBATCH --job-name=parc-w5-geom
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
D=outputs/w5/diagnostics_2026-12-03
(
  $PY scripts/w5_geometry_check.py $D/lines/mon_K96_ds10_A_adaptive_K96_ds10.json monza monza_A_adaptive
  $PY scripts/w5_geometry_check.py $D/lines/rise_K96_ds10_A_adaptive_K96_ds10.json rwanda_official_short rise_A_adaptive
) &
( $PY scripts/w5_convergence_chain.py --out-dir $D --track monza --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --subsample 5 --tag mon_K96_ds10_S5_spacing2m ) &
wait
echo "ALL DONE $SLURM_JOB_ID"
