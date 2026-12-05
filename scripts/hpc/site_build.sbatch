#!/bin/bash
#SBATCH -J site_build
#SBATCH -p rtx
#SBATCH -A general
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 00:30:00
#SBATCH -o logs/site_build_%j.slurm.out
#SBATCH -e logs/site_build_%j.slurm.err

# Builds the Parc Fermé site (f1/site) on the HPC: npm ci, tsc --noEmit, vite build.
# Logs go to ~/f1/outputs/site_build_<jobid>/. Nothing runs on the Mac.

export PATH="$HOME/f1-tools/node/bin:$PATH"
OUT="$HOME/f1/outputs/site_build_${SLURM_JOB_ID}"
mkdir -p "$OUT"
exec >"$OUT/build.log" 2>&1

echo "job ${SLURM_JOB_ID} host $(hostname)"
echo "node $(node -v 2>&1) npm $(npm -v 2>&1)"
cd "$HOME/f1/site" || { echo "cannot cd to ~/f1/site"; exit 1; }

step() {
  name=$1; shift
  echo "== $name: $*"
  "$@" > "$OUT/$name.log" 2>&1
  rc=$?
  echo "$name rc=$rc" | tee -a "$OUT/summary.txt"
  return $rc
}

step npm_ci npm ci && step tsc npx tsc --noEmit -p . && step build npm run build
rc=$?
echo "overall rc=$rc" | tee -a "$OUT/summary.txt"
exit $rc
