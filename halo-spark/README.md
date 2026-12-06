# Halo Spark

Standalone Parc Fermé engineering lab interface. It does not modify or mount inside `site/`.

## Run locally

Requires Node.js 22+ and npm. From this directory:

```sh
npm install
npm run dev
```

Open <http://127.0.0.1:4175>. This is intentionally separate from the Parc Fermé Vite site on port 4173. The development server proxies `/api/*` to the Rust platform at `127.0.0.1:8080` when it is running.

## What the demo contains

- Full-screen Three.js showroom with the actual F1 2026 prototype GLB used by World, an interactive orbit response, and a procedural 3D fallback.
- The actual World GGV capability export from `outputs/world_inputs/phase11_world_ggv/ggv_capability.json`. The page verifies its SHA-256 before plotting it.
- Recorded Rust-to-Lab QSS graph output in `public/data/recorded-lab-graph-result.json` for demo context. The original run used a MODELLED World GGV input and a SYNTHETIC track line; it is not a real circuit lap.
- A runnable, explicitly labelled local model preview with adjustable segment length, grip scale, and top-knot policy.
- A separate live graph submission button. It submits to Rust only when the platform API is available; it never reports offline demo output as a platform run.

## Check

```sh
npm run check
```
