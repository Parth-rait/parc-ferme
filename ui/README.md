# Pit Wall Replay dashboard (Track A, A5)

React, Vite and TypeScript. It talks to the API only and computes no numbers: every value on screen is
an API value with its evidence label (`MEASURED`, `INFERRED`, `MODELLED`, `CITED`, `ASSUMED`) and its
mode (`ex_ante` or `ex_post`). Neutral greys and one accent; no team colours, logos or F1 branding. Each car has a colour from a neutral 20-colour palette handed out by sorted driver code (`src/palette.ts`), not tied to any team.

## Run it

Needs the cleaned race tables in `data/clean` (the API reads them locally).

```
# 1. the API (from the repository root), http://localhost:8000
uv run --extra track-a uvicorn parc.api.app:app --port 8000

# 2. the UI, http://localhost:5173
cd ui && npm install && npm run dev
```

Open `http://localhost:5173/?race=2024_monza&lap=38` to land on a race and cut. The API address is
`VITE_API_URL` (default `http://localhost:8000`). The API allows only the `localhost:5173` origin.

## Commands

| Command | Does |
|---|---|
| `npm run dev` | Vite dev server on 5173 |
| `npm test` | Vitest: `src/charts.test.ts`, `src/modes.test.ts`, `src/polish.test.ts` and `src/api.test.ts` (no browser, no network) |
| `npm run build` | `tsc --noEmit` then the production build into `dist/` |
| `npm run gen:api` | Regenerates `src/api.gen.ts` from `openapi.json` |
| `make ui-install`, `make ui-test`, `make ui-build` | The same, from the repository root |
| `make up`, `make down` | `docker compose up -d --build` and `down` (the `ui` service) |

If the API changes, regenerate its schema and the types, then fix what the compiler flags:

```
uv run --extra track-a python scripts/export_openapi.py
cd ui && npm run gen:api && npm run build
```

## Layout

- `src/api.ts` typed fetch layer (types from `src/api.gen.ts`, hand-written payload shapes in `src/types.ts`).
- `src/charts.ts` pure functions (no React): `buildCharts`, `maxLapPlotted`, `trackMap`, `racePicker`, `tableCells`, `whatIfPanel`, `auditPanel`, `towerRows`, `evidenceSummary`.
- `src/App.tsx` the shell (race, cut, play, mode state); `src/components/` one component per panel.
- `src/compare.ts`, `src/whatif.ts`, `src/fullrace.ts` pure functions for the three other modes (lap picker, requests, tables, traces, audit sides).
- `src/palette.ts` driver colours; `src/glossary.ts` the plain-English help text (glossary, verdict meanings, "How to read this").
- `src/modes/` one view per mode, registered in `src/modes/index.tsx`: Replay, What-If, Compare Laps and Full Race.

`src/fixtures.ts` holds synthetic test fixtures with the real payload shapes (no real timing data is committed).
Screenshots go to `ui/screenshots/` (gitignored).
