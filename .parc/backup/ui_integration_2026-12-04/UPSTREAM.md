# World upstream

`world/` is a pinned snapshot, not a branch that tracks upstream. `UPSTREAM.json` and `MANIFEST.sha256` are the machine-readable record; this file says the same for a reader.

| Field | Value |
|---|---|
| Source | LibreCorsa, https://github.com/KhazP/librecorsa |
| Pinned commit | `70b4bf7fb42e410c91782687f49af1bb3ae0161b` (2026-11-15T15:15:30+03:00) |
| Fetched | 2026-11-25 |
| Licence at the pin | MIT (Copyright (c) 2026 KhazP) |
| `LICENSE` SHA-256 | `9cd9d2689f1e611318bb0aa0e1715cf4236aada0a1c047b81c1ec3e54228289f` |
| Files copied | 682 |

Never take code from `59956f5` (2026-11-15T15:25:14+03:00) or later: upstream switched to AGPL-3.0 there. The pin is its direct parent.

## Left out of the snapshot

- docs
- .github
- README.md and other upstream Markdown except the licence and credit notices
- public/lc26
- public/press
- public/home
- public/branding
- public/cars/f12026/audio (author not named)
- public/cars/f12026/liveries (unlicensed livery)
- scripts/rwanda-official/assets
- scripts/cars/sources
- tool READMEs under scripts/ and cloudflare/

## Patched upstream files

Three inherited files carry Parc Fermé hooks: the W2 rules hooks in two, the W3 race-control hook in one (owner-approved; each
diff was shown first). Every hook is a public field
that is unset or false by default, and with the hooks off the code path is the original text: the canonical race hashes are
unchanged (seed 1 `dcad55fe00f2b64216a5a1773ec77a11659a43218f5773c57b5319bb435c3d1f`, seed 2
`bb75c5d69b4fe9166dfaba08fef19bb45f7cfca2f0cf99090a08e6947d852c9d`, `rwanda_official_short`, `f12026-car`, 1 lap, 2 cars,
damage off) and a two-car report is byte-identical with identity hooks installed (`scripts/parc/verify-rules-hooks.ts`).
Each file starts with a one-line "Modified by Parc Fermé" comment.

| File | Hooks | What they do |
|---|---|---|
| `src/lib/sim/f12026-car/VehiclePhysics.ts` | `ersCapDcW`, `ersBus` (with `busPeak`), `extraEnergyIsRecharge`, `iceFuelFlowCapW`, `iceCrankW` (read-out) | cap the MGU-K deploy at a DC limit; count the per-lap deploy and recharge at the DC bus; treat the Overtake extra energy as recharge allowance; cap the ICE crank power; expose the ICE crank power to the fuel hook |
| `src/lib/sim/f12026-car/F12026CarSim.ts` | `fuelBurnKgS` | burn fuel from a supplied function instead of the throttle-proportional constant |
| `src/lib/sim/ai-opponents.ts` | `raceEvents`, `recoveryKeepsTyres` | race control (W3): a per-frame update before traffic planning, no passing and a follow cap under VSC/SC/restart, and a per-car speed cap; a marshal recovery that keeps the car's tyres instead of fitting a new set; cars removed from the track (in the pit lane) are not counted in passes |

`MANIFEST.sha256` is not edited: it stays the upstream record. `PATCHES.json` lists each patched file with its pre-patch sha256
(which must equal the `MANIFEST.sha256` line) and its post-patch sha256; it is rewritten by `scripts/rules/write_world_patches.py`.
The World safety check (`parc.world.engine.manifest_problems`) accepts a listed file only at its post-patch hash and refuses a
listed file still at the upstream hash, at any other hash, a path not in the manifest, a pre-patch hash that is not the manifest
line, any other changed file, or a malformed `PATCHES.json`. Provenance records `world_patches_sha256`, the hash of `PATCHES.json`.

Fixes applied 2026-12-01 (owner-approved): VehiclePhysics.ts: added the read-out `iceCrankW` (ICE crank power in W of the last sub-step, read by the `fuelBurnKgS` hook) and a second DC cap after the MGU-K turbo-lag torque fill (same `ersCapDcW` and controllerFactor as the first cap, off when `ersCapDcW` is unset). F12026CarSim.ts: `fuelBurnKgS` reads `v.iceCrankW` instead of `telemetry.icePowerKw * 1000`.

