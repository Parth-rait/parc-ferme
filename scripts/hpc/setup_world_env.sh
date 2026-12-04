#!/usr/bin/env bash
# One-time environment setup for World races on the Plaksha cluster. Run it ON A COMPUTE NODE, never on the login node:
#   sbatch ~/f1/scripts/hpc/setup_job.sbatch   (or: srun --partition=rtx --account=general --cpus-per-task=4 --mem=8G --time=01:00:00 --pty bash ~/f1/scripts/hpc/setup_world_env.sh)
# NOTE the compute nodes have no internet: run prefetch_login.sh on the login node first. (Original note: it needs outbound internet from the compute node (npm registry, PyPI, nodejs.org, astral.sh); if that is blocked it stops
# at the first download and says so (ask the HPC team, or copy the wheels / node tarball over by hand).
# Installs: Node (module if one is >= the pinned major, else a user-space tarball in ~/f1-tools), npm ci --ignore-scripts in
# world/ and contracts/ts/, uv in ~/.local/bin, and `uv sync --extra lab --extra optim --extra dev` (Python 3.11 per pyproject).
set -euo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
NODE_VERSION="${NODE_VERSION:-22.23.3}"   # the version the local checks ran on (node --version)
TOOLS="$HOME/f1-tools"
if [ -n "${SLURM_JOB_ID:-}" ] || [ -n "${SLURM_STEP_ID:-}" ]; then :; else
  echo "setup_world_env.sh: refusing to run outside a Slurm job (the login node is for light work only). Use srun, see the header." >&2
  exit 2
fi
cd "$F1_DIR"
mkdir -p logs outputs "$TOOLS" "$HOME/.local/bin"
export PATH="$HOME/.local/bin:$TOOLS/node/bin:$PATH"

# ---- Node
want_major="${NODE_VERSION%%.*}"
have_major=0
if command -v node >/dev/null 2>&1; then have_major="$(node -p 'process.versions.node.split(".")[0]')"; fi
if [ "$have_major" -lt "$want_major" ] && command -v module >/dev/null 2>&1; then
  module load node 2>/dev/null || module load nodejs 2>/dev/null || true
  if command -v node >/dev/null 2>&1; then have_major="$(node -p 'process.versions.node.split(".")[0]')"; fi
fi
if [ "$have_major" -lt "$want_major" ]; then
  case "$(uname -m)" in x86_64) arch=x64 ;; aarch64) arch=arm64 ;; *) echo "unknown arch $(uname -m)" >&2; exit 1 ;; esac
  tarball="node-v${NODE_VERSION}-linux-${arch}.tar.xz"
  echo "installing Node ${NODE_VERSION} (${arch}) into $TOOLS/node"
  curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/${tarball}" -o "$TOOLS/${tarball}"
  mkdir -p "$TOOLS/node"
  tar -xJf "$TOOLS/${tarball}" -C "$TOOLS/node" --strip-components=1
fi
node --version

# ---- JS dependencies (no install scripts run)
# compute nodes have no internet: the tarballs were put into the npm cache by prefetch_login.sh, so install offline
( cd world && npm ci --ignore-scripts --offline )
( cd contracts/ts && npm ci --ignore-scripts --offline )

# ---- uv and the Python environment
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$HOME/.local/bin" UV_NO_MODIFY_PATH=1 sh
fi
uv --version
UV_OFFLINE=1 uv sync --extra lab --extra optim --extra dev
echo "setup_world_env.sh: done. Check with: uv run --extra lab --extra optim --extra dev pytest tests/world/test_hpc_kit.py -q"
