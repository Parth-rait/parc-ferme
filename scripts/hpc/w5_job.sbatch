#!/bin/bash
# W5: Lab tests (existing and W5) then the registered W5 study, on two CPU cores. Submit from ~/f1:
#   cd ~/f1 && mkdir -p logs outputs/w5 && TRACKS=rise,monza sbatch scripts/hpc/w5_job.sbatch
#SBATCH --job-name=parc-w5
#SBATCH --partition=rtx
#SBATCH --account=general
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err
set -uo pipefail
cd "${F1_DIR:-$HOME/f1}"
export PATH="$HOME/.local/bin:$PATH" OMP_NUM_THREADS=1 PYTHONPATH=src
PY=.venv/bin/python
mkdir -p outputs/w5
$PY -m pytest tests/lab/test_envelope_qss.py tests/lab/test_free_trajectory.py tests/lab/test_ideal_driver.py \
  tests/lab/test_energy_ocp.py tests/lab/test_w5_*.py -q -p no:cacheprovider 2>&1 | tail -40 | tee outputs/w5/pytest_w5.txt
[ "${SKIP_STUDY:-0}" = "1" ] || $PY scripts/w5_run_study.py --tracks "${TRACKS:-rise,monza}" 2>&1 | tail -40
