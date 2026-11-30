#!/usr/bin/env bash
# One-off environment setup for the Parc Fermé weekend-prior harness on the cluster.
# Run on the LOGIN node, once (short, no compute):
#   bash scripts/hpc/setup_env.sh
# Creates ~/envs/parc (a plain venv holding uv) and ~/envs/parc-uv (the project
# environment, kept outside the repo). Re-running is safe.
set -euo pipefail

REPO="${REPO:-$HOME/parc-ferme}"
ENV_DIR="$HOME/envs/parc"
UV_ENV="$HOME/envs/parc-uv"

if ! command -v module >/dev/null 2>&1; then
    source /etc/profile.d/modules.sh 2>/dev/null || true
fi
module load python

mkdir -p "$HOME/envs"
if [ ! -x "$ENV_DIR/bin/python" ]; then
    python3 -m venv "$ENV_DIR"
fi
source "$ENV_DIR/bin/activate"
python -m pip install --upgrade pip
python -m pip install --upgrade uv

# Use this venv's interpreter (must satisfy requires-python >=3.11,<3.12 in pyproject.toml).
export UV_PYTHON=3.11   # the project needs ==3.11.*; uv downloads it into ~/.local/share/uv (login node has internet)
export UV_PROJECT_ENVIRONMENT="$UV_ENV"

cd "$REPO"
uv python install 3.11
uv sync --extra track-a

uv run --extra track-a python -c "import parc; print('parc imported from', parc.__file__)"

echo "--- versions ---"
echo "python : $(uv run --no-sync --extra track-a python --version 2>&1)"
echo "uv     : $(uv --version)"
uv run --no-sync --extra track-a python - <<'PY'
from importlib.metadata import version
for pkg in ("numpy", "pandas", "pyarrow", "pydantic", "PyYAML", "fastf1"):
    try:
        print(f"{pkg:<8}: {version(pkg)}")
    except Exception as exc:  # report, do not stop the setup
        print(f"{pkg:<8}: not installed ({exc})")
PY
echo "project env: $UV_ENV"
echo "setup done. Next: smoke test in an interactive srun (see scripts/hpc/README.md step d)."
