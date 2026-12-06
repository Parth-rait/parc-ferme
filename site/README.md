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
npm run build      # dist/, with the linked pages copied to dist/apps/
```

## The landing page

`index.html` is the landing page: a scroll film after a driver-site layout (an inset rounded film under giant
condensed type, a gridded paper ground, skewed wipes, pinned horizontal runs, black cards that turn red). It ends in
four rooms: World (port 3100), Pit Wall (5173), Halo Spark (4175) and Experiments (this site's archive, Lab
workspace and explainers). The 3D archive that used to be `index.html` is now `front-door.html`, unchanged.

- Code: `src/landing/main.ts` (scroll, pins, overlay), `machine.ts` (the 2026 prototype GLB with streamlines),
  `rooms.ts` (the four rooms), `landing.css`. Smooth scroll: Lenis (MIT). Type: Antonio and Manrope (OFL).
- Media in `public/media/landing/` are recordings of our own software (World, Halo Spark, the archive) and a Pit
  Wall screenshot, each labelled SCREENSHOT on the page; World output is MODELLED. The streamlines are labelled
  ILLUSTRATIVE. The only figures shown are the gate test counts, read from `GATES` in `src/registry.ts`.
- No asset, font or logo of the reference site is used.

## How it moves

- Scroll drives the camera down a world tree: a trunk of stacked chrome hubs with winglet ribs, iridescent leaves
  and blossom clouds, a branch out to every card and roots under the last one, over a nebula backdrop in the same
  colours. The cards hang on the branches, spaced apart; scrolling turns the tree,
  and dragging sideways or pressing the arrow keys turns it a card at a time. In the opening, dragging spins the emblem.
- Each card opens a detail view at `#/archive/<slug>`. Escape or scrolling closes it.

## What it is and is not

- It computes no numbers and shows none of its own. Statuses and facts come from `src/registry.ts`, and each entry
  names its source in the repository (`.parc/gates`, `docs/IMPLEMENTATION_STATUS.md`, `config/models.yaml`, and so on).
- Every detail frame carries a provenance label: `MEASURED` (the gate chart, drawn from `.parc/gates/W0-W2.json`),
  `SCREENSHOT` (the World's home hub, `public/media/world-home-hub.jpg`, also shown on the W0 row of the Flight
  Recorder), `DOCUMENTED` (the Claude build team, from `BUILD_PROMPT.md`) or `ILLUSTRATIVE` (motion design and diagrams).
- Pit Wall Replay (Neeti, Track A) comes first. It links to `ui/` on GitHub and to the dashboard's own dev server; its
  frame is a layout drawing until a real screenshot is added.
- The existing applications stay independent. `web/baseline/mech-v0` is served unchanged at `/apps/machine/`, and
  `web/explainers/` at `/apps/explainers/` (ers.html, aero.html). A page that is not in the repository returns 404 and
  the detail view says so, with a labelled placeholder. Both folders are copied beside the build.
- Still waiting on real material: Meridian and Swarm (architecture), the HPC result files for the Simulation charts,
  `web/explainers/ers.html` and `aero.html`, a Pit Wall screenshot, and the Aider task logs.

## Files

| File | Role |
|---|---|
| `src/registry.ts` | content and evidence registry, Flight Recorder timeline |
| `src/scene.ts` | three.js stage: emblem, racing-line ribbon, dust, world tree, backdrop, CSS3D cards, camera path |
| `src/main.ts` | preloader, scroll, nav, filters, search, detail view, hash routes `#/archive/<slug>` |
| `src/visuals.ts` | generative visuals, workshop diagrams, the measured gate chart |
| `public/media/` | real screenshots |
| `vite.config.ts` | serves and copies the linked pages under `/apps/` |
| `src/audio.ts` | ambient sound synthesised with Web Audio, off by default |
| `src/styles.css` | the design system |

Reduced motion is honoured: no smoothing, drift, grain or glitch animation.
# Lab workspace

The first-party Lab workspace is served at `/lab.html`. It browses the generated historical results catalog and the platform's registered runs/artifacts, and can launch the allow-listed standalone synthetic Lab benchmark. Development uses the Vite `/api` proxy to `127.0.0.1:8080`; deployments must send that API prefix to the Rust platform service. See `../docs/LAB_WORKSPACE.md` for catalog generation, API configuration and provenance boundaries.
