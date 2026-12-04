# Team looks and premium UI: design

Status: APPROVED by Parth 2026-12-02 with the branding amendment below. Target UI: the owner's F1_24_Racing_UI_Collage.png. Date: 2026-12-02. Scope: `world/` presentation only. Not committed.

## Intent and why
The owner wants the World app to feel like a premium standalone racing game, "exactly as my references" (the F1 24 / F1 25
style menu screens and the owner's concept collages), and far from the upstream LibreCorsa look. Local use only.
Each of the six teams gets its own car colour scheme, shown on the loading screen and the team/car selection.
The owner dropped the full livery editor: "livery just needs different colours".

## Goals
1. Six original team looks (three colours + a stripe/fade style), one source of truth.
2. Loading screen, team selection, Home, Quick Race, Garage, HUD, Results, Settings rebuilt to the references' layouts,
   hierarchy, spacing and interaction patterns, with our own fonts (Saira, Titillium Web), art and fictional names.
3. Keyboard/controller behaviour preserved (ENTER, ESC, Q/E, arrows, existing focus nav).
4. Every number on screen comes from the field data, car-spec (lc26-data) or live race state, tagged as before.

## Non-goals and anti-goals
- No livery editor, no panel-level paint, no sponsor/decal placement, no save/load of custom liveries.
- AMENDED 2026-12-02 (owner): F1 branding is allowed, because this is a local, non-commercial demo. The UI uses real team names,
  driver names, numbers, codes and team colours, and "F1"/"Grand Prix" wording, as a display-only map over the field's
  fictional names (`team-looks.ts`), so field data and run ids do not change. Logo and photo artwork is shown only from
  files the owner puts in `world/public/brand/` (Claude does not redraw logos); without a file the UI shows a text/colour mark.
  LibreCorsa's hidden Oracle Red Bull decal livery stays hidden: that is an asset-licence matter (CLAUDE.md D41), not branding.
- No invented gameplay (no AI-count/difficulty/damage options the sim does not have), no invented telemetry.
- Anything the sim does not record shows as "not recorded", never a made-up value.
- Failure even if it "works": canonical race hash dcad55fe... moves, or a screen becomes a static mockup.

## Constraints (from CLAUDE.md and f1/CLAUDE.md)
Do not touch `src/lib/sim/` or `scripts/parc/`. Do not edit `config/world/field_2026.json` or its copy (moves run ids;
carLevel change stays a separate owner decision). Every changed inherited file goes in `PATCHES.json` (via
`scripts/rules/write_world_patches.py`) with the header line, and in `UPSTREAM.md`. Failing test first, smallest change,
then `make verify` and `npm run verify` in `world/`. No new libraries unless unavoidable. Palettes are display values,
marked ASSUMED in the file.

## Approaches considered
A. Static renders everywhere: cheap and safe, no orbit. B. Live 3D everywhere: best looking, but the loading screen
runs while the car GLB is still downloading, and it adds GPU load on an 8 GB Mac. C. Hybrid (CHOSEN by owner):
static renders for loading and the team carousel, the live orbiting car in the Garage, all reading one palette file.

## Design
**Palette file** `world/src/data/team-looks.ts` (new, not an inherited file): per team slug (the six in `field.ts`):
`primary`, `secondary`, `accent`, `style` (one of cut-lines, split, fade, carbon-raw, stripe, solid-two-tone), `number`.
`liveryFromLook(look): LiveryConfig` feeds the existing `rig.setLivery` (3 colours; no decals). Tests: six looks,
valid hex, pairwise distinct primaries, contrast of primary vs secondary above a floor, no blocked real names, mapper
returns a valid LiveryConfig, and the file never imports from `lib/sim`.
**Static renders**: `scripts/render-team-heroes.ts` reads the palette file instead of `teamColorHex`; renders the six
`public/teams/<slug>.webp` plus a three-quarter and front view. Needs the owner's Mac (headless Chromium); I cannot run it here.
**Loading screen** (`components/menu/LoadingScreen.tsx`): event card (circuit, session, laps), selected team hero image on a
dark floor with a team-colour glow, two driver names, progress pill driven by the existing `asset-progress` tasks.
**Team selection** (`TeamsPanel.tsx` + hub): team name large, performance bars from `FIELD_TEAMS` (pace, consistency; car level only
if present), two driver profile blocks, big car image, bottom carousel of the six crests-as-colour-tiles with the selected
tile framed, prompt bar (Q/E change team, ENTER select, ESC back). Team colour drives the accent.
**Home**: left navigation list with one featured action, hero car, next-session card, per the F1 24 / F1 25 main menu.
**Quick Race**: left parameter rows with arrows over the real race-config fields only; right circuit card (track map from
track data, length, corners); one START RACE button wired to the existing launch path.
**Garage**: live car (existing rig) with team look applied, tabs from `car-spec` (Overview, Aero, Power unit, Chassis,
Tyres, Setup), plus a Livery tab that is only the six looks as swatches.
**HUD / Results / Settings**: restyle to the references (position/lap/sector/timing tower/minimap/speed-gear-rpm; table
with selected-driver panel; category list with white selected row). Values only from existing HUD/race state.
**Data screen**: only what `race-history` and lap summaries record; missing series are labelled, not filled.
**Delivery**: phases 0 palette+tests+render script; 1 loading; 2 team selection; 3 Home+Quick Race; 4 Garage; 5 HUD,
Results, Settings, Data. Each phase ends with tests, typecheck, `npm run verify`, patch registration, and before/after
screenshots at one fixed viewport (1920x1080).

## Calls I made (owner to check)
- Build in the working tree phase by phase (backup in `.parc/backup_pre_redesign_2026-12-02/`), not on a separate branch.
- Screenshots need your running `npm run dev`; I cannot start it on your Mac.
- Race Weekend and Data are limited to what the World already has.

## Left to the builder
Pixel specs per screen from the reference images, component names, exact stripe geometry for the static renders.
