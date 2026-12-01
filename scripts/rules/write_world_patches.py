"""Write world/PATCHES.json: Parc Fermé's patched inherited files with pre- and post-patch sha256 (W2 T5).

The pre-patch hash is read from world/MANIFEST.sha256 (the upstream record, never edited); the post-patch hash is the
file as it is now. Run it again whenever a patched file changes, then re-run the canonical race parity checks.
Usage: python3 scripts/rules/write_world_patches.py
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

WORLD = Path(__file__).resolve().parents[2] / "world"
HOOKS = {
    "src/lib/sim/f12026-car/VehiclePhysics.ts": [
        "ersCapDcW",
        "ersBus",
        "extraEnergyIsRecharge",
        "iceFuelFlowCapW",
        "busPeak",
        "iceCrankW",
    ],
    "src/lib/sim/f12026-car/F12026CarSim.ts": ["fuelBurnKgS"],
    "src/lib/sim/ai-opponents.ts": ["raceEvents", "recoveryKeepsTyres"],
}


def main() -> None:
    manifest = {}
    for line in (WORLD / "MANIFEST.sha256").read_text().splitlines():
        digest, sep, rel = line.partition("  ")
        if sep:
            manifest[rel] = digest
    patches = []
    for rel, hooks in sorted(HOOKS.items()):
        patches.append(
            {
                "file": rel,
                "upstream_sha256": manifest[rel],
                "patched_sha256": hashlib.sha256((WORLD / rel).read_bytes()).hexdigest(),
                "hooks": hooks,
            }
        )
    doc = {
        "schema": "parc.world-patches/1",
        "note": "Parc Fermé patches to inherited files; every hook is off by default. MANIFEST.sha256 stays the upstream record.",
        "patches": patches,
    }
    (WORLD / "PATCHES.json").write_text(
        json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print("wrote", WORLD / "PATCHES.json")


if __name__ == "__main__":
    main()
