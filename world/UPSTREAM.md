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

Three inherited simulation files carry Parc Fermé hooks: the W2 rules hooks in two and the W3 race-control hook in one (owner-approved; each
diff was shown first). UI, licence-safe content selection and design updates are also recorded in `PATCHES.json`. `UPSTREAM.json`
contains the complete file, hook and SHA record synchronized with that manifest. Every simulation hook is a public field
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

Screens rebuilt to the layouts of the owner's F1 24 reference collage, with real team and driver names as a display layer (D75). No simulation file changed.

- New: `src/data/team-looks.ts` (six team looks, twelve driver looks, team liveries), `scripts/verify-team-looks.ts`, `src/components/ui/BrandMark.tsx` (logo slot, `public/brand/`), `src/components/home/GarageViewer.tsx` (live studio car: the World's own LC26 GLB and rig, three.js OrbitControls and RoomEnvironment, no new library).
- Rebuilt (Parc Fermé files): `HubGrid.tsx` (main menu), `TeamsPanel.tsx` (team select), `QuickRace.tsx` (custom race), `GarageShowroom.tsx` (Overview / Car data / Livery), `scripts/render-team-heroes.ts` and `scripts/car-thumbs/render-team.ts` (renders read the team looks).
- Team liveries: `scripts/build-team-liveries.ts` draws `public/cars/f12026/liveries/team-<slug>/decals.svg` (stripes, fades, cut lines, numbers and team names; Saira, SIL OFL, embedded), projected onto the body by the existing `render/livery-decals.ts` through `teamDecals()` in `src/data/team-looks.ts`. No logos. The hero renders and the Garage use the same files.
- Single-player World: `src/components/menu/TitleMenu.tsx` no longer lists Multiplayer or the weekly challenge (`PARC_FERME_ONLINE = false`; the code stays, unused). `src/lib/drive-session.ts` hides the racing line while a menu is open (it is a driving aid). Garage studio (`GarageViewer.tsx`): 2x pixel ratio cap, overhead light-strip reflections, contact shadow, per-material finishes (clearcoat paint, gloss carbon, matte tyres, metal rims); garage page only, the race renderer is unchanged.
- `/play` title menu (`TitleMenu.tsx`): Parc Fermé brand and team chip, red Drive card, rail tiles with hover lift and press feedback, glass session panel, CSS light ribbons that follow the pointer (no second WebGL context; still under reduced motion). Menus draw at up to 2x pixel ratio within ~5 MP (`drive-session.ts`), back to the graphics setting when driving. Loading screen shows an owner photo from `public/brand/photos/` when the brand manifest lists one (`useBrandFile`).
- New: `src/components/ui/MagnifyDock.tsx` (magnifying selector, no animation library), `.pf-atmos` deep-red atmosphere and one game red (`--color-f1-red` #E3001B).
- Inherited files changed: `src/app/globals.css` (f1-* classes), `src/components/home/HomeHub.tsx` (team names, livery pick saved as `liveryId`), `src/components/menu/LoadingScreen.tsx` (team car and team line), `src/components/hud/RaceResults.tsx`, `TimingPanels.tsx`, `PodiumOverlay.tsx` (display names), `src/lib/track-data.ts` (team liveries appended to `SELECTABLE_LIVERIES`, `liveryById`; `LIVERIES` order unchanged, so `visual-fx.ts` indexes are unchanged), `src/lib/drive-session.ts` (the player's car resolves team liveries), `src/types/f1.ts` (`LiveryId` admits `team-<slug>`).

## Design pass 4 (Horizon pass, Forza Horizon 5 menu language, 3 December 2026)

Menus restyled on Forza Horizon 5's menu proportions and colours (pink focus, white, teal and plum tiles, yellow screen labels, frosted panels over a blurred world). Front end only: no simulation, data or race-logic file changed; every handler, key, pad binding and stored setting is the one it was.

- New: `src/components/home/BootLoader.tsx` (boot loading screen, once per browser session: preloads the menu art, team renders and fonts with a real count, then any key, click, tap or pad button), `public/menu-art/whatif-{front,side,rear}.webp` and `-blur.webp` (Blender renders of the What-If Lab car).
- Rebuilt (Parc Fermé files): `HubGrid.tsx` (tile grid: Race Weekend, Teams, Quick Race hero, Garage, Drive now / Data / About strips), `TeamsPanel.tsx`, `QuickRace.tsx`, `GarageShowroom.tsx`, `CircuitSelect.tsx` (fh-* panels and tiles; `MagnifyDock` no longer used by these screens).
- Inherited files changed (hook `design`): `src/app/globals.css` (tokens: game accent pink #FF1F8E, `fh-*` colours, and the `fh-*` / launcher classes in a last components layer), `src/app/layout.tsx` (loads Big Shoulders Display as `--font-tile`), `src/components/home/HomeHub.tsx` (status chips, LB/RB tab strip, BootLoader, About and Data screens), `src/components/menu/LoadingScreen.tsx` (FH5-style event card over the studio render; loading logic unchanged), `src/components/menu/TitleMenu.tsx` (brand, chips, labels and prompt dock).
- Livery renders (4 December 2026): the What-If Lab Blender car (`f1_whatif.blend`, outside the app) painted in each of the nine liveries a player can pick (`SELECTABLE_LIVERIES`; the hidden Oracle Red Bull livery is left out), one `.blend` per livery, by `make_livery.py` (outside the app, Blender in background mode). Its three paint materials and the procedural `MAT_Livery` take the livery's primary, secondary and accent; tyre bands keep the compound colours; the number and side name are the team's (as the team decals: first driver's number, short team name). Output in `public/menu-art/liveries/`: front, side and rear stills, a blurred backdrop, a card picture and a 36-frame turntable (transparent) per livery, about 13 MB.
- New: `src/data/livery-renders.ts` (where the renders are), `src/components/home/LiveryTurntable.tsx` (drag-to-turn car from the turntable frames, turns by itself when idle, not under reduced motion). Used by: `TeamCar` (now the Blender car, with the old team render as fallback), the Home hero and Garage tile, Teams (turntable and picker tiles), the Garage livery picker, the hub's blurred backdrop, the boot loader slideshow, the `/play` loading screen, the title menu's session panel, and the drive setup.
- Inherited files changed (hook `design`): `src/components/menu/FirstRunWizard.tsx` (the drive setup before the first race: FH5 step list, labels, flat tiles, dock and a Your car card; a finished step can be clicked to go back to it; steps, keys and settings unchanged), `src/components/menu/steps/CarStep.tsx` (livery tiles show the renders). The car raced on track was unchanged in this pass (pass 5 puts the Blender car on track).
- Garage 3D car (4 December 2026): the Garage's live showroom (`GarageViewer.tsx`) now loads the Blender car itself, one GLB per livery in `public/menu-art/liveries/models/` (about 3.5 MB each, 32 MB in all), exported by `export_livery_glb.py` (outside the app): the procedural livery paint is baked (Cycles, colour only) into one 4096 px texture on a new UV atlas of the seven painted parts; floor, rig, lights, cameras and animation left out. Picking a livery swaps the model; orbit, zoom, the five camera views and the part hotspots work on it (`GarageShowroom.tsx` PARTS carry `whatifPos`, the same points on this car). If a livery has no model or it fails to load, the viewer shows the race car as before. The car raced on track is unchanged.
- To do on the Mac: add `BootLoader.tsx`, `LiveryTurntable.tsx` and `livery-renders.ts` where the register lists new files, keep the inherited files above (five, plus `FirstRunWizard.tsx` and `CarStep.tsx`) in the DESIGN list of `scripts/rules/write_world_patches.py`, and regenerate `world/PATCHES.json`.

## Design pass 5 (official colour schemes, the Blender car on track, an F1 garage, 4 December 2026)

Looks only, as pass 4: nothing under `src/lib/sim/` or `scripts/parc/` changed, so the canonical race hashes are the same.

- Team liveries repainted in the six teams' 2026 colour schemes (McLaren MCL40, Red Bull RB22, Mercedes W17, Ferrari SF-26, Aston Martin AMR26, Williams FW48), read off photos of the 2026 cars (Wikimedia Commons, FIA F1 Austria 2026) and the cars' livery write-ups. Colours and where they go only: no sponsor marks and no team logos (invariant 12). `official_layouts.py` (outside the app, beside `make_livery.py`) rebuilds `MAT_Livery` as a stack of painted zones on the car's object coordinates and gives the single-colour parts (wings, mirrors, fences, floor edge) their own paints. Stills, blurs, cards, turntables and the Garage GLBs of those six liveries re-rendered; the three fictional liveries are unchanged.
- The Blender car on track: `public/menu-art/liveries/models/race/` holds a race GLB per rendered livery (1024 px paint, meshopt-compressed, about 0.9 MB each, 8 MB in all). New `src/lib/whatif-car-model.ts` turns one into a template in the LC26 rig's node contract (LC26 / BODY / WHEEL_xx / SUSP_xx / DISC_xx, wheel centres and camera anchors in the root's extras; parts merged per material, about 50 draw calls a car) and recolours the tyre band per compound. The rig code, telemetry and physics are the same; a livery without a race GLB (the hidden one, decal liveries) keeps the LC26 body.
- Inherited file changed (hook `design`): `src/lib/lc26-car-model.ts`. `loadLc26Template` also waits for the What-If race models (option `whatif: false` skips them); `attachLc26Model` returns a rig that follows its livery: the What-If model of that livery, else the LC26 body (`whatif: false` keeps the original behaviour, as the Garage's fallback uses). The original attach is unchanged, renamed `attachLc26Rig`.
- Garage: the showroom stands in an F1 team garage (new `src/components/home/garage-set.ts`, after photos of the teams' pit garages: epoxy floor with the car's box marked out, graphite panels with the team's colour band and name board, ceiling light panels, monitor gantry, tool cabinets, tyre stacks in blankets, the pit lane through the open front). Procedural, no files. The orbit stays inside the room (max distance 8.2 m). `GarageViewer.tsx` also gives the new paint materials (`MAT_Paint_*`) their clearcoat.
- Team select: new `src/components/home/LiveryModelSpin.tsx`, the team's car as a live 3D model (the Garage GLB) turning continuously and slowly (about 18 s a turn, was 5 s in 36 steps), drag to turn with carry; not under reduced motion. The image turntable stands in while it loads and without WebGL.
- To do on the Mac: add `whatif-car-model.ts`, `garage-set.ts` and `LiveryModelSpin.tsx` where the register lists new files, add `src/lib/lc26-car-model.ts` to the DESIGN list of `scripts/rules/write_world_patches.py`, and regenerate `world/PATCHES.json`.

## Design pass 6 (race graphics: grade, lens, carbon, 4 December 2026)

Rendering only, as pass 5: nothing under `src/lib/sim/` or `scripts/parc/` changed, so the canonical race hashes are the same. The speed the post effects read is the telemetry's, read only.

- New: `src/lib/render/cinematic-fx.ts`. A lens effect at the head of the High and Medium post passes (a sharpen clamped to the neighbours' range, so no halos; a radial speed blur toward the screen edges from about 160 km/h, full by about 340 km/h, none in the middle of the picture and none under reduced motion; a trace of colour fringing in the corners), and a cinematic grade after AgX in place of the plain one (filmic S-curve, saturation plus vibrance, cool-shadow / warm-highlight split tone, soft vignette, fine animated grain that also dithers the sky). Low keeps the grade only. `?grade=classic` puts back the inherited chain (no lens effect, plain grade) for comparison.
- Inherited files changed (hook `design`): `src/lib/render/golden-hour-environment.ts` (`createPostFx` builds the passes with the new effects, adds a Medium pass and `PostFx.setSpeed`; bloom 0.5 / radius 0.78, was 0.4 / 0.7), `src/lib/drive-session.ts` (feeds the player's speed to `postFx.setSpeed` while driving, 0 otherwise).
- `src/lib/whatif-car-model.ts`: the paint's lacquer is full (clearcoat 1, roughness 0.05), the carbon parts (suspension, diffuser, floor beams, wing supports) get a procedural 2x2 twill weave under a thinner lacquer, drawn in the shader from the car-frame position (no UVs or textures) and faded out where a tow is under two pixels so it never shimmers, and texture anisotropy is 16.
- To do on the Mac: add `cinematic-fx.ts` where the register lists new files, add `src/lib/render/golden-hour-environment.ts` to the DESIGN list of `scripts/rules/write_world_patches.py`, and regenerate `world/PATCHES.json`.

## Design pass 7 (a steering wheel for the Blender car, 4 December 2026)

Looks only: nothing under `src/lib/sim/` or `scripts/parc/` changed.

- The What-If Lab car gets a detailed F1 steering wheel, modelled by `add_steering_wheel.py` (outside the app, Blender in background mode) into the base `f1_whatif.blend` and every livery `.blend`: carbon body, two suede grips with finger ridges and thumb rests, the dash screen in its bezel, 15 shift lights (5 green, 5 red, 5 blue), six knurled rotaries with coloured caps, pointer lines and printed tick rings, eleven push buttons, flag lights, shift and clutch paddles on metal pivots, the electronics housing, the quick-release hub and collar, and the column. About 11,400 triangles. Colours and shapes only: no marks or logos. The Garage and race GLBs of all nine liveries were re-exported; the studio stills and turntable frames were not re-rendered.
- `src/lib/whatif-car-model.ts`: the wheel becomes `STEER_BASE` (its +Z along the column), so the rig turns it with the steering; its screen (`INT_DISPLAY`) shows the live dash and its shift lights (`LED_RPM_0`) glow with the revs, as on the LC26 body. The buttons keep their vertex colours when merged. The What-If cockpit camera is pitched down to -11 deg (was -5.9) so the wheel's lights and screen show above the HUD. Race GLBs are now about 1.25 MB each (11.5 MB in all, meshopt).
- Inherited file changed (hook `design`, already listed): `src/lib/lc26-car-model.ts`. With the Display setting "Driver body" on, the What-If car gets the driver figure too, under its own helmet (`extras.pfDriverHelmet`), its gloves on the new wheel's grips.

## Design pass 8 (a clearer racing line, 4 December 2026)

Looks only: nothing under `src/lib/sim/` or `scripts/parc/` changed. The line follows the same path and takes its colours from the same braking logic (`evaluateDynamicBrakingUrgency`, the static braking zones), at the same thresholds.

- Inherited file changed (hook `design`): `src/lib/scene-builder.ts`. The racing line's flat green / yellow / red dashes become soft chevrons pointing the way the cars drive, drawn by a small shader on the same quads (anti-aliased edges, a brighter tip). Where nothing has to be done the line is a faint white (was solid green), so it guides without covering the track; amber from 0.25 urgency to lift, red from 0.62 to brake, more opaque as the urgency rises. It fades out within a few metres of the camera (no dash flickering under the car's nose) and from about 140 m into the distance. Dashes are 1.0 m wide (was 0.88).
- To do on the Mac: add `src/lib/scene-builder.ts` to the DESIGN list of `scripts/rules/write_world_patches.py`, and regenerate `world/PATCHES.json`.

## Licence decision

Owner confirmed on 2026-11-25, with the owner's mentor, that the pinned commit is used as MIT; the owner handles all legal review.
