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
    "src/lib/sim/ai-opponents.ts": ["raceEvents", "recoveryKeepsTyres", "labTargets"],
    # W5 (owner yes 2026-12-03): the Lab's reference line and speeds, inert unless a car carries sim.labTargets
    "src/lib/sim/ai/drive-plan.ts": ["makeDrivePlanFromTargets"],
}
# The rebrand (owner-approved): UI name, links and credits in inherited files, never the simulation. Each file starts with
# a "Modified by Parc Fermé (rebrand)" line (the .txt alt texts cannot carry one). None may sit under src/lib/sim/ or
# scripts/parc/: the canonical race hashes must not move.
REBRAND = [
    "src/app/layout.tsx",
    "src/app/manifest.ts",
    "src/app/opengraph-image.alt.txt",
    "src/app/page.tsx",
    "src/app/play/page.tsx",
    "src/app/press/page.tsx",
    "src/app/privacy/page.tsx",
    "src/app/sitemap.ts",
    "src/app/twitter-image.alt.txt",
    "src/components/LibreCorsaSimulator.tsx",
    "src/components/home/HomeHub.tsx",
    "src/components/home/SitePage.tsx",
    "src/components/hud/MultiplayerPanel.tsx",
    "src/components/menu/CarBrowser.tsx",
    "src/components/menu/ChallengePanel.tsx",
    "src/components/menu/EngineersGarage.tsx",
    "src/components/menu/InstallAppButton.tsx",
    "src/components/menu/RequestPanel.tsx",
    "src/components/menu/TitleMenu.tsx",
    "src/components/menu/steps/CarStep.tsx",
    "src/components/menu/steps/WheelStep.tsx",
    "src/components/ui/ConfirmDialog.tsx",
    "src/components/ui/LibreCorsaLogo.tsx",
    "src/lib/cars/car-registry.ts",
    "src/lib/input/webhid-ffb.ts",
    "src/lib/model-source.ts",
    "src/lib/net/driver-key.ts",
    "src/lib/site.ts",
    "src/lib/track-data.ts",
    "src/lib/track-registry.ts",
]
# W4 follow-up (owner yes 2026-12-03): circuits added to the circuit index (data only; JSON cannot carry a header line).
# Four TUMFTM-based circuits plus the Red Bull Ring as spielberg_tumftm (its id clash with the upstream 'spielberg' entry is resolved).
HOOKS["public/tracks/index.json"] = ["circuits"]
# W4 final (owner-approved 2026-12-03, step D): the same circuit list, in code; REPO_TRACK_IDS adds the five W4 circuits.
HOOKS["src/lib/hosted-content.ts"] = ["circuits"]
HOOKS.update({rel: ["rebrand"] for rel in REBRAND})
# The design pass (owner-approved): colour, radius and type tokens, one display font, nothing in the simulation. A file may
# carry both hooks. Each starts with a "Modified by Parc Fermé" line (`/* */` in CSS); CREDITS.md cannot carry one.
DESIGN = [
    "src/components/hud/PauseMenu.tsx",
    "src/lib/drive-session.ts",
    "src/types/f1.ts",
    "src/app/palette.css",
    "src/app/press/press-ui.ts",
    "src/components/hud/DualSensePairPrompt.tsx",
    "src/components/hud/LapSummary.tsx",
    "src/components/hud/PodiumOverlay.tsx",
    "src/components/hud/RaceResults.tsx",
    "src/components/hud/TimingPanels.tsx",
    "src/components/hud/hud-format.ts",
    "src/components/hud/styles/BroadcastHud.tsx",
    "src/components/hud/styles/hud-style-parts.tsx",
    "src/components/menu/LoadingScreen.tsx",
    "src/components/menu/RaceSetupPanel.tsx",
    "src/components/menu/menu-shell.tsx",
    "src/components/menu/steps/ControllerStep.tsx",
    "src/components/menu/steps/KeyboardStep.tsx",
    "src/components/settings/SettingsScreen.tsx",
    "src/components/settings/panes/ProfilePane.tsx",
    "src/components/ui/Badge.tsx",
    "src/components/ui/EmptyState.tsx",
    "src/components/ui/Stepper.tsx",
    "src/components/ui/Surface.tsx",
    "src/components/ui/Tabs.tsx",
    "src/components/ui/TextField.tsx",
    "src/components/ui/Toggle.tsx",
    "src/components/ui/prompts/KeyCap.tsx",
    "src/components/ui/prompts/PromptBar.tsx",
    "src/components/ui/styles.ts",
    "CREDITS.md",
    "src/app/globals.css",
    "src/app/layout.tsx",
    "src/components/home/SitePage.tsx",
    "src/components/ui/Button.tsx",
    "src/components/ui/token-color.ts",
    "src/lib/cars/car-registry.ts",
    "src/lib/track-registry.ts",
    # Design passes 4 to 8 (owner's UI drop-in, integrated 2026-12-04; looks only, see world/UPSTREAM.md)
    "src/lib/lc26-car-model.ts",
    "src/lib/scene-builder.ts",
    "src/lib/render/golden-hour-environment.ts",
    "src/components/home/HomeHub.tsx",
    "src/components/menu/FirstRunWizard.tsx",
    "src/components/menu/TitleMenu.tsx",
    "src/components/menu/steps/CarStep.tsx",
]
for _rel in DESIGN:
    HOOKS[_rel] = [*HOOKS.get(_rel, []), "design"]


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
        "note": "Parc Fermé patches to inherited files; every hook is off by default and the rebrand and design patches touch the UI only. MANIFEST.sha256 stays the upstream record.",
        "patches": patches,
    }
    (WORLD / "PATCHES.json").write_text(
        json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print("wrote", WORLD / "PATCHES.json")


if __name__ == "__main__":
    main()
