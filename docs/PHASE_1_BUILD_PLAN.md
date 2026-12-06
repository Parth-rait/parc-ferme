# Phase 0 and Phase 1 completion record

**Scope:** architectural audit and the first Rust-managed Lab graph. Phase 0 and the first Phase 1 vertical slice are closed, including a clean HPC wrapper run. This does not claim World replay, generalized Lab Workbench, production Slurm scheduling or cross-system dataset lineage.

## Phase 0 deliverables

- Current implementation map and verified execution boundaries: `ARCHITECTURE_CURRENT.md`.
- Target boundaries for later phases: `ARCHITECTURE_TARGET.md`.
- Connected/missing interface matrix: `INTEGRATION_MATRIX.md`.
- Ownership, units, identities and versioning rules: `DATA_CONTRACTS.md`.
- Storage choice: SQLite remains the local-first v1 metadata store (D79); artifact bytes remain files.
- Lab/Pit Wall separation: Lab runs independently; Pit Wall measured data remains optional.

## Phase 1 implementation

The registered graph `world_ggv_to_qss@1` runs a pinned World capability fixture through the existing GGV-to-envelope adapter and QSS solver. Rust accepts an allow-listed request, stores its run/job, starts the fixed Python runner, verifies returned graph/config/input hashes, stores the result artifact/checksum, and exposes run/job/artifact retrieval. `site/lab.html` fetches the registry, allows supported parameter choices, submits the run and reads its registered results.

The graph fixture is intentionally labelled: its input is a World-generated capability fixture (`MODELLED`), and its track line is `SYNTHETIC`. It is a real execution of the registered mathematical graph, but is not a current HPC output, measured telemetry, or replay candidate.

## Acceptance checks

| Check | Gate |
|---|---|
| Graph schema, parameters, units, DAG and function allow-list validation | `make lab-platform-verify`, platform tests |
| Rust run/job lifecycle and persisted request | platform integration tests |
| Python GGV → envelope → QSS runner and artifact output | `make lab-verify` |
| Registered artifacts and checksum verification | platform integration tests and vertical E2E script |
| Independent rerun from saved request reproduces identical artifact bytes | vertical E2E script |
| Python launch failure leaves run/job failed with no artifact | platform integration test |
| Catalog and actual result visible to Lab | `site` build plus live vertical E2E |
| Rust source formatting/build/test | `cargo fmt --check`, `make platform-verify` |
| Site and system gates in CI | `make integration-verify`; CI runs the focused Lab integration, platform, site and contracts gates |

### Recorded live verification (2026-12-05)

The platform and Python graph runner were started together on the Plaksha HPC compute environment and the graph was submitted through the live Rust HTTP API. The service created and completed a persisted run and job, returned the registered artifact through the artifact API, and the artifact bytes matched the stored checksum.

| Evidence | Verified value |
|---|---|
| Slurm job | `20364` (graph execution and live API requests completed) |
| Run | `run_01M93DC8TE93CKE3W6TN8T60MZ`, `SUCCEEDED` |
| Platform job | `job_01M93DC8TEZ6AKXASRJPPRCN5B`, `SUCCEEDED` |
| Artifact | `art_01M93DC900FVEJ30EH436R3JS9` |
| Artifact SHA-256 | `bac61783c77b65e0ce267951ea57a1f9a028b7e64dafcc97aea5bf8f5283878e` |
| Graph result | `world_ggv_to_qss`, converged, `lap_time_s = 16.0` |
| Evidence labels | `MODELLED` World capability input, `SYNTHETIC` track line; no measured data claimed |

The first batch script invocation exited non-zero in its final checksum assertion because it resolved the artifact path from the repository root instead of the configured outputs root; that path was corrected. Job `20377` then verified the first live run but failed on its independent reproduction request. Job `20380` identified the cause: the wrapper formatted the second request's header as `Idempotency-Key=...` instead of `Idempotency-Key: ...`. The corrected wrapper passed as Slurm job `20386` with `SKIP_PLATFORM_TESTS=1`; the full Rust suite was not rerun. The focused Rust reproduction test passed separately in job `20378`, and the failed-runtime test had passed in the preceding Rust run.

| Clean wrapper evidence | Verified value |
|---|---|
| Slurm wrapper job | `20386`, `COMPLETED`, exit code `0` (56 seconds) |
| First run/job | `run_01M93GF2PETWGEWWN7HZTA94KB` / `job_01M93GF2PE12PGGHD1YPV606HX`, both `SUCCEEDED` |
| Independent reproduction run/job | `run_01M93GF3YWTYYXT0C91TSS2R1D` / `job_01M93GF3YWA64TFN3G4Q8ZGTAK`, both `SUCCEEDED` |
| Artifact | `art_01M93GF313HFH73YSV6Y42HXFD`, 22,198 bytes |
| Registered and on-disk SHA-256 | `sha256:bac61783c77b65e0ce267951ea57a1f9a028b7e64dafcc97aea5bf8f5283878e` |
| Reproduction result | Same SHA-256 and identical graph outputs; converged, `lap_time_s = 16.0` |
| Run assessment | `UNKNOWN`; verdict `NOT_REVIEWED` |
| Log and evidence directory | `~/f1_phase01_check/logs/platform-e2e-20386.out` and `~/f1_phase01_check/outputs/platform_vertical_e2e_20386/` |

The wrapper compared the saved run configuration and pinned input/configuration hashes with the persisted run record, fetched the registered artifact through the API, hashed the on-disk bytes, and repeated those integrity checks for the independent execution. The evidence labels remain `MODELLED`, `ASSUMED`, and `SYNTHETIC`; this does not demonstrate a fresh World HPC export.

A fresh World GGV export was not available for this demonstration. The live run proves the registered graph and Rust/Python/artifact integration with explicitly labelled fixture inputs, not ingestion of a newly generated HPC export or replay suitability. A local code test is not evidence that a currently running external Pit Wall endpoint is reachable.

## Remaining work is explicitly outside this closeout

- Replace the fixture input with a fresh World-generated GGV export when one is available and verified.
- General graph editor/registry expansion, progress streaming, worker recovery/cancellation, Slurm submission adapter, and large-data artifact store.
- Phases 2–5: World replay, driver profile, expanded workbench, and unified dataset lineage.
