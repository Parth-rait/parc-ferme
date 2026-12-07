# Halo Spark

Standalone Parc Fermé engineering lab interface. It does not modify or mount inside `site/`; the Site's
`lab.html` links to it.

## Run locally

Requires Node.js 22+ and npm (on this machine Homebrew's default `node` is broken; use
`PATH=/opt/homebrew/opt/node@24/bin:$PATH`). From this directory:

```sh
npm install
npm run dev
```

Open <http://127.0.0.1:4175>. It is separate from the Parc Fermé Site on port 4173. The dev server proxies
`/api/*` to the Rust platform at `127.0.0.1:8080`, and answers `/platform-status` itself so the page can
tell whether the platform is up without a failed request.

### Live platform (optional)

Build with `cargo build --locked` in `platform/` (needs rustc 1.86 or newer), then from the repository root:

```sh
PLATFORM_DATABASE_PATH="$PWD/outputs/halo_spark_dev/platform.sqlite" \
PLATFORM_REPO_DIR="$PWD" PLATFORM_OUTPUTS_DIR="$PWD/outputs" \
PLATFORM_LAB_PYTHON="$PWD/.venv/bin/python" \
PLATFORM_WORLD_GGV_REL_PATH=outputs/world_inputs/phase11_world_ggv/ggv_capability.json \
PLATFORM_WORLD_QSS_INPUTS_REL_PATH=outputs/world_inputs/catalunya_ref_lap2/qss_inputs.json \
./platform/target/debug/platform serve
```

Without it, the page shows the pinned recorded output and says so.

## What the page contains

One design language for the page and the workbench: a grey studio ground, bare-metal models, black and
white photographs, and three voices of type (heavy uppercase Inter Tight for headings, thin italic
Newsreader for figures, small uppercase labels on hairline rules). One orange, for marks only.

- **Hero.** A Ferrari F40 in bare metal, turning as the page scrolls; the title lifts away at the end.
- **Figures.** Four rows from the pinned comparison, each labelled modelled, with a note that they belong
  to the World's simulated 2026 car, not to the cars pictured.
- **Heritage.** Archive photographs, 1957 to 1991, in a strip that moves sideways while the section is
  pinned (wide screens; a plain horizontal scroller otherwise).
- **01 Machine.** A Ford GT40 Mk II on a turntable, then three historic engines in photographs.
- **02 Interface.** Text on the dark ground, no model.
- **03 Method.** Envelope, Solve, Compare, and one chart: the Lab's and the World's speed along the lap,
  drawn in as the section scrolls, with a data table.
- **Data.** Every value of the comparison as a row, the recorded differences and the source.
- **The workbench** (`#workbench`; Esc, Back and Done close it): the same rows, rules, type and charts as
  the page. Live platform runs appear only here, labelled with their run id; the landing page shows only the
  pinned, hash-checked artifact.

### Motion

`lenis` (MIT) smooths the wheel, and one frame loop reads the scroll once for every scroll-linked piece
(`src/motion.ts`): the 3D stages, the pinned gallery, the drawn trace and the hero exit. It was added because
the page's motion depends on a smooth, continuous scroll value; it stops while the workbench is open.
With `prefers-reduced-motion` there is no smoothing, no pinning and no reveal, and each model holds one pose.

### Models

`src/stage.ts` draws every model with one WebGL renderer behind the page, only when the scroll or the size
changes. Each `[data-stage]` section is a tall track with a sticky window; the model is posed by how far the
track has been scrolled. Every material is replaced with bare metal, rubber or dark glass, which also removes
badges and livery. A stage whose model does not load collapses to its text.

The models are expected at `public/models/f40.glb` and `gt40.glb`:

