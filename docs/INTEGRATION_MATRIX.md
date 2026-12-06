# Parc Fermé integration matrix

| Boundary | Producer → consumer | Current contract/path | Status and caveat |
|---|---|---|---|
| Lab graph catalog | Checked-in registry → Rust/Lab UI | `contracts/lab/v1/graph_catalog.json`, `GET /api/v1/lab/graphs` | Connected; registered functions and pinned inputs are hashed |
| Lab execution request | Lab UI → Rust | platform `run_request` v1, `POST /api/v1/runs` | Connected for allow-listed `world_ggv_to_qss` and `synthetic_demo` only |
| Rust → Python | Rust worker → fixed Python runner | `scripts/platform_lab_runner.py` with fixed program/paths | Connected locally; no shell or arbitrary user code; cluster worker scheduling remains future work |
| Python graph → Lab functions | graph executor → GGV adapter/envelope/QSS | graph schema v1 and registered function IDs | Connected for the first graph; not a general graph canvas |
| Result → platform artifact | Python output → Rust DB/API | bounded JSON, relative path, SHA-256 and artifact manifest | Connected; Rust checks expected code/config/input hashes before SUCCEEDED |
| Lab UI → run/result | Site → Rust APIs | run list/detail, job, artifact list/content | Connected; renders actual registered result data |
| Historical results | results catalog source tree → platform/Lab UI | `scripts/results_catalog.py`, `/api/v1/lab/catalog` | Read-only index; independent of platform-created runs |
| World GGV → Lab | World producer → graph input | Phase 1.1: HPC World capability export, hash-pinned under `outputs/world_inputs/` and read by `world_ggv_to_qss`; the checked-in fixture remains the default | Phase 1.1 export ingestion exists and was demonstrated on a fresh export (see `PHASE_1_1_AND_2_ACCEPTANCE.md`); source is MODELLED, never measured |
| QSS ↔ World replay comparison | Registered World run + World GGV + track pack → Lab QSS → comparison artifact | graph `world_ggv_qss_vs_world_replay@1`; operator registration `parc.world.qss_inputs/1` via `PLATFORM_WORLD_QSS_INPUTS_REL_PATH`; program `world_qss_vs_replay`; artifact `parc.lab.qss_world_comparison/1` | Implemented and accepted 6 Dec 2026; real Catalunya set run through Rust submission on HPC (job `20723`), results in `IMPLEMENTATION_STATUS.md`, gates in `PHASE_1_1_AND_2_ACCEPTANCE.md`. Model against model (both MODELLED), not validation against measured telemetry; verdict `NOT_REVIEWED` |
| World interactive | World app → World simulation worker | `world/src/app/play/page.tsx`, `world/src/lib/sim/` | Existing interactive simulator; not changed in Phases 0–1 |
| World headless | Slurm/local runner → World simulation/export | `world/scripts/parc/race-canonical.ts`, race export, `scripts/hpc/race_job.sbatch` | Existing headless mode; shares simulator modules, distinct control loop |
| HPC → Rust job tracking | Slurm job → Rust lifecycle | local Rust process adapter exists | Cluster submission/status integration not established by Phase 1 |
| Pit Wall → Lab | Optional published real datasets → Lab | No direct dependency in first graph | Deliberately optional; measured import remains a later contract |
| World replay | HPC World trajectory → interactive renderer | Phase 2: `parc.world.hpc_replay` maps one validated lap to replay frames; the staged W6 bundle is in `world/public/sim-runs/` | One genuine W6 lap staged and rendered as MODELLED (see acceptance record). The same validator also feeds the QSS comparison's reference lap (registered set, flying lap 2); that comparison's numbers are in `IMPLEMENTATION_STATUS.md` |
| Persistent driver profile | World settings/session history | No Phase 0/1 change | Future Phase 3 |

## Phase 1 vertical-slice exit proof

The acceptance route is: fetch the catalog and pinned references; submit one graph request with an idempotency key; retrieve the persistent run/job; retrieve the registered result artifact; verify the SHA-256 and graph/config/input provenance; load that artifact in Lab. The same saved request and pinned inputs must be executable again. The request cannot choose a Python module, executable, filesystem path, or arbitrary command.
