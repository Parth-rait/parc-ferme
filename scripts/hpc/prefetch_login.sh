#!/usr/bin/env bash
# Compute nodes of the Plaksha cluster have NO internet (npm gives ENOTFOUND). Run this ONCE ON THE LOGIN NODE to fetch what the
# setup job needs; it only downloads (Node tarball, uv binary, Python 3.11, npm tarballs into the npm cache) and then
# `uv sync` installs the Python packages into ~/f1/.venv (PyPI has no download-only mode), run at the lowest priority.
#   ssh USER@10.1.45.201 'bash ~/f1/scripts/hpc/prefetch_login.sh'
set -euo pipefail
F1_DIR="${F1_DIR:-$HOME/f1}"
NODE_VERSION="${NODE_VERSION:-22.23.3}"
TOOLS="$HOME/f1-tools"
mkdir -p "$TOOLS" "$HOME/.local/bin"
export PATH="$HOME/.local/bin:$TOOLS/node/bin:$PATH"
if [ ! -x "$TOOLS/node/bin/node" ]; then
  t="node-v${NODE_VERSION}-linux-x64.tar.xz"
  curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/$t" -o "$TOOLS/$t"
  mkdir -p "$TOOLS/node" && tar -xJf "$TOOLS/$t" -C "$TOOLS/node" --strip-components=1
fi
command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$HOME/.local/bin" UV_NO_MODIFY_PATH=1 sh
cd "$F1_DIR"
# npm: put every locked tarball into the npm cache (no extraction, no install); the job then runs `npm ci --offline`
for lock in world/package-lock.json contracts/ts/package-lock.json; do
  node -e 'const l=require(process.argv[1]);const u=new Set();for(const p of Object.values(l.packages||{}))if(p.resolved&&/^https?:/.test(p.resolved))u.add(p.resolved);console.log([...u].join("\n"))' "$F1_DIR/$lock" \
    | nice -n 19 xargs -n 40 npm cache add --silent
done
uv python install 3.11
nice -n 19 uv sync --extra lab --extra optim --extra dev
echo "prefetch_login.sh: done"
