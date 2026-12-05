# Parc Fermé current architecture (Phase 0)

**Status:** verified against the source tree on 2026-12-05. This document supersedes older exploratory statements in `INTEGRATION_INTERFACE_AUDIT.md` and `WORLD_INTEGRATION.md` where they conflict with the current repository.

## System boundaries

| System | Responsibility | Implementation entry points |
|---|---|---|
| Site / portal | Project front door and Lab workspace UI; not the simulator | `site/src/main.ts`, `site/lab.html`, `site/src/lab.ts` |
| Rust platform | Shared control plane: request validation, run/job lifecycle, API, artifact index, provenance | `platform/src/http/routes.rs`, `platform/src/application/submissions.rs`, `platform/src/persistence/` |
| Lab | Scientific graph validation/execution and reduced-order calculations | `src/parc/lab/runtime.py`, existing `src/parc/lab/ggv_adapter.py`, `envelope.py`, `qss.py` |
| World | One simulator with interactive and headless operation; owns vehicle physics and World simulation outputs | Interactive: `world/src/app/play/page.tsx`, `world/src/lib/drive-session.ts`, `world/src/lib/sim/`; headless: `world/scripts/race-headless.ts`, `world/scripts/parc/race-canonical.ts`, `world/scripts/parc/race-export.ts` |
| HPC | Compute infrastructure that schedules headless World/Lab jobs; not a simulation engine | `scripts/hpc/*.sbatch`, including `scripts/hpc/race_job.sbatch` |
| Pit Wall | Optional real-data and race-analysis service; never required for independent Lab graph execution | `src/parc/api/`, `src/parc/mcp/`, and separately deployed service routes |

Play is an interactive mode within World. Headless World executes without rendering. Replay is a future World capability. Interactive and headless code use the same World simulation/vehicle implementation, but have distinct lifecycle wrappers and control loops; equivalence must be demonstrated per workload rather than inferred from shared imports. HPC launches jobs and stores their outputs; it does not own World physics.

## Verified execution paths

### Lab graph through the platform

```text
site/lab.html → POST /api/v1/runs → Rust validates registered request
→ SQLite run + job → fixed Python runner (no shell, no user code)
→ registered Python graph functions → JSON result artifact + SHA-256
→ Rust verifies result hashes and registers artifact → Lab reads run/job/artifact APIs
```

The first graph is `world_ggv_to_qss`, registered in `contracts/lab/v1/graph_catalog.json`: pinned World GGV capability → Lab envelope → fixed-line QSS. Its checked-in World capability is a fixture labelled `MODELLED`, and its test track is labelled `SYNTHETIC`. This demonstrates execution and provenance; it is not a fresh HPC run or a replayable trajectory. The standalone `synthetic_demo` remains a separate smoke-test program.

### World interactive and headless

Interactive World starts from the Next app play route, builds a drive session, and advances the simulation worker/runtime while consuming player input and rendering state. Headless World starts from the race scripts and uses the World simulation/vehicle logic with automated control and race-export routines. HPC Slurm wrappers invoke headless commands. World exports are written under the configured `F1_DIR` output tree (see `scripts/hpc/race_job.sbatch`); local copies, when synced, live under this repository's `outputs/`. HPC-owned files are not assumed to exist on a developer machine.

The local repository did not contain a current HPC-produced GGV capability export when this audit ran. The first Lab graph therefore uses a pinned, source-labelled fixture. A real World-export ingest and replayable trajectory are separate acceptance items.

## Rust API and storage

Current APIs include health, system status, portal overview, Lab historical catalog, registered Lab graphs, run submission/list/detail, run artifacts, artifact content, and jobs under `/api/v1`. SQLite is the deliberate single-machine v1 store (D79); run/job/artifact metadata are indexed there while artifact bytes remain files under the configured outputs root. Rust coordinates and verifies; Python performs scientific computation; World owns vehicle simulation.

## Limits to retain explicitly

- The registered graph is a narrow, fixed graph, not a general arbitrary graph IDE or arbitrary Python runtime.
- The platform has a local subprocess execution adapter. Cluster scheduling, distributed workers, restart recovery, and cancellation propagation are not established by this first slice.
- Artifact content retrieval is for registered bounded JSON outputs, not bulk high-frequency traces.
- The existing historical results catalog is a read-only index and is distinct from the platform run database.
- Pit Wall remains optional. The graph accepts no telemetry import and makes no measured-data claim.
- World replay, persistent driver profile/history, and a unified dataset lineage service are not part of Phases 0–1.
