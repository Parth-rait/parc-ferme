# Implementation status

**As of:** 25 November 2026, before any Track B phase starts. Update this file at every phase gate with the commands run and their real output.

## Track B Lab (`src/parc/lab`)

The executable Lab foundation, moved from its own package (`parcferme`) into `parc.lab` (D35). Everything runs on synthetic inputs and is labelled `SYNTHETIC_DEMO_ONLY`; none of it has touched the World.

| Module | Status | Evidence and limits |
|---|---|---|
| `rules` | implemented | 2026 ERS-K curves, read from `config/rules/2026/fia-section-c-issue-21.yaml`; piecewise tests at 290, 337.5, 340, 345 and 355 km/h |
| `powertrain` | implemented | battery ledger: conservation, the 4 MJ window and recharge ceilings tested; fuel flow as a ceiling function that needs a configured lower heating value |
| `envelope` | implemented | the World g-g-v contract: shape, monotonicity, interpolation, commit and provenance checks; tested on `tests/lab/fixtures/synthetic_ggv_envelope.json` |
| `qss` | implemented | fixed-line quasi-steady solver, cyclic forward and backward Heun passes in squared speed (the code solves the implicit trapezoidal step by bisection, not D09's explicit Heun at 1 m; see below) |
| `ideal_driver` | prototype | fixed-line direct transcription in CasADi with IPOPT, checked against `qss` on synthetic fixtures |
| `free_trajectory` | prototype | 2D Frenet-coordinate line optimisation; corridor and envelope tests on a synthetic circular track |
| `energy_ocp` | implemented | deployment allocation in CasADi with IPOPT, from supplied seconds-per-MJ sensitivities (to come from World perturbation runs); ends the lap at a given energy, 0 MJ by default (see below) |
| `pace` | implemented | reduced lap pace from tyre age, fuel and compound |
| `race` | baseline | seeded SC and VSC scenarios, pit loss, compounds, basic inventory and the two-compound rule |
| `contracts`, `track`, `cli` | implemented | Pydantic contracts, a synthetic track, the `parc-lab demo` command |

## Verified on 25 November 2026

In this repository, on CPython 3.11.18, with `uv sync --extra lab --extra optim --extra dev` (CasADi 3.8.2, NumPy 2.4.6, Pydantic 2.14.4, PyYAML 6.0.4; `uv.lock` regenerated):

- `make lab-lint`: `All checks passed!` and `24 files already formatted` (Ruff lint and format check; the foundation code was formatted with `ruff format` when it moved).
- `make lab-test`: `46 passed`.
- `make lab-demo`: `status SYNTHETIC_DEMO_ONLY`, `world_commit not-connected`; quasi-steady lap 83.76 s on the synthetic 5.2 km track; energy OCP `Solve_Succeeded` in 15 iterations; 312 strategy candidates over 64 scenarios. These numbers are not F1 predictions.
- `make architecture`: all checks pass (document, ownership, import, link and frozen-model checks).

Before the move, the same 46 tests passed in the foundation package on Python 3.13 (its own report).

## Found in review, 25 November 2026

An external review of the foundation, checked against the code the same day. W0 fixes these first (D44); none is fixed yet.

| Where | Finding | How it was checked |
|---|---|---|
| `race.py`, `evaluate_strategy` | A stop is charged under the race-control state of the new stint's first lap (the out-lap), not of the lap the car pits on, so a safety car on the in-lap alone gives the full green loss | read: the pit multiplier uses `scenario.states[lap - 1]` at the new stint's start lap |
| `race.py`, `search_one_stop` | `except ValueError: continue` wraps scoring as well as legality, so a scoring error drops a candidate silently (against PLAN.md section 2, rule 6) | read |
| `race.py` | Every set, the first stint's included, starts at age 0; used sets wait for W3's set IDs (D23) | read |
| `energy_ocp.py` | `terminal_energy_mj` defaults to 0 MJ and there is no charge-sustaining option; the demo goes from 3.4 to 0.2 MJ in one lap, a qualifying-style lap, not race pace | read |
| `qss.py` and its documents | D09, `docs/LAB_MATHEMATICS.md` section 6 and `docs/LLD.md` 7.1 describe explicit Heun (an Euler predictor) at Δs = 1 m; the code solves the implicit trapezoidal step for each segment's end speed by bisection, and the demo track uses Δs ≈ 7.2 m | read |
| `qss.py` runtime | 2.9 s a lap at 720 segments (7.2 m) and 21.4 s at 5,200 segments (1 m), about 4 ms a segment, on the macOS development machine; the two lap times agree to 0.008 % (83.759 s and 83.752 s) | measured |
| `tests/lab` | No grid-convergence test | read |

Speeding up the solver (vectorising the corner caps, or a JIT) waits until a phase needs many solves (PLAN.md section 10).

## 6 December 2026 — QSS ↔ World replay comparison (in review)

Plan: `docs/superpowers/plans/2026-12-06-qss-world-replay-comparison.md`. Status: implemented on `phase-1.1-world-ggv-ingestion`; no commit or merge by the workers; real-data numbers pending Opus's executed run.

**Modules and files**

- `src/parc/world/qss_inputs.py`: registers a set under `outputs/world_inputs/<set_id>/` (`parc.world.qss_inputs/1`): stages copies, validates hashes, the World run, the track pack and the GGV, and returns a `ValidatedQssInputs`. It also builds the graph's track-line input (`ds_m`, `curvature_inv_m`, labelled MODELLED and ASSUMED, never MEASURED or SYNTHETIC).
- `src/parc/world/qss_replay_comparison.py`: compares the QSS lap with the World lap at the same lap fraction, using the distance rule in `agreement`, and projects World positions onto the centreline as an identity check.
- `scripts/platform_lab_runner.py`: program `world_qss_vs_replay`, which needs `--qss-inputs-relpath` and has no synthetic fallback. It writes `qss_world_comparison.json` (`parc.lab.qss_world_comparison/1`).
- `contracts/lab/v1/graph_catalog.json`: graph `world_ggv_qss_vs_world_replay@1`, with `world_ggv_to_qss` unchanged. Its inputs come from the operator registration, not the checked-in file.
- `platform/` (Rust): the graph catalog reports the new graph unavailable when no valid registration is configured; submissions allow-list `world_qss_vs_replay` and verify the output.
- `src/parc/world/agreement.py`: a helper extracted only; `compare_lap` results are unchanged.
- Tests: `tests/world/test_qss_inputs.py`, `tests/world/test_qss_replay_comparison.py`, `tests/world/test_qss_world_e2e.py` (synthetic only), `tests/lab/test_platform_lab_runner.py`, and the case-insensitive assertion in `tests/world/test_hpc_replay.py`.

**Contract (refusals)**

A registration is refused with `QssInputError` when a path is absolute, contains `..`, or leaves `outputs/world_inputs/<set_id>/`; when any recorded sha256 differs; when the GGV is not a World MODELLED capability export with a 40-hex commit; when the pack manifest id or its `track_data.json` hash differs from the geometry; when the World replay fails `build_hpc_lap_replay` or its track, track hash, commit, vehicle or input-file hashes disagree; when the lap is lap 1, starts below 5 m/s, has a race event, is a pit or non-green lap; when the GGV is not dry; or when the geometry curvature needs a speed below the envelope's lowest knot (15 m/s). The comparison refuses when `|L_world − L_geom| / L_geom > 0.01`, or when the median projection error exceeds 0.005.

**Recorded, not refused** (`compatibility`, each `matched`, `recorded_difference` or `unavailable`):
- GGV track (`flat_pad`) against the circuit;
- compound, from the lap's `compound_id` in `laps.json`;
- fuel, from the lap's `fuel_mass_kg` in `laps.json`;
- car configuration hash (unavailable on the World side, so car identity is checked by car id plus World commit);
- driver pace;
- the envelope's top speed against the World lap's maximum speed.

On the reference lap these read:

| Item | GGV | World | Status |
|---|---|---|---|
| compound | soft | soft | matched |
| fuel | 35 kg | 82.69 kg | recorded difference |
| car configuration hash | present | none | unavailable |
| top speed | 80.0 m/s | 85.421 m/s | recorded difference |

The top speed is reported as it is and never clamped silently.

**Limits**

- Model against model: QSS and the World are both MODELLED. This is not validation against measured telemetry.
- No pass/fail tolerance is registered. None was set before a Catalunya number was seen, so the artifact sets `verdict: NOT_REVIEWED`.
- The staged W6 ALZ lap 1 (`w6-2a6a2bf842730ceb`) is not a valid comparison target. It is a standing start from −62 m and 0 m/s, on mediums, at AI pace 0.943, with a safety car from lap 2. QSS solves a cyclic flying lap.
  - Its local source has no `inputs/` folder, so staging it is refused for the missing run inputs before the lap checks run.
  - The lap-1 standing-start refusal itself is covered by a synthetic test (`test_refuses_standing_start_lap_one`).
- Speed MAE and RMSE are both weighted by the distance each World sample covers (the `agreement` rule).
- The run manifest's `track_version_id` is null, with a reason, because the manifest requires a platform ULID there. The geometry sha256 is recorded in `config_inputs.qss_geometry` and in `native_status`.
- Reference: World run `w6-dbc5278ec7d46aca` (Catalunya, `f12026-car`, seed 1, five laps; a single fictional driver `REF` at pace 1.0, ASSUMED; soft start, one stop to hard on lap 4; no race events). The compared lap is flying lap 2, chosen before any result was seen.
- Geometry: the curvature window of 60 m is ASSUMED, from `config/lab/w5_study.json#track_processing.curvature_window_m_world_track`. The track pack is a TUMFTM derivative, gitignored, and is registered under `outputs/world_inputs/` without being committed.
- GGV envelope speed domain 15–80 m/s under `cap_at_last_valid`.

**Real-data result.** Executed by Opus on 6 December 2026, macOS, CPython 3.11.18. The command was run twice into separate directories, and both outputs had identical bytes:

```
uv run --extra lab --extra optim --extra dev python scripts/platform_lab_runner.py --program world_qss_vs_replay \
  --qss-inputs-relpath outputs/world_inputs/catalunya_ref_lap2/qss_inputs.json --out-dir <dir>
```

Inputs: registration `sha256:d53298a6…`, GGV `sha256:26c66ce3…`, geometry `sha256:250dd66b…` (the same value as the World export's `config_hashes.track`). Parameters: `cap_at_last_valid`, `implicit_trapezoid`, 5 m spacing, 60 m curvature window (ASSUMED).

Both sides are MODELLED. The difference between them is a gap between two models, not an error against measured data.

| Quantity | Value |
|---|---|
| QSS lap time (Lab, reduced model) | 89.655 s |
| World lap time (World run `w6-dbc5278ec7d46aca`, `REF`, flying lap 2) | 98.342 s |
| delta s (QSS − World) | −8.687 s |
| delta % | −8.83 % |
| speed MAE, distance-weighted | 4.52 m/s |
| speed RMSE, distance-weighted | 6.40 m/s |
| speed max abs | 21.98 m/s |
| QSS converged | true |
| max lateral utilisation | 1.000 |
| QSS speed range | 22.5–80.0 m/s; the top is the envelope's 80 m/s cap |
| length check | geometry 4657.31 m, World 4661.15 m; relative difference 0.0008 |
| projection check | median lap-fraction error 0.0006 |
| World samples / dropped | 984 / 0 |
| artifact sha256 (macOS) | `sha256:3e79095504c0f33221e1d918e16909ac47835cf55db5edfa30d1995866c19790` |
| artifact sha256 (HPC Linux) | `sha256:5f4872ea709836cf0c3a4121f93dc614bb327f33e532e5d80819add94c0def5d` |

The artifact also records:
- `source_files`: the hash of every staged source file;
- `runtime`: the Python and NumPy versions it ran under;
- `configuration`: the hash of each source file it ran.

The artifact hash changed twice after the first run's `0d51e4c3…`, and no number changed either time:
- adding the `source_files` and `runtime` fields gave `9c8ce1a9…`;
- a formatting-only change to `hpc_replay.py` changed its configuration hash, giving `3e790955…`.

Repeat runs on one platform give identical bytes. Across platforms the bytes differ.

A field-by-field diff of the macOS and HPC Linux artifacts finds identical hashes, configuration, inputs, provenance and `runtime`. Only floating-point values differ:
- the QSS lap time by 2.9e-10 s;
- speed MAE and RMSE by at most 2.3e-10 m/s;
- single profile speeds by at most 2.4e-8 m/s.

The artifact hash is therefore platform-specific.

The real set also runs through the Rust platform. HPC job `20723` ran the opt-in test `operator_registered_real_qss_set_runs_through_platform` (`cargo test --test submissions -- --ignored`, with `PLATFORM_WORLD_QSS_INPUTS_REL_PATH` set to this set). The run went from Rust submission through the Python runner to a stored artifact. It succeeded with evidence class `[MODELLED, ASSUMED]` and verdict `NOT_REVIEWED`. An independent second submission reproduced the artifact `sha256:5f4872ea…` byte for byte, the same bytes the direct runner wrote on that node.

The QSS lap is faster even though the envelope caps it at 80 m/s, where the World reached 85.4 m/s. The recorded differences point in that direction:
- the GGV has 35 kg of fuel, the World lap 82.69 kg;
- the GGV is a steady-state limit sweep, the World an AI driver with transient physics;
- QSS drives the smoothed centreline, the World its own driven line.

Nothing was tuned to close the gap. No verdict is given.

## Not built yet

- The World: `world/` holds only its README. No source audit, export, rule correction, race weekend, 22-car field, circuit or throughput measurement exists (W0 to W4).
- The run platform (`src/parc/runs`), the World adapter (`src/parc/world`), JSON Schemas (`contracts/`) (W0, W1).
- World-coupled acceptance of any solver; 3D free trajectories; multi-lap tyre and energy control; styles (W5, W7).
- Strategy search on World races and its held-out regret (W6); API, agents and the React cockpit (W8); the bridge (W9).
- Wet races, red flags, damage, full FIA event legality.
- `Cut`, the number guard and `check_disjoint` (Track A's task A1 for the shared types, D36; PLAN.md W6 for World splits), and the World seed and circuit split. Until they exist, CLAUDE.md invariants 2, 3 and 13 have no code behind them in Track B.

## Housekeeping

- The first scaffold's `src/f1/` "Hello from f1" stub was removed on 25 November 2026; `src/parc/` is the only package.
- The repository's `.venv` belongs to the macOS checkout. In the Linux VM the environment lives outside the repository through `UV_PROJECT_ENVIRONMENT` (`docs/BUILD_AND_TEST.md`).
