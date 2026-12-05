# Parc Fermé site

The front door to Parc Fermé: one scroll-driven 3D page that indexes the World, the Machine, the Laboratory, the
Simulation, the Workshop and the Films, plus the research archive and the Project Flight Recorder.

Its interaction design follows the Active Theory reference (a black WebGL stage, a pill navigation with a sound
line, a scroll-driven camera, glass cards with glitched titles orbiting a spine, an index panel and a chamfered
detail view). Everything here is our own: geometry, shaders, copy, synthesised sound and the open-licence fonts
(Chakra Petch and Share Tech Mono, both OFL). No Active Theory asset, font or code is used.

```
npm install
npm run dev        # http://localhost:4173
npm run build      # dist/, with the car viewer copied to dist/apps/machine
```

## What it is and is not

- It computes no numbers and shows none of its own. Statuses and facts come from `src/registry.ts`, and each entry
  names its source in the repository (`.parc/gates`, `docs/IMPLEMENTATION_STATUS.md`, `docs/investigations`, and so on).
- Card and detail animations are motion design. The detail frame labels them `ILLUSTRATIVE · motion design, not data`.
- Meridian, Swarm and the Workshop are marked "Awaiting real architecture": their diagrams are placeholders until
  the real modules, memory flow and agent lifecycle are documented.
- The existing applications stay independent. The Machine embeds `web/baseline/mech-v0` unchanged (served at
  `/apps/machine/`); the World links to its own dev server.

## Files

| File | Role |
|---|---|
| `src/registry.ts` | content and evidence registry, Flight Recorder timeline |
| `src/scene.ts` | three.js stage: emblem, racing-line ribbon, dust, spine, CSS3D cards, camera path |
| `src/main.ts` | preloader, scroll, nav, filters, search, detail view, hash routes `#/archive/<slug>` |
| `src/visuals.ts` | generative card and detail visuals |
| `src/audio.ts` | ambient sound synthesised with Web Audio, off by default |
| `src/styles.css` | the design system |

Reduced motion is honoured: no smoothing, drift, grain or glitch animation.
