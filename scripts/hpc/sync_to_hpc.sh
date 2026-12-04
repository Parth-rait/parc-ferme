#!/usr/bin/env bash
# Copies the project subset a World race + gate needs to ~/f1 on the Plaksha cluster (run from your own laptop).
#   bash scripts/hpc/sync_to_hpc.sh USERNAME            real copy
#   DRY=1 bash scripts/hpc/sync_to_hpc.sh USERNAME      list what would be copied, change nothing
# HOST defaults to hpc.plaksha.edu.in (10.1.45.201 also works). Never deletes anything on the cluster.
set -euo pipefail
USER_NAME="${1:?usage: sync_to_hpc.sh USERNAME}"
HOST="${HOST:-hpc.plaksha.edu.in}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
FLAGS=(-avP --filter="merge $HERE/rsync_filter.txt")
[ "${DRY:-0}" = "1" ] && FLAGS+=(--dry-run)
rsync "${FLAGS[@]}" "$ROOT/" "${USER_NAME}@${HOST}:f1/"
