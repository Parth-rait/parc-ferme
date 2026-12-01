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

## Licence decision

Owner confirmed on 2026-11-25, with the owner's mentor, that the pinned commit is used as MIT; the owner handles all legal review.
