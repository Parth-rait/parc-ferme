#!/usr/bin/env bash
# Build the portal's night-lap models from the two Sketchfab downloads (both CC BY 4.0, Dave Love).
# Usage: night-lap/scripts/build_night_models.sh <shanghai_layout_dir> <fw19_dir_with_scene.gltf>
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
repo="$(cd "$here/.." && pwd)"
track="${1:?path to the Shanghai model folder}"
car="${2:?path to the FW19 folder that holds scene.gltf}"
"$repo/.venv/bin/python" -I "$here/scripts/build_night_assets.py" --track "$track" --car "$car"
cd "$here"
out=public/models/night
mkdir -p "$out"
npx gltf-transform weld .model-cache/track-raw.glb .model-cache/track-welded.glb
npx gltf-transform meshopt .model-cache/track-welded.glb "$out/track.glb" --level medium
npx gltf-transform copy .model-cache/car-src/scene.gltf .model-cache/car.glb
npx gltf-transform meshopt .model-cache/car.glb "$out/car.glb"
ls -la "$out"
