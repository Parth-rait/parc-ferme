# Phase 1.1 and Phase 2 acceptance record

Date: 2026-12-05

## Phase 1.1 — World HPC GGV into Lab

**Result:** end-to-end ingestion and execution demonstrated with a fresh World export.

- Slurm job `20394` generated the World capability export `outputs/world_inputs/phase11_world_ggv/ggv_capability.json`.
- Export provenance identifies `origin=world`, `label=MODELLED`, and World commit `70b4bf7fb42e410c91782687f49af1bb3ae0161b`.
- The 13-knot capability payload was checked against the committed GGV capability JSON Schema (Draft 2020-12) and its registered schema references.
- Input SHA-256: `sha256:26c66ce319bceffceff4ac7c8d0c46799b28e4df40c6dc9707ceb043eb3f3347`.
- The Rust platform registers the input through operator configuration `PLATFORM_WORLD_GGV_REL_PATH`, restricts it to `outputs/world_inputs/`, validates its provenance, pins its hash, and submits the registered graph. Requests cannot nominate arbitrary file paths.
- The Python runner independently checks path containment and World/MODELLED provenance, executes the existing `world_ggv_to_qss` graph, and records the source hash and path in output provenance.
- HPC job `20404` ran the targeted Rust submission integration test: **1 passed**. The test exercised Rust submission, Python execution, artifact registration/retrieval, and independent reproduction.
- Local reproduced graph output SHA-256: `sha256:3302db1710756aba446ace5b08c868c683e9dabbacacfe9a1975211e92c781b3`.
- Local focused Python checks: **7 passed** (`tests/world/test_hpc_replay.py`, `tests/lab/test_platform_lab_runner.py`).

**Known boundary:** the graph `world_ggv_to_qss` still uses the explicitly labelled SYNTHETIC straight-loop track fixture. Its QSS output is a Lab demonstration and is not a real-circuit lap prediction. A separate graph, `world_ggv_qss_vs_world_replay@1` (see the follow-up below), runs QSS on registered World track geometry, but only from an operator-registered set; its real Catalunya result is recorded in `IMPLEMENTATION_STATUS.md`. World GGV values are simulated/modelled, not measured telemetry.

## Phase 2 — World replay of one HPC lap

**Result:** a genuine W6 World run is packaged, validated, staged as a static World asset, and connected to the existing replay renderer and controls.

- Source run: `w6-2a6a2bf842730ceb`, Catalunya, vehicle `f12026-car`, driver `ALZ`, lap 1.
- Source is labelled `MODELLED`, with World commit `70b4bf7fb42e410c91782687f49af1bb3ae0161b` and source-file checksums retained in the replay metadata.
- Replay contains **1,132** time-ordered frames at 10 Hz; lap duration **113.275 s**. Pose is recorded in World coordinates and metres; speed is stored in m/s and converted to km/h for the HUD.
- Replay bundle SHA-256: `sha256:1a77fb15b473cde9eef619f4ec567c3e5672c5d6fbccde6ec9b886f4f2587fa1`.
- Static-export-compatible staging verifies catalog identity, provenance, and bundle checksum before copying to `world/public/sim-runs/`. No dynamic API route is used because World is configured for static export.
- The SIM Replay menu appears only when an actual replay catalog entry is staged. Playback requires matching circuit and car, uses the existing World replay buffer, replay controls, camera cycling, and recorded pose; it does not submit another HPC job or run live physics for the recorded car.
- The overlay labels the result MODELLED and only displays telemetry channels declared by the source. Position/orientation are required for playback; absent optional telemetry channels are accepted and omitted from the overlay.
- Replay-specific HPC checks passed before the production build: actual bundle checksum, 1,132-frame parsing, provenance, SI mapping, interpolation, missing-channel handling, and tamper rejection.
- HPC job `20422`: World TypeScript typecheck, replay-specific validation against the genuine bundle, and the configured `npm run build` all **passed** (Next.js 16 webpack compiler).
- Local Node 22 also passed World typecheck, replay validation against the genuine catalogue, and production build. A live browser/game session was not launched: the browser host is unavailable in this session, and the local sandbox refused to bind the dev server (`listen EPERM` on `127.0.0.1:3000`). The interactive render path is therefore build-verified, but still needs a visual smoke check in the user's normal terminal/browser.

## Verification notes

- Phase 1.1 Rust integration gate: HPC job `20404`, passed.
- Focused Python tests: 7 passed.
- World replay validation against the genuine HPC bundle passed in the targeted runner.
- The broader existing `npm run verify` suite in the isolated HPC checkout reports three failures in existing track-stat fixtures (`numbers: the circuit list is the game's`, `circuits the game no longer has`, and `sessions a day on them`). It is separate from the replay runner and prevents using that aggregate command as a clean gate.
- `make lab-verify` is also currently blocked at its repository-wide Ruff lint step by pre-existing findings outside these changes (including `src/parc/lab/spline_line.py` and existing tests). The focused Phase 1.1 Python tests pass.
- The package build scripts select Next's webpack compiler because this repository's Tailwind v4 `@theme` CSS is not handled cleanly by the default Turbopack build in the checked environment. The verified project build command passes with webpack.