| File | Model | Modeller | Licence |
| --- | --- | --- | --- |
| `f40.glb` | [Ferrari f40](https://sketchfab.com/3d-models/ferrari-f40-52a66c41cfcd4f999fb1b1c49bf24d70) | BlackSnow02 | CC BY 4.0 |
| `gt40.glb` | [Ford GT40 Mark II](https://sketchfab.com/3d-models/ford-gt40-mark-ii-wwwvecarzcom-16e6376958604b3d83b541ee67f4b4c9) | heynic (www.vecarz.com) | CC BY 4.0 |

**Exception to CLAUDE.md invariant 12, approved by the owner on 2026-12-07 for Halo Spark only.** These are
fan models of real, branded cars and parts. The licence covers the modellers' work, not Ferrari's, Ford's or
McLaren's designs or marks. They are shown unbadged in bare metal, credited, on a non-commercial homage page,
with a non-affiliation line. The World and the rest of Parc Fermé keep the generic car.

How the files were made (look-dev, not part of the build): the owner downloaded each source from Sketchfab.
The two cars came as OBJ, converted with obj2gltf 3.2.0, then baked with gltf-transform 4: every material is
renamed to its finish (`body`, `chrome`, `dark`, `graphite`, `rubber`, `glass`) and given that finish's PBR
values; textures and UVs are dropped; meshes are joined, welded, lightly simplified and meshopt-compressed.
`finishFor` in `src/stage.ts` takes a baked name as it is. Results: `f40.glb` 1.35 MB (about 186k triangles),
`gt40.glb` 0.98 MB (about 116k triangles). The GT40's paint becomes body metal; its trim and interior
graphite; the parts the source marks transparent become dark glass; its number roundel stays as a blank disc.

The MP4/4 steering wheel (kenkento.zapater) was shortlisted but came only as a Blender file; the owner chose
to leave it out, so the Interface section is text only and the wheel is not credited.

In dev, `?standin` loads the World's own car into every stage, to check motion before the models are present.

### Photographs

The archive photographs live in the owner's brand folder, `world/public/brand/photos/archive/` (CLAUDE.md
invariant 12), with `credits.json` giving each file's caption, year, photographer, licence and Commons source.
They were downloaded from Wikimedia Commons and resized to at most 2400 px (plus a 1200 px variant); nothing
else was changed. The dev and preview servers serve them at `/archive/`, and `vite build` copies the folder to
`dist/archive/`. The page builds the gallery and the footer credits from `credits.json`. Captions name people
and cars only; they say nothing about anyone's ability (invariant 11). CC BY-SA files keep their licence.

### Look-dev

`metal-preview.html` renders the World's prototype in metal finishes (`?finish=…&studio=…&view=…`); in dev,
`&save=<name>` writes `look-dev/renders/<name>.png` through a dev-only endpoint. Its stills in `public/renders/`
are no longer used by the page.

### Fonts

Inter Tight and Newsreader (both SIL Open Font License), self-hosted through `@fontsource`: Inter Tight 800
for headings and labels, 300 to 500 for text; Newsreader 200 and 300 italic for figures, in place of the
reference's thin italic serif.

### Charts

One chart kit (`src/charts.ts`) for page and workbench: hairline grid, the Lab's line in the orange, the
World's in dashed ink, labels at the line ends, a grey ramp for magnitudes, and a data table under each.
Ink fails the palette validator's chroma and lightness checks on purpose (it is grey); orange against ink
passes separation (ΔE 40.9 normal, 31.7 worst colour-vision case) and contrast, and identity is also carried
by dash and label.

### No longer used

`src/scene.ts`, `src/clouds.ts`, `public/renders/`, `public/apps/`, the RISE outline in `public/data/`, `loadOutline` and `loadApp`
in `src/data.ts`, and the `@fontsource/chakra-petch` and `@fontsource/share-tech-mono` packages are left from
the previous version and are not imported. They are kept until someone decides to delete them.

## Pinned data (`public/data/`)

The page checks each file's SHA-256 in the browser before using it (`src/evidence.mjs`, `PINS`):

| File | What it is |
| --- | --- |
| `qss_world_comparison.json` | the runner's `parc.lab.qss_world_comparison/1` artifact |
| `world-laps-catalunya-ref.json` | the World `laps.json` the artifact hash-pins in `source_files` |
| `world-ggv-capability.json` | the World GGV capability export |
| `lab-graph-catalog.json` | the graph catalog the artifact pins in `configuration.graph_catalog` |

The landing page shows only this pinned, hash-checked comparison. Figures from a live platform run appear only
in the workbench, labelled with their run id.

`rise-motordrome-outline.json` (RISE Motordrome © 2026 Alp Yalay, CC BY-NC-SA 4.0) and the two explainer copies in
`public/apps/` still have pins in `PINS` from the previous version, but the page no longer loads them. They are
still copied into `dist/` by `vite build`, so the build carries a non-commercial file that nothing shows; delete
them, or move them out of `public/`, if that matters.

`graph-catalog.json` and `recorded-lab-graph-result.json` are older files the page no longer reads. The
browser-side screening model was removed: the page computes no figures.

## Check

```sh
npm run check
```