## Rebrand (UI only)

The World's interactive app is shown as Parc Fermé (owner request; each diff shown first). Thirty inherited files changed, listed in
`PATCHES.json` with the hook `rebrand`: the visible name, wordmark and favicon text, page titles and metadata, links (to
https://github.com/Parth-rait/parc-ferme, or removed), the privacy text and the in-game credits. A new About page
(`src/app/about/page.tsx`) is the one place that names LibreCorsa, with the pinned commit, its MIT licence at that commit and the asset
credits `ASSETS.md` requires. Nothing under `src/lib/sim/` or `scripts/parc/` changed, so the canonical race hashes are the same.

What the app offers is only what Parc Fermé holds licences for: RISE Motordrome and the 2026 prototype (the registry already lists
nothing else unless `NEXT_PUBLIC_HOSTED_CONTENT=1`). The Oracle Red Bull livery stays in `LIVERIES` (its order is indexed by
`visual-fx.ts`) but `SELECTABLE_LIVERIES` hides it from every menu; the press page answers "not found"; the Feedback and requests
panel, Buy me a coffee and the Pirelli tyre credit are no longer offered. Files that became unused stay in the tree:
`src/app/press/CoverageList.tsx`, `src/app/press/press-ui.ts`, `src/lib/press.ts`, `src/lib/home/whats-new.json` (kept: `verify-whats-new`
reads it), `src/components/ui/logo/geometry.ts` (still read by `scripts/build-brand.ts`).

## Design pass (UI tokens)

A look change at the token level (owner request): near-black neutral surfaces, one racing-red accent in place of the acid volt, small
rectangular buttons with a 1 px outline for the secondary kind, a tall condensed display face (Big Shoulders Display, SIL OFL 1.1, added
as `src/app/fonts/big-shoulders-display-variable.woff2` with its licence alongside and a line in `CREDITS.md`) and a light reading surface
for the About and Privacy pages. Files with the hook `design` in `PATCHES.json`: `globals.css` (the tokens and the `.lc-paper` remap),
`layout.tsx` (loads the font), `Button.tsx`, `SitePage.tsx`, `token-color.ts` (its fallback table follows the tokens), the two class-colour
constants in `car-registry.ts` and `track-registry.ts`, and `CREDITS.md`. Token names (`lc-volt`, `lc-void`, ...) are unchanged: `lc-volt`
now holds the red. No layout, menu or flow changed; nothing under `src/lib/sim/` or `scripts/parc/`, so the canonical race hashes are the same.

## Design pass 2 (screens, from the owner's F1 game references)

A screen-by-screen look change (owner request, 2026-12-02): the loading screen, settings, dialogs, Teams, Circuit select, Quick race setup, results, the Garage showroom, the home hub and the race HUD are restyled to follow the layouts of the F1 2019 menus the owner pointed to (https://www.gameuidatabase.com/gameData.php?id=593 and the owner's own screenshots in `.parc/handoff/ui_reference_owner/`): a faceted charcoal ground, translucent rounded panels, a white bar for the selection, a red rule under big wide headings. Look and layout only. No logo, flag, driver photo, livery, picture or font of that game is copied: the headings use Saira (Semi Expanded) and the text Titillium Web, both SIL OFL 1.1 (`src/app/fonts/`, credited in `CREDITS.md`); team tiles show the fictional names in plain team colours; the team pictures in `public/teams/` are renders of the CC BY 4.0 prototype body in one colour (`ASSETS.md`).

The source is `.parc/handoff/PROPOSED_DESIGN_V5.diff`, applied without three of its parts: `package.json` (two script entries; run `node scripts/check-field-copy.mjs` and `scripts/render-team-heroes.ts` directly), and the field data change (a `carLevel` per team in `config/world/field_2026.json`, `field_config.py` and its test), which changes the field file's bytes and so the run ids of `--field` runs and needs its own decision. The Teams page shows the car-level bar only when the field data carries `carLevel`. `src/data/field_2026.json` is a byte-for-byte copy of the current `config/world/field_2026.json` (`node scripts/check-field-copy.mjs` checks it).

New files: `src/components/home/{TeamsPanel,QuickRace,CircuitSelect,HubGrid,GarageShowroom,CarData}.tsx`, `src/data/field.ts`, `src/lib/cars/car-spec.ts`. The Garage gains a Car data view (tabs for chassis, power unit, transmission, aerodynamics, suspension, brakes and tyres, laid out like a car setup screen) and a key-figures panel on the showroom. Every figure in them is read from `src/lib/sim/lc26-data.ts`, the constants the physics reads, each with the tag that constant carries (data, setup, assumed, derived, rule); the view is read only. The inherited files that carry the `design` hook are listed in `PATCHES.json`. Nothing under `src/lib/sim/` or `scripts/parc/` changed, so the canonical race hashes are the same.

## Design pass 3 (the owner's F1 24 collage, 2 December 2026)

Screens rebuilt to the layouts of the owner's F1 24 reference collage, with real team and driver names as a display layer (D47). No simulation file changed.

- New: `src/data/team-looks.ts` (six team looks, twelve driver looks, team liveries), `scripts/verify-team-looks.ts`, `src/components/ui/BrandMark.tsx` (logo slot, `public/brand/`), `src/components/home/GarageViewer.tsx` (live studio car: the World's own LC26 GLB and rig, three.js OrbitControls and RoomEnvironment, no new library).
- Rebuilt (Parc Fermé files): `HubGrid.tsx` (main menu), `TeamsPanel.tsx` (team select), `QuickRace.tsx` (custom race), `GarageShowroom.tsx` (Overview / Car data / Livery), `scripts/render-team-heroes.ts` and `scripts/car-thumbs/render-team.ts` (renders read the team looks).
- Team liveries: `scripts/build-team-liveries.ts` draws `public/cars/f12026/liveries/team-<slug>/decals.svg` (stripes, fades, cut lines, numbers and team names; Saira, SIL OFL, embedded), projected onto the body by the existing `render/livery-decals.ts` through `teamDecals()` in `src/data/team-looks.ts`. No logos. The hero renders and the Garage use the same files.
- Single-player World: `src/components/menu/TitleMenu.tsx` no longer lists Multiplayer or the weekly challenge (`PARC_FERME_ONLINE = false`; the code stays, unused). `src/lib/drive-session.ts` hides the racing line while a menu is open (it is a driving aid). Garage studio (`GarageViewer.tsx`): 2x pixel ratio cap, overhead light-strip reflections, contact shadow, per-material finishes (clearcoat paint, gloss carbon, matte tyres, metal rims); garage page only, the race renderer is unchanged.
- `/play` title menu (`TitleMenu.tsx`): Parc Fermé brand and team chip, red Drive card, rail tiles with hover lift and press feedback, glass session panel, CSS light ribbons that follow the pointer (no second WebGL context; still under reduced motion). Menus draw at up to 2x pixel ratio within ~5 MP (`drive-session.ts`), back to the graphics setting when driving. Loading screen shows an owner photo from `public/brand/photos/` when the brand manifest lists one (`useBrandFile`).
- New: `src/components/ui/MagnifyDock.tsx` (magnifying selector, no animation library), `.pf-atmos` deep-red atmosphere and one game red (`--color-f1-red` #E3001B).
- Inherited files changed: `src/app/globals.css` (f1-* classes), `src/components/home/HomeHub.tsx` (team names, livery pick saved as `liveryId`), `src/components/menu/LoadingScreen.tsx` (team car and team line), `src/components/hud/RaceResults.tsx`, `TimingPanels.tsx`, `PodiumOverlay.tsx` (display names), `src/lib/track-data.ts` (team liveries appended to `SELECTABLE_LIVERIES`, `liveryById`; `LIVERIES` order unchanged, so `visual-fx.ts` indexes are unchanged), `src/lib/drive-session.ts` (the player's car resolves team liveries), `src/types/f1.ts` (`LiveryId` admits `team-<slug>`).

## Licence decision

Owner confirmed on 2026-11-25, with the owner's mentor, that the pinned commit is used as MIT; the owner handles all legal review.
