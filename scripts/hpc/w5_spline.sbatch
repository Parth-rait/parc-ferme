#!/bin/bash
# W5 spline-line: tests then the spline study for one track.  cd ~/f1 && mkdir -p logs outputs/w5/spline &&
#   TRACK=monza STYLES=qualifying POLICY=cap_at_last_valid sbatch scripts/hpc/w5_spline.sbatch
#SBATCH --job-name=parc-w5-spl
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
PY=.venv/bin/python
mkdir -p outputs/w5/spline
if [ "${SKIP_TESTS:-0}" != "1" ]; then
  $PY -m pytest tests/lab/test_w5_verify_lap.py tests/lab/test_w5_spline_line.py -q -p no:cacheprovider 2>&1 | tail -40 | tee outputs/w5/spline/pytest_spline_${SLURM_JOB_ID}.txt
fi
[ "${SKIP_STUDY:-0}" = "1" ] || $PY scripts/w5_spline_study.py --track "${TRACK:-monza}" --styles "${STYLES:-qualifying}" --policy "${POLICY:-cap_at_last_valid}" ${EXTRA:-}
