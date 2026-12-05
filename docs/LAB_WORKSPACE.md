# Registered graph execution

The Lab workspace includes a registered World GGV → Lab envelope → QSS graph. The page reads its title, parameter choices, hashes, and pinned input references from `/api/v1/lab/graphs`, submits through the normal platform run endpoint, polls the persistent run, and displays registered artifact content. Only supported parameters are accepted; the request cannot include user code or user filesystem paths.

# Lab data workspace

The Lab workspace combines three clearly separated views:

- **Historical catalog:** read-only rows generated from the results source tree. The catalog generator copies source values and only aggregates counts; the API filters and pages these rows without changing their metrics.
- **Platform runs:** current run manifests and artifacts registered in the platform database. Every artifact retains a relative source path and SHA-256 checksum.
- **Source readiness:** the `/api/v1/systems` checks for Lab and World are shown alongside the workspace. Measured data is optional and can enter Track B only through Track A's published interface. There is no direct Pit Wall dependency in Lab run submission.

The `site/lab.html` page is the workspace UI. It calls the platform's `/api/v1/lab/catalog`, `/api/v1/runs`, `/api/v1/runs/{id}`, `/api/v1/runs/{id}/artifacts`, `/api/v1/systems`, and `POST /api/v1/runs` routes. In Vite development, `/api` proxies to `http://127.0.0.1:8080`; deployment must route the same origin prefix to the platform service.

## Generate and connect the historical catalog

Keep the catalog source tree outside the repository if it contains large or restricted outputs. Generate the small catalog index into the ignored `outputs/` tree:

```sh
make results-catalog RESULTS_INPUT=/path/to/results_catalog_input
```

The input root must contain `results/` and `results_2026-12-04/`. The output is `outputs/catalog/catalog.json`; configure a different path with `PLATFORM_CATALOG_JSON`. Catalog rows retain their original source paths and labels. A missing or invalid catalog is reported as unavailable, not as an empty successful catalog.

## Run locally

Start the platform API with the same outputs and catalog paths used by the workspace, then start Vite:

```sh
PLATFORM_OUTPUTS_DIR="$PWD/outputs" PLATFORM_CATALOG_JSON="$PWD/outputs/catalog/catalog.json" make platform-build
cd platform && PLATFORM_OUTPUTS_DIR="../outputs" PLATFORM_CATALOG_JSON="../outputs/catalog/catalog.json" cargo run -- serve
```

In another terminal:

```sh
cd site && npm run dev
```

Open `http://localhost:4173/lab.html`. The synthetic benchmark runs without Pit Wall or World. Its output stays labelled synthetic/modelled. World entries are identified from their original run records; importing measured data remains pending a published Track A dataset bundle and explicit import contract.

## Data boundaries

- The historical catalog is immutable input for browsing; filtering does not calculate new experiment metrics.
- Platform runs remain separate records with execution, assessment, and verdict statuses kept distinct.
- A registered run artifact is not automatically promoted to a curated research dataset. Dataset schemas, units, and provenance must be supplied and validated before such promotion.
- Measured imports are opt-in and must carry the Track A publication's source and provenance. Raw Pit Wall endpoints are not a Lab ingestion interface.
- World simulation output remains `MODELLED`; real data is never inferred from a missing source or an empty catalog.