The original World export source directory (`outputs/world_replays/`) remains ignored as generated runtime output. Follow-up on 2026-12-06: the verified static replay catalogue and bundles in `world/public/sim-runs/` are now intentionally unignored so a teammate can receive them with the World branch. The World sync script falls back to verifying the checked-in static catalogue when the local generated source directory is absent. The three staged files are currently untracked and still need to be added, committed, and pushed with the relevant World code before teammates receive them.

## Follow-up 2026-12-06 — QSS ↔ World replay comparison

Plan: `docs/superpowers/plans/2026-12-06-qss-world-replay-comparison.md`. Status: gates run; results below.

- Added graph `world_ggv_qss_vs_world_replay@1` (program `world_qss_vs_replay`). It needs an operator registration `parc.world.qss_inputs/1` (env `PLATFORM_WORLD_QSS_INPUTS_REL_PATH`) that stages World GGV, track geometry, the run record and inputs, and the export under `outputs/world_inputs/<set_id>/`. Every file is hash-checked before the run; any mismatch is refused. There is no synthetic fallback.
- The comparison is model against model: QSS and the World are both MODELLED. It reports metrics only, with `verdict: NOT_REVIEWED`. No tolerance was registered before a Catalunya number was seen. It is not validation against measured telemetry.
- Reference: World run `w6-dbc5278ec7d46aca`, flying lap 2, chosen before results. It was generated by Opus on HPC (job `20713`) with the existing W6 executor.
- The staged W6 ALZ lap 1 (`w6-2a6a2bf842730ceb`) is not a valid target: it is a standing start, on mediums, with a safety car from lap 2. On real data, staging it is refused for its missing run inputs; the standing-start refusal itself is covered by a synthetic test.
- Synthetic end-to-end, integrity and reproducibility tests: `tests/world/test_qss_world_e2e.py`. They stage under `outputs/world_inputs/_e2e_test_<uuid>/` and remove it afterwards.

**Pre-existing issues found at baseline, and where each is handled:**

- Rust `world_ggv_to_qss` end-to-end failed with `PLATFORM_WORLD_GGV_REL_PATH` unset (HPC job `20714`): Rust passed the fixture path, which the runner refuses. Handled by Task 2: Rust passes `--world-ggv-relpath` only for an operator-registered path.
- `tests/world/test_hpc_replay.py` checked "negative speed noise" case-sensitively while the module writes "Negative…". Handled by Task 1: the assertion is case-insensitive; the message is unchanged.
- `ruff format --check` failed on `scripts/platform_lab_runner.py` and `tests/lab/test_platform_lab_runner.py`. Handled by Task 2.
- The local rustc 1.85 cannot build the lockfile (needs 1.88). Rust gates run on HPC with `~/rust/bin` and `--offline`.

**Gates, run on 6 December 2026 on the final tree:**

- Focused pytest on macOS (`tests/world/test_qss_inputs.py`, `test_hpc_replay.py`, `test_agreement.py`, `tests/lab/test_w5_track_io.py`, `tests/world/test_qss_replay_comparison.py`, `test_qss_world_e2e.py`, `tests/lab/test_platform_lab_runner.py`): **97 passed**.
- `make lab-platform-verify`: **88 passed**.
- `make architecture`: **22/22 passed**.
- `ruff check` on the changed Python files: passed.
- `ruff format --check`: passed on the new and changed files. The one exception is `tests/world/test_hpc_replay.py`, which already failed at HEAD and was not reformatted. `src/parc/world/hpc_replay.py` is new with this work and was formatted.
- Rust, HPC job `20723` (rustc from `~/rust/bin`, `cargo test --offline --locked --no-fail-fast`):
  - Default suite: **all passed** (lib 12, adapters 23, api 12, contracts 2, lab_workspace 7, persistence 5, submissions 4 passed with 1 ignored). The default suite's QSS end-to-end test stages a synthetic registration of its own.
  - Real Catalunya set: the opt-in test `operator_registered_real_qss_set_runs_through_platform` ran with `--ignored` and `PLATFORM_WORLD_QSS_INPUTS_REL_PATH` set to the real set, and **passed**. It ran Rust submission, the Python runner and artifact storage, and an independent second submission reproduced the artifact byte for byte (`sha256:5f4872ea…`).
  - Jobs `20721` and `20722` passed the same default counts on earlier trees. Their "with env" runs did not exercise the real set, because the default test overrides the env with its own synthetic registration.
- `cargo fmt --check`: not clean, and it was not clean at HEAD either (formatting debt in files untouched here). It is not a gate for this follow-up.
- Real Catalunya comparison: recorded in `IMPLEMENTATION_STATUS.md`, 6 December 2026 section.
  - On the final tree, macOS gave `sha256:3e790955…` and HPC Linux gave `sha256:5f4872ea…`.
  - A field-by-field diff shows only floating-point differences: at most 2.9e-10 s in the lap time and 2.4e-8 m/s in the speed profile. The hashes, configuration, provenance and runtime versions are identical.
  - The artifact hash is therefore platform-specific.
- UI directories (`site/`, `ui/`, `web/`, `halo-spark/`, `portal/`, `world/`): diff fingerprint `4917f823…`, unchanged from before this work.
- `npm run verify` in `world/`: not run. This follow-up changes nothing in `world/`. The three track-stat fixture failures above, and the World tree's mismatch with its `MANIFEST.sha256` that the wider Python suites report, were both there before this work.
