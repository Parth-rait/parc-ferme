#!/bin/bash
# W5 diagnostics, RISE: K96 ds10 control and adaptive run (same base as Monza), plus the World trace of the RISE K48 ds20 plan
# (plans_r3, accepted=false) for the tracking-error localisation. Trace output: outputs/w5/diagnostics_2026-12-03/trace/.
#SBATCH --job-name=parc-w5-diagR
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
mkdir -p outputs/w5/diagnostics_2026-12-03/trace
( $PY $CH --track rise --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --tag rise_K96_ds10_B0_base ) &
( $PY $CH --track rise --ds 10 --ks 96 --cold --corridor-ds 4 --extra-margin 0 --adaptive 5 --tag rise_K96_ds10_A_adaptive ) &
( export PATH="$HOME/.local/bin:$HOME/f1-tools/node/bin:$PATH"; cd world && node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/lab-plan-drive.ts --plan ../outputs/w5/spline/plans_r3/rise_qualifying.json --track rwanda_official_short --ggv ../tests/world/fixtures/ggv/ggv_capability.json --trace ../outputs/w5/diagnostics_2026-12-03/trace/rise_qualifying_K48_ds20_trace.json --out ../outputs/w5/diagnostics_2026-12-03/trace/rise_qualifying_K48_ds20_drive.json ) &
wait
echo "ALL DONE $SLURM_JOB_ID"
