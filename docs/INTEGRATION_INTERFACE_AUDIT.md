# Historical audit notice

This is an earlier pre-platform audit, retained for its route inventory. Its claims about the absence of the Rust platform, adapters, or `backend_factory` are superseded by [`ARCHITECTURE_CURRENT.md`](ARCHITECTURE_CURRENT.md), [`INTEGRATION_MATRIX.md`](INTEGRATION_MATRIX.md), and [`PHASE_1_BUILD_PLAN.md`](PHASE_1_BUILD_PLAN.md). Use those documents as the current status source.

# Parc Fermé integration interface audit (Task 0)

Date: 2026-12-05. Read-only audit. Blueprint: `~/Downloads/PARC_FERME_INTEGRATION_BLUEPRINT.md` (sections 12 and 14).

## 0. Method, sources and limits

- Repo under audit: `~/Desktop/f1`, checked out on branch `backup/local-2026-12-04` (HEAD `1f674df`, `git log` only).
- Track A (Neeti) code: `~/Desktop/f1_integration_test/`. This is a plain folder copy with no `.git`, so it is cited as-is. It is treated as origin/main for Track A because it contains the `backend_factory` hook. Section 2.3 shows that the Mac working tree does not contain that hook.
- Citations are `path:line`. Where a fact is owner-supplied and not verifiable from the repo, it is labelled OWNER-STATED.
- Not done: no python, node or npm run on the Mac, no HPC jobs, no edits to other files.
- Process note: one `python3` command was attempted on the Mac for a JSON check. The permission layer denied it and it did not run. One `git grep` was run against `origin/main` (read-only) and one `git rev-parse` and one `git branch --show-current` (failed, the copy has no `.git`). None of these changed any state.

Each section below is split into FACTS (with citations) and RECOMMENDATIONS (section 9 and section 8 advice). Gaps are marked NOT FOUND.

---

## 1. FACTS: folder and system boundaries

| System | Location | Evidence |
|---|---|---|
| Lab (Track B model) | `src/parc/lab` (cli.py, plan.py, qss.py, energy_ocp.py, rules.py, ...), `src/parc/learn`, `src/parc/runs` (W8 run lifecycle), `src/parc/runs_api` (read-only run API), `src/parc/core` | `pyproject.toml:12-16` (extra `lab`, Track B), `src/parc/lab/cli.py:144-160`, `src/parc/runs/store.py:21`, `src/parc/runs_api/app.py:1-16` |
| World (simulator) | `world/` (Next.js/TS, `world/src`, `world/scripts/parc/*`), headless entry points `world/scripts/parc/race-export.ts` and `race-canonical.ts` | `world/scripts/parc/race-export.ts:4-6`, `world/package.json` has NO `parc` npm script (grep returned none) |
| World verify scripts | `world/scripts/parc/verify-*.ts` (35 files), e.g. `verify-race-export.ts`, `verify-pit.ts`, `verify-lab-targets.ts`. Top-level `world/scripts/verify-*.ts` is a separate set. | directory listing |
| Track A (Pit Wall, Neeti) | `src/parc/data`, `strategy`, `api`, `mcp`, `agent`, `rules`, and `ui/` (React/Vite) | `~/Desktop/f1_integration_test/src/parc/{data,strategy,api,mcp,agent,rules}`, `~/Desktop/f1_integration_test/ui/README.md:1-4` |
| Bridge (Track B answering Track A's protocol) | `src/parc/bridge/parc_backend.py` (130 lines), `src/parc/bridge/__init__.py` | `src/parc/bridge/parc_backend.py:1-30` (docstring), `:47` (`ParcStrategyBackend`), `:127` (`make_backend`) |
| Site (static team portal) | `site/` (Vite + TS, `site/vite.config.ts`, `site/src/registry.ts`, `site/src/main.ts`) plus `site/public/media/` | `site/vite.config.ts:1-44`, `site/src/registry.ts:1-30`, `site/src/main.ts:1-10` |
| Linked existing apps (served by the site) | `web/baseline/mech-v0/` (car viewer), `web/explainers/` (`ers.html`, `aero.html`) | `site/vite.config.ts:9-12` |
| HPC | `scripts/hpc/*.sbatch` (45 files), `scripts/hpc/sync_to_hpc.sh`, `scripts/hpc/rsync_filter.txt`, `scripts/hpc/setup_env.sh`, `scripts/hpc/setup_world_env.sh` | `ls scripts/hpc/*.sbatch` count 45 |

The Track A FastAPI code is cited from the integration copy. The Mac tree's `src/parc/api/app.py` has the same route decorator lines (657-761), checked by grep. Its other Track A files were not diffed against the integration copy.

---

## 2. FACTS: Track A FastAPI

### 2.1 Routes (integration copy, `~/Desktop/f1_integration_test/src/parc/api/app.py`)

| Method and path | Handler (decorator line) | Request model | Response model | Notes |
|---|---|---|---|---|
| GET `/api/races` | `list_races` (657) | none | `list[RaceEntry]` (`RaceEntry` 168) | from `config/races/*.yaml` via `RaceList` (402, glob at 437) |
| GET `/api/race/state?race_id&cut_lap` | `race_state` (661) | query params | `RaceStateResponse` (190) | cached (state_cache) |
| GET `/api/race/positions?race_id&cut_lap` | `race_positions` (672) | query params | `PositionSamplesResponse` (208) | cached |
| POST `/api/race/compare` | `compare` (685) | `CompareRequest` (128; 2 to 4 `SelectionIn` 121) | `CompareResponse` (223) | |
| POST `/api/what-if` | `what_if` (697) | `WhatIfRequest` (135) | `StrategyResponse` (227) | |
| POST `/api/decision-audit` | `decision_audit` (713) | `DecisionAuditRequest` (147) | `StrategyResponse` (227) | |
| POST `/api/ask` | `ask` (729) | `AskRequest` (156) | `AskResponse` (234) | `status: "unavailable"` unless a model is configured (`env_ask_handler`, 469) |
| GET `/health` | `health` (757) | none | `HealthResponse` (258) | returns `{"status": "ok"}` (758-759) |
| GET `/metrics` | `get_metrics` (761) | none | `MetricsResponse` (271) | |

Shared shapes: `Envelope` (179: `race_id`, `cut_lap`, `backend_name`, `evidence_labels`), `ErrorBody` (249: `code`, `message`, `hint`), `RefusalOrOk` (165), `_ERRORS` (276). Every race-scoped reply is built by `wrap` (602).

Launch: `ui/README.md:13`: `uv run --extra track-a uvicorn parc.api.app:app --port 8000`. Module-level app: `app = create_app(ask_handler=env_ask_handler())` at `src/parc/api/app.py:768`. CORS allows only `http://localhost:5173` and `http://127.0.0.1:5173` (`app.py:82`). Data root: `races_dir` from `PARC_RACES_DIR` or `config/races` (`app.py:103-108`). The UI README says the API needs `data/clean` (`ui/README.md:7`).

Tests: `tests/api/test_app.py` (42 test functions), `tests/api/test_ask_wiring.py` (12), `tests/api/test_refused_catalogue.py` (7). UI tests: `ui/src/*.test.ts` (12 files), run by `make ui-test` (`Makefile:58-60`). Track A pytest line: `Makefile:45` (`$(A_RUN) pytest $(TESTS_A) -q -m "not needs_cache"`). Package config: `pyproject.toml:38-40` (`testpaths = ["tests"]`).

Contract artifact: `ui/openapi.json` (paths `/api/ask`, `/api/decision-audit`, `/api/race/compare`, `/api/race/positions`, `/api/race/state`, `/api/races`, `/api/what-if`, `/health`, `/metrics`; grep lines 723-1169). Regenerated types: `ui/src/api.gen.ts` (`ui/README.md`, command `npm run gen:api`).

### 2.2 Track A MCP server (stdio)

`src/parc/mcp/server.py` (integration copy). Entry `main` at 667. Config `ServerConfig` at about 110-125. Relevant options: `--strategy-config` (`PARC_STRATEGY_CONFIG`, `server.py:34`).

### 2.3 Backend hook: present on origin/main and in the integration copy, ABSENT on the Mac working tree

- Integration copy: `src/parc/mcp/server.py:122` (`backend_factory` field), `:157` (`--backend-factory`, env `PARC_MCP_BACKEND_FACTORY`), `:169`, `:425`. Tests: `tests/mcp/test_backend_factory.py:37, 74-76`.
- origin/main (`git grep` in `~/Desktop/f1`): same lines (`src/parc/mcp/server.py:122, 169, 425`).
- Mac working tree `~/Desktop/f1/src/parc/mcp/server.py` (674 lines): no `backend_factory` or `PARC_MCP_BACKEND_FACTORY` match.

Consequence: Track B's bridge cannot be selected by the MCP server in the Mac tree. The hook must be merged before any bridge work.

### 2.4 Strategy backend selection

`config/strategy.yaml:8`: `backend: baseline_v1`, and the comment says Track B's name is `advanced_ecm_v1`. The default therefore remains Track A's baseline. The bridge is unavailable for every race by design (`src/parc/bridge/parc_backend.py:1-12`, `status="unavailable"`).

---

## 3. FACTS: Lab run entry points

### 3.1 CLIs

| Entry | Evidence | What it does |
|---|---|---|
| `parc-lab demo` (console script) | `pyproject.toml:28-29` (`parc-lab = "parc.lab.cli:main"`), `src/parc/lab/cli.py:144-160` | runs `run_demo()` (synthetic QSS, energy OCP, one-stop strategy) and writes `outputs/synthetic_demo_result.json` (`cli.py:157-160`). Only subcommand is `demo` (`cli.py:147`). |
| `python -m parc.learn.real_run` | `src/parc/learn/real_run.py:3` (usage), args `:239-244` (`--clean-root` default `data/clean`, `--config-dir` default `config/races`, `--out` required, `--episodes`, `--workers`, `--seed`) | the RL learning run on real cleaned data; writes `outputs/learn/<name>/summary.json` (the `rl_lab` kind in `runs_api`). |
| W8 `RunStore` + `run_request` | `src/parc/runs/store.py:102` (class), `:181` (`create_run`), `:273` (`complete`), `src/parc/runs/orchestrator.py:136` (`run_request`) | Python API only. No CLI and no `argparse` in `src/parc/runs/` (grep). Callers: tests only (`tests/runs/*.py`, `tests/world/test_engine.py:489-554`). |
| W6 corpus | `src/parc/runs/w6_corpus.py:132` (`make_run_plan`), `:116` (`run_id`), `scripts/w6_make_corpus.py` | writes `outputs/w6/pilot/<id>/w6_run.json` and `timing.json`. |
| HPC wrappers | `scripts/hpc/*.sbatch` (45), e.g. `scripts/hpc/learn_real.sbatch:19` (`PY=$HOME/envs/parc-full/bin/python`) | Slurm `--partition=rtx`, `--account=general` (e.g. `scripts/hpc/race_job.sbatch`, `learn_real.sbatch`). |

### 3.2 W8 runs API (read-only)

File: `src/parc/runs_api/app.py`. App: `create_app(outputs_root)` at `:154`, module app `app = create_app()` at `:199`. Default root is `outputs/` (`:23`).

| Method and path | Handler line | Returns |
|---|---|---|
| GET `/health` | `:161` | `{"status": "ok"}` |
| GET `/runs?limit&offset` | `:165` | `{total, offset, limit, runs[]}` (`limit` 1 to `MAX_LIST`=200, `:25`) |
| GET `/runs/{run_id}` | `:178` | summary record + `manifest` and `summary` (capped at `MAX_JSON_BYTES`=256000, `:24`) |
| GET `/runs/{run_id}/provenance` | `:189` | `{id, kind, provenance{}}` |

Discovery (`discover`, `:62`) scans only three locations: `outputs/w6/pilot/*/w6_run.json` (+ `timing.json`), `outputs/learn/*/summary.json`, and `outputs/w5/**/*.json`. Run ids are the relative path joined with `__` (`discover` body). Kinds: `w6_corpus`, `rl_lab`, `w5_study` (module docstring `runs_api/app.py:1-16`).

Launch command: NOT FOUND (no uvicorn line for `runs_api` in the Makefile, scripts or docs; grep of `Makefile README.md scripts/hpc/*.sbatch docs/*.md`).

Tests: `tests/runs_api/test_runs_api.py` (7 test functions).

### 3.3 Manifest and artifact formats

W8 run directory (`src/parc/runs/store.py`):
- Registry: SQLite `registry.sqlite` (`store.py:21`), default root `outputs/runs` (`store.py:57-59`). Tables `runs` (run_id, request_hash, request_file_hash, status, engine, created_at_utc, updated_at_utc, failure_reason) and `artifacts` (run_id, relpath, sha256, size) (`store.py:24-40`). `outputs/runs` does NOT exist on disk (checked: `ls outputs/runs` returned no such file).
- `request.json`: canonical JSON of `SimulationRequest` (`src/parc/runs/request.py:115-157`, `request_document` `:159`).
- `validation/report.json` (`orchestrator.py:33`, `REPORT_SCHEMA_VERSION = "1.0"` at `:34`).
- `manifest.json` (written at `store.py:313`, read at `:334`): `{run_id, completed_at_utc, content{schema_version "1.0", request_hash, expected_outputs[], artifacts[{relpath, sha256, size}]}, content_hash}` (`_manifest_content`, `store.py:316-330`).

Lab plan file: `src/parc/lab/plan.py:235` (`plan_to_json`), output keys `schema_version` "1.0", `plan_id`, `plan_hash`, `world_compatibility`, `driver_id`, `objective`, `style`, `label`, `solver{status}` (`plan.py:238-255`). This is the file read by `lab-plan-drive.ts` (`world/scripts/parc/lab-plan-drive.ts:3-5`).

Learn summary (`learn/real_run.py`) writes `summary.json`. Its fields are read by `runs_api` as `caveat`, `label`, `fidelity`, `seed`, `config_hash` (`runs_api/app.py:28-34`).

---

## 4. FACTS: World headless run entry points

### 4.1 `race-export.ts`

Command (from its header, `world/scripts/parc/race-export.ts:4-6`):
`node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/race-export.ts [--track ID] [--car f12026-car] [--laps N] [--cars N] [--seed S] [--damage off|reduced|full] --out-dir DIR [--trace-hz HZ] [--trace-format objects|arrays] [--request-hash sha256:H]`

Allowed flags (`race-export.ts:437`): track, car, laps, cars, seed, damage, out-dir, trace-hz, trace-format, request-hash, double-read, rules-profile, bus-peak-reset, race-events, race-events-file, pit-plan, test-stall, progress-laps, traffic-safety, field, wreck-recovery, pit-repair, repair-tyres, blue-flags, racecraft, racecraft-file, and seven `diag-*` flags. Unknown flags exit 2 (`:450`).

Validation: `--out-dir` must be new or empty (`:461-463`). Track id must match `^[a-z0-9_]+$` (`:466`). Car must be in `CAR_KINDS` (`:468`). Damage in `DAMAGE_LEVELS` (`:470`). `--trace-hz` in (0, FIELD_HZ] (`:484`). `--request-hash` must match `sha256:<64 hex>` (`:491`).

### 4.2 How config, pit plans, and Lab targets get in

| Input | Flag | Evidence |
|---|---|---|
| Field (drivers) | `--field FILE`, default none; schema `parc.world-field-json/1` | `race-export.ts:538, 546-550`; file `config/world/field_2026.json` |
| Pit plan | `--pit-plan FILE`; schema `parc.pit-plan/1` (`default` and per-car `cars`) | `scripts/parc/pit-plan.ts:5-9, 50`; `race-export.ts:653` |
| Pit defaults | read by `pit-stop.ts`, schema `parc.pit-defaults/1` | `pit-stop.ts:53-54`; `config/world/pit_defaults.json` |
| Pit repair | `--pit-repair on` needs `--pit-plan`; `--repair-tyres` | `race-export.ts:573-581`; `config/world/pit_repair_defaults.json` |
| Race events | `--race-events scripted|random`, `--race-events-file` schema `parc.race-events/1` | `race-export.ts:622, 637-639`; `config/world/w3_gate_events.json`, `w4_smoke_events.json` |
| Blue flags | `--blue-flags on|off`; `config/world/blue_flag_defaults.json` | `race-export.ts:585` |
| Racecraft | `--racecraft on|off`, `--racecraft-file` (needs `on`) | `race-export.ts:589-597`; `config/world/racecraft_defaults.json` |
| Traffic safety | `--traffic-safety on|off`; `config/world/traffic_safety_defaults.json` | `race-export.ts:565-569` |
| Rules profile | `--rules-profile off|rules_2026_v1` (needs `f12026-car`) | `race-export.ts:501-503`; `config/world/rules_compiled.json` |
| Lab targets (plan) | `lab-plan-drive.ts --plan <plan.json> --track <pack> --ggv <capability.json>`; exit 3 on hash or solver rejection | `world/scripts/parc/lab-plan-drive.ts:3-8`; exit `:104` |

Lab targets are NOT read by `race-export.ts` itself. They enter through `lab-plan-drive.ts` (a separate driver for one car). `verify-lab-targets.ts` checks the W5 hook `makeDrivePlanFromTargets` (`verify-lab-targets.ts:1-5`).

### 4.3 Outputs

From `race-export.ts:9-14` (header) and the writers:
- `manifest.json`: written with `flag: 'wx'` at `race-export.ts:1649-1652`.
- `race.json`: the race-canonical document, byte for byte (`writeText('race.json', ...)` at `race-export.ts:1397`; hash equality checked by `verify-race-export.ts`).
- `laps.json`, `grid.json`, `intervals.json`, `race_control.json`, `weather.json`, `pits.json`: one JSON array of rows each (`race-export.ts:1521`, table declarations `:1564-1570`).
- `traces/<driver>.json` (`race-export.ts:853-857`, file pattern `traces/{driver_id}.json` at `:1570`).
- Conditional: `stuck_cars.json` (`:1448`, schema `parc.stuck-cars/0`), `marshal_cleared.json` (`:1451`, `parc.marshal-cleared/0`), diagnostics via `diag?.write` (`:1648`).
- Stdout: one line per file `sha256:<hex>  <relpath>` (`race-export.ts:10-11`).
- Exporter id `parc.world-race-export` (`race-export.ts:65`). Race schema `parc.race-canonical/1` (`race-export.ts:72`, `race-canonical.ts:41`).

Real HPC invocation: `scripts/hpc/race_job.sbatch:68-70` (`node ... race-export.ts --track "$TRACK" --car "$CAR" --laps "$LAPS" --cars "$CARS" --seed "$SEED" --rules-profile "$RULES" ... --out-dir "$OUT"`). The W4 smoke uses `config/world/w4_smoke_pit_plan.json` (`scripts/hpc/w4_job.sbatch:31`).

### 4.4 World adapter (the only programmatic path from Lab to World)

`src/parc/world/adapter.py`:
- `WORLD_DIR = <repo>/world` (`:22`).
- Allowlisted commands (`:201-206`): `race_headless` (`scripts/race-headless.ts`, `:129`), `race_canonical` (`scripts/parc/race-canonical.ts`, `:142`), `race_export` (`scripts/parc/race-export.ts`, `:164`).
- `_race_export_builder` (`:153-175`) always passes `--trace-format arrays` and a mandatory `--request-hash`, and chooses `--out-dir` as `<run_dir>/world_export`.
- Requires `node` on PATH (`:201-203`).

`WorldRaceEngine` (`src/parc/world/engine.py:249`) and `WorldExportEngine` (`src/parc/world/export_engine.py:77`) implement the W8 `Engine` protocol path. There is NO Lab engine (`lab_qss`, `lab_ocp`, `lab_race_surrogate`) implementation in `src/parc/runs/`.

---

## 5. FACTS: existing Rust code

NOT FOUND. Search of `~/Desktop/f1` for `*.rs` and `Cargo.toml` (excluding `node_modules`) returned no results. No Rust crate exists in either the Mac tree or the integration copy.

---

## 6. FACTS: the site

### 6.1 Vite config (`site/vite.config.ts`)
- Linked mounts (`:9-12`): `/apps/machine` to `web/baseline/mech-v0`, `/apps/explainers` to `web/explainers`.
- Dev server port 4173 `strictPort` (`:44`). Preview script on 4174 (`site/package.json:10`).
- `configureServer` 404s any file that is missing (`:19-33`). `closeBundle` copies both folders into `dist/` (`:35-40`).
- Comment at `:4` says the explainers are "once they are added". Both files exist now (see 6.3), so the comment is stale.

### 6.2 `registry.ts` assumptions about other apps
- `REPO` constant (`site/src/registry.ts:45`) is a GitHub URL.
- Track A entry (`Pit Wall Replay`): status live (`:69`), launch link `http://localhost:5173/?race=2024_monza&lap=38` (`:86`), note "start the API and ui/ first (ui/README.md); needs data/clean" (`:86`). The site does not embed Track A.
- World entry: image `/media/world-home-hub.jpg` (`:102`), launch link `http://localhost:3000` (`:115`, "npm run dev in world/").
- Embedded pages (`embed` field, `:132`, `:159`, `:179`): `/apps/machine/f1-car.html` (missing text `web/baseline/mech-v0/f1-car.html`), `/apps/explainers/ers.html`, `/apps/explainers/aero.html`.
- `main.ts` checks each embed with HEAD (`site/src/main.ts:260`) and loads an iframe (`:267`). Routing uses `#/archive/<slug>` (`:288`, `:350`).
- Track field: `track?: "A" | "B"` (`registry.ts:21`). The site's taxonomy is therefore A/B and differs from the Track A/Lab naming used in Python.

### 6.3 Actual asset paths (exist or not, checked on disk)

| Path | Exists |
|---|---|
| `web/baseline/mech-v0/f1-car.html` | yes |
| `web/explainers/ers.html` | yes |
| `web/explainers/aero.html` | yes |
| `site/public/media/world-home-hub.jpg` | yes |
| `web/explainers/` directory | yes (contains `aero.html`, `ers.html`) |

Consequence: the explainers are present in the Mac tree. Whether they are present in the built site on the HPC is NOT FOUND (no HPC build output was inspected; `scripts/hpc/site_build.sbatch` exists).

---

## 7. FACTS: IDs, units, provenance labels, data formats

### 7.1 IDs
- Race id: `<year>_<circuit_key>` (`src/parc/data/models.py:43`). Example `2024_monza` (`site/src/registry.ts:86`, `ui/README.md:24`). Race configs: `config/races/{2022,2023,2024}.yaml` and `config/races/*.yaml` (`config/races/`).
- Cut: `cut_lap` int, `lap` int (`api/app.py:190-225`). Cut lap 0 is before the start (`app.py:661-663`).
- Run id (W8): 26-character ULID, Crockford base32, 48-bit ms time then 80 random bits (`src/parc/runs/ids.py:1-17`).
- Run id (W6): `"w6-" + 16 hex` of SHA-256 of the canonical request (`src/parc/runs/w6_corpus.py:116-125`).
- Run id (runs_api): path-derived, relative path joined with `__` (`runs_api/app.py`, `discover`).
- Request id: non-empty string (`src/parc/runs/request.py:~115-125`, `request_id`).
- Config hash: `sha256:<64 hex>` (`request.py:43`). World commit: 40-char lowercase hex (`request.py:44`).
- World track id: `^[a-z0-9_]+$` (`race-export.ts:466`). Example `rwanda_official_short` (`race-export.ts` header 5).
- Pit set ids: `H1..H2`, `M1..M3`, `S1..S8` (`scripts/parc/pit-plan.ts:7-8`). Stop lap from 2 to laps-1 (`pit-plan.ts:9-10`).
- Schemas: `parc.race-canonical/1` (`race-canonical.ts:41`), `parc.race-canonical-audit/1` (`:42`), `parc.world-race-export` exporter (`race-export.ts:65`), `parc.pit-plan/1` (`pit-plan.ts:5`), `parc.world-field-json/1` (`race-export.ts:550`), `parc.race-events/1` (`race-export.ts:639`), `parc.pit-defaults/1` (`pit-stop.ts:54`), `parc.stuck-cars/0` (`race-export.ts:1448`), `parc.marshal-cleared/0` (`:1451`), `schema_version "1.0"` for W8 request (`request.py` `Literal["1.0"]`) and manifest (`store.py:316-318`).

### 7.2 Units
- Names carry units: `_s` (seconds), `_m` (metres), `_kw` (kW), `_mj` (MJ). Examples: `sector_1_s` (`race-export.ts:111`), `ers_deploy_kw` (`:279`), `session_deploy_mj` (`:378`).
- Lane speed in km/h (`pit-stop.ts` header: "80 km/h from RaceControlView.laneSpeedKph").
- Track A bridge returns seconds, not expected points (`parc_backend.py:3-5`).
- The Lab's energy schedule is labelled `MODELLED` and sensitivities `ASSUMED` (`src/parc/lab/energy_plan.py:40`).

### 7.3 Provenance and mode enums (every one found)

| Set | Values | Evidence |
|---|---|---|
| Track A evidence labels | `MEASURED`, `INFERRED`, `MODELLED`, `CITED`, `ASSUMED` | `src/parc/core/figures.py:9`; order `api/app.py:84` |
| Track A cut mode | `ex_ante`, `ex_post` | `src/parc/core/figures.py:10`; `ex_ante` default `src/parc/mcp/views.py:52` |
| Track A StrategyResponse status | `ok`, `unavailable` | `api/app.py:228` |
| Track A RefusalOrOk | `ok`, `UNSUPPORTED_RACE_CONDITION`, `INSUFFICIENT_DATA` | `api/app.py:165` |
| W8 cut mode | `ex_ante`, `ex_post`, `not_applicable` (default) | `src/parc/runs/request.py:74` |
| W8 RunKind | `world_race`, `lab_qss`, `lab_ocp`, `lab_strategy_search`, `calibration`, `comparison` | `request.py:22-24` |
| W8 Engine | `world_full_physics`, `lab_qss`, `lab_ocp`, `lab_race_surrogate` | `request.py:25` |
| W8 Fidelity | `full_physics`, `reduced_optimisation`, `reduced_monte_carlo` | `request.py:26` |
| W8 RunStatus | `QUEUED`, `VALIDATING`, `RUNNING`, `EXPORTING`, `VERIFYING`, `COMPLETED`, `FAILED`, `REJECTED`, `CANCELLED` | `src/parc/runs/status.py:8-18` |
| W8 ALLOWED_COMBINATIONS | 9 tuples (run_kind, engine, fidelity) | `request.py:29-41` |
| runs_api fidelity classes | `World` (phrase "World simulat"), `Lab` (phrases "Lab toy", "Lab model", "Lab race") | `src/parc/runs_api/app.py:35-38` |
| World export availability | `available` | `race-export.ts:1564-1570` |
| World sample source | `world_log`, `sampled_internal_state` | `race-export.ts:159` |
| Site status | `live`, `accepted`, `in-progress`, `experimental`, `planned`, `pending-docs`, `completed` | `site/src/registry.ts:4` |
| Site provenance | `MEASURED`, `MODELLED`, `ILLUSTRATIVE`, `DOCUMENTED`, `SCREENSHOT` | `site/src/registry.ts:10` |

Conflict: the site's provenance set (`registry.ts:10`) and Track A's evidence set (`figures.py:9`) share only `MEASURED` and `MODELLED`. The site has no `INFERRED`, `CITED` or `ASSUMED`, and uses `ILLUSTRATIVE`, `DOCUMENTED` and `SCREENSHOT`, which Track A lacks. The W8 `fidelity` field (`request.py:26`) is a different axis from `provenance` (`runs_api/app.py:30`).

### 7.4 Data formats
- Track A input: parquet tables per race under `data/clean/<race_id>/` plus `eligibility.json` and `manifest.json` (`src/parc/data/store.py:28`). `data/clean` does NOT exist in the Mac tree (`ls data` shows `probe` and `sources` only).
- Track A config: `config/races/*.yaml`, `config/models.yaml`, `config/strategy.yaml` (`config/` listing).
- World: JSON arrays per table; `race.json` canonical document; `traces/<driver>.json` arrays (`--trace-format arrays` from the adapter, `adapter.py:163-165`).
- Lab: JSON plan files (`plan.py:235`), W8 `request.json` and `manifest.json` (see 3.3), SQLite registry (`store.py:21`).

---

## 8. FACTS: duplicates and overlaps

1. Two HTTP surfaces for Track A-adjacent reads: Track A FastAPI (`api/app.py`, port 8000, `ui/README.md:13`) and the W8 read-only run API (`runs_api/app.py`, no launch command, section 3.2). Their scopes differ (race and cut strategy vs run artifacts) and neither calls the other.
2. Two MCP-style surfaces for Track A: `src/parc/mcp/server.py` (stdio tools) and `api/app.py` (HTTP). Both route to the same `tools.py` functions (`api/app.py:657-761` call `tools.*`).
3. Run control, five parallel lanes:
   - W8 `RunStore` and `run_request` (`runs/store.py`, `runs/orchestrator.py`): Python-only, tests only, no CLI.
   - W6 corpus (`runs/w6_corpus.py`, `scripts/w6_make_corpus.py`): writes `outputs/w6/`.
   - Learn (`learn/real_run.py`): writes `outputs/learn/`.
   - Direct World exporter calls in HPC sbatch (`scripts/hpc/race_job.sbatch:68-70`, `w4_job.sbatch:30`).
   - Allowlisted World adapter (`world/adapter.py:201-206`) that calls the same exporter.
   Result: the same World exporter is driven both by raw shell calls and by the adapter, and the W8 lifecycle does not drive either of them through a CLI.
4. Track B strategy: `config/strategy.yaml:8` names `baseline_v1` (Track A default). The bridge name is `advanced_ecm_v1` (`parc_backend.py:31`). The bridge is unavailable for every race (`parc_backend.py:1-12`).
5. Two copies of Track A: `~/Desktop/f1/ui`, `~/Desktop/f1/src/parc/api` (Mac, backup branch) and `~/Desktop/f1_integration_test/` (origin/main copy). The MCP `backend_factory` differs (section 2.3).
6. Provenance taxonomy: Track A `figures.py:9` vs site `registry.ts:10` (section 7.3).
7. Run-kind names: runs_api kinds `w6_corpus`, `rl_lab`, `w5_study` (`runs_api/app.py:1-16`) vs W8 RunKind (`request.py:22-24`). The portal would see only the first set.
8. `scripts/hpc/rsync_filter.txt` excludes `ui/`, `web/`, `site/`, `data/`, `outputs/` and `docs/` (it only includes `/world/***`, `/config/***`, `/contracts/***`, `/src/***`, `/scripts/***`, `/tests/***`, `/pyproject.toml`, `/uv.lock`, `/README.md`, then `- *`). So the cluster copy has no Track A UI and no `data/clean`.

---

## 9. FACTS: missing interfaces (from the blueprint's needs)

| Needed by blueprint | Status | Evidence |
|---|---|---|
| Single platform API (Rust) | NOT FOUND; no Rust code | section 5 |
| Lab run submission over HTTP or CLI (W8) | NOT FOUND; W8 has Python API only | section 3.1 |
| Lab engine implementation for the W8 `Engine` protocol | NOT FOUND (only World engines exist) | `src/parc/world/engine.py:249`, `src/parc/runs/orchestrator.py:52` |
| Mapping from Track A race id to a W8 `Cut` or `Inputs` | NOT FOUND in any caller. `Cut` has `event_id`, `session_id`, `lap_number` (`request.py:73-84`) but no code in `src/` or `tests/` builds a Cut from a Track A race id (grep of `Cut(` callers was not separately recorded; treat as unverified). | `request.py:73-84` |
| Artifacts from W8 visible to portal | NOT FOUND; `runs_api` does not scan `outputs/runs` (section 3.2) and `outputs/runs` does not exist | `runs_api/app.py:62-100`, `store.py:57-59` |
| Slurm job state persistence and polling | NOT FOUND (only `sbatch` scripts; no state table or poller found) | `scripts/hpc/*.sbatch` |
| Team authentication | NOT FOUND | none |
| Live system readiness endpoint for the portal | Partial: Track A `/health` (`api/app.py:757`), runs_api `/health` (`runs_api/app.py:161`), World none | |
| Portal data read path | NOT FOUND; `site/` is static and uses only registry text and iframes (`main.ts:260-267`) | |

---

## 10. FACTS: environment

- No Rust toolchain in the repo (section 5). OWNER-STATED: no cargo or rustc on the HPC. NOT VERIFIED here.
- No PostgreSQL on the HPC. OWNER-STATED: checked. NOT VERIFIED here. The repo uses SQLite for the W8 registry (`src/parc/runs/store.py:21`).
- HPC Python environment: `$HOME/envs/parc-full/bin/python` (`scripts/hpc/trackA_build.sbatch:19`, `bridge_tests.sbatch:18`, `bridge_w8_tests.sbatch:18`, `learn_real.sbatch:19`). `setup_world_env.sh:48` runs `uv sync --extra lab --extra optim --extra dev`.
- Mac memory: 8 GB. OWNER-STATED, not verifiable from the repo.
- Owner rule: all tests and runs happen on the HPC. Recorded in the auto-memory note `~/.claude/projects/-Users-parthrait/memory/f1-tests-hpc-only.md` (from 2026-12-03). Repo-side: `scripts/hpc/README.md` (the HPC job layout).
- Slurm: partition `rtx`, account `general` (sbatch headers, e.g. `scripts/hpc/race_job.sbatch`).

---

## 11. RECOMMENDATIONS (not facts)

These are proposals, not claims about the code. They follow the blueprint's "smallest boundary" rule.

### 11.1 Gate-0 blockers to resolve before Phase 1
1. Merge or pin the `backend_factory` hook (`src/parc/mcp/server.py:122-169`, `:425`) into the Mac branch, or record that the Mac tree is behind origin/main.
2. Decide the one provenance taxonomy. The minimal set is Track A's five labels (`figures.py:9`), plus the site's `ILLUSTRATIVE`, `DOCUMENTED`, `SCREENSHOT` as presentation-only tags, not evidence classes.
3. Decide whether the W8 `runs_api` kinds and W8 RunKind are one namespace. Recommend one namespace keyed on `RunKind`.
4. Fix the stale comment at `site/vite.config.ts:4` ("once they are added").

### 11.2 Smallest boundary additions for the first vertical slice (Pit Wall session, Lab run, artifact, portal)

The slice needs only these, and no Rust:

1. Session reference: use Track A's existing `GET /api/races` (`api/app.py:657`) read-only to name one race id (for example `2024_monza`, after checking eligibility in `RaceEntry.eligibility`, `api/app.py:168-176`). Do not copy data. Keep the candidate-fixture caveat from the blueprint.
2. Lab run: one thin Python caller of `run_request` (`runs/orchestrator.py:136`) that builds a `SimulationRequest` with `run_kind="lab_qss"`, `engine="lab_qss"`, `fidelity="reduced_optimisation"` (`request.py:22-29`), `cut.mode="ex_ante"` with the race id as `session_id`, and `inputs` pointing at a plan file hash. This needs a `lab_qss` `Engine` implementation (`orchestrator.py:52`), which does not exist. It is the single largest missing piece.
3. Artifact visibility: extend `runs_api` `discover()` (`runs_api/app.py:62`) to also read `outputs/runs/*/manifest.json` (read-only). Without this the portal cannot see W8 artifacts.
4. Portal: one read-only page or route that calls `GET /runs/{run_id}` and `/runs/{run_id}/provenance` (`runs_api/app.py:178, 189`). The site has no data fetch today (`site/src/main.ts`).

Keep World out of the first slice. The blueprint's Phase 5 is the World adapter step, and `race-export.ts` is already reachable through `world/adapter.py:153-175` once a Lab target exists.

### 11.3 Test and HPC run plan (owner rule)
- Run Track A tests on HPC through the existing bridge job pattern: `scripts/hpc/bridge_tests.sbatch` (pytest with `$HOME/envs/parc-full/bin/python`, lines 18, 25-26).
- Add the Track A UI/API and `data/clean` to the cluster copy. Today `scripts/hpc/rsync_filter.txt` excludes `ui/` and `data/`.
- Launch the API with the command in `ui/README.md:13`; health check is `GET /health` (`api/app.py:757`).

---

## 12. Summary of key gaps

1. No Rust code and no platform API. Blueprint Phase 2 has nothing to build on.
2. W8 run lifecycle is Python-only with no CLI and no Lab engine. Its artifacts are invisible to `runs_api`.
3. `runs_api` scans only the W6, learn and W5 outputs, not `outputs/runs`.
4. The Mac tree lacks the Track A `backend_factory` hook that origin/main has.
5. Provenance labels conflict between Track A and the site.
6. Track A needs `data/clean`, which is absent on the Mac and excluded from the HPC sync.
7. `config/strategy.yaml` defaults the strategy backend to `baseline_v1`, so the Track B bridge is never selected unless changed.
8. Five parallel run-control lanes exist (section 8.3).
9. The site has no data read path, only static registry text and iframes.
10. Several environment facts are OWNER-STATED and not verified in this audit (section 10).
