# QSS ↔ World replay comparison: Stage 0 plan (Opus, reviewer only)

Date: 2026-12-06. Branch: `phase-1.1-world-ggv-ingestion`. Workers: three fresh Haiku subagents. At the owner's
request (2026-12-06) they run **in parallel**. Each owns disjoint files and codes against the interfaces in this plan,
not against another worker's code. Opus plans and reviews only. It does not write implementation code. It integrates
the three workers' output, runs every gate, and fills the real-data numbers into the docs.

## What exists (read, not assumed)

- `scripts/platform_lab_runner.py` runs graph `world_ggv_to_qss@1`: World GGV → `world.ggv.capability_to_envelope` →
  `lab.qss.fixed_line`. The track is hard-wired to `contracts/lab/v1/fixtures/synthetic_track_line_v1.json` (SYNTHETIC).
- Rust (`platform/src/application/{lab_workspace,submissions}.rs`) allow-lists that one program. It requires
  `track_length_m == 1200`, labels the geometry SYNTHETIC, flattens every graph's inputs into one global
  `input_artifacts` and `configuration`, and takes `expected_inputs.first()` as the GGV. `site/src/lab.ts` echoes the
  global `configuration` and `input_artifacts` back. `site/` must not change, so those globals must keep their meaning.
- `parc.lab.track_io.load_world_track_data` loads a World `track_data.json` into a Lab `TrackCorridor`.
  `config/lab/w5_study.json` `track_processing.curvature_window_m_world_track = 60.0` (ASSUMED, registered 2026-12-03,
  before any OCP result). It is the curvature rule used here. It was not chosen against this comparison.
- `parc.world.hpc_replay.build_hpc_lap_replay` checks a World export plus its run record (hashes, World/MODELLED,
  commit, track) and maps one lap to frames. The file is untracked but `tests/world/test_hpc_replay.py` is tracked.
- `parc.world.agreement` already compares a Lab QSS lap with a World lap at the same lap fraction
  (`distance_m / lap length`). Its speed RMS is weighted by distance. That logic is reused, not rewritten.
- `parc.lab` may import only `parc.lab` and `parc.core`, so the comparison lives in `parc.world`.

## Findings that shape the plan

1. **The staged Catalunya replay can't be the comparison target.** `w6-2a6a2bf842730ceb` ALZ lap 1 is a standing
   start: it begins at −62 m from 0 m/s. The car is on mediums (`M1`), its AI pace is 0.943, and a safety car runs from
   lap 2, fraction 0.3, for 3 laps. QSS solves a cyclic flying lap. The reference is therefore a new single-car World
   race, run on HPC with the existing W6 executor (`scripts/w6_make_corpus.run_one`, which writes `w6_run.json`):
   - Catalunya, `f12026-car`, seed 1, 5 laps;
   - one fictional driver `REF` at pace 1.0 (the World caps the AI at 0.999 of the car's limit), ASSUMED;
   - soft start (`S1`), one stop to `H1` on lap 4, no race events.

   **The compared lap is flying lap 2.** That choice was made before any result was seen.
2. **Geometry identity:** the W6 export's `config_hashes.track` = `sha256:250dd66b…` = sha256 of
   `world/public/tracks/catalunya/track_data.json`. The pack is a TUMFTM derivative and is gitignored, so it is
   registered under `outputs/world_inputs/` and never committed. A mismatch fails closed.
3. **Speed domain:**
   - The GGV's lowest knot is 15 m/s. The raw centreline has curvature spikes (R ≈ 3.6 m at 5 m spacing) that would need
     less speed than that, and the solver raises "speed is outside the exported g-g-v envelope". The registered 60 m
     window removes them. The check is explicit: a geometry that needs a speed below the lowest knot is refused with a
     clear message.
   - At the top, `cap_at_last_valid` caps at 80 m/s, while the World reached 81.9 m/s on the W6 lap. This is reported as
     a limitation and never clamped silently.
4. **Vehicle identity:**
   - The GGV has `context.car_id = f12026-car` and a car config hash. The W6 export has `config_hashes.car = null`.
     Identity is checked by car id plus World commit, and the car hash is recorded as `unavailable`, not `verified`.
   - Flat-pad GGV is accepted. Its operating context (soft, 35 kg fuel, 105 °C tyres, RAC ERS, clean air) is recorded
     beside the World run's: compound from `race.json`, and fuel as not available.
5. **No verdict:** `config/world/agreement_tolerances_w2.yaml` covers RISE only, and a Catalunya number has already been
   seen in Stage 0. The artifact reports metrics, sets `verdict: NOT_REVIEWED`, and is never labelled MEASURED.
6. **Pre-existing red at baseline** (each is fixed in the task that owns the file):
   - `ruff format --check` fails on `scripts/platform_lab_runner.py` and `tests/lab/test_platform_lab_runner.py`
     (Task 2);
   - `test_world_hpc_lap_clamps_only_tiny_negative_speed_noise` checks case-sensitively for "negative speed noise",
     but the module writes "Negative…" (Task 1: make the assertion case-insensitive and leave the message alone);
   - local rustc 1.85 cannot build the lockfile, which needs 1.88. The Rust gates run on HPC
     (`~/rust/bin`, rustc 1.100, `--offline`), and Opus runs them after each task;
   - `registered_world_ggv_qss_graph_runs_through_platform_and_artifact_is_retrievable` fails (HPC job 20714) whenever
     `PLATFORM_WORLD_GGV_REL_PATH` is unset. Rust always passes `--world-ggv-relpath contracts/lab/v1/fixtures/...`,
     and the runner refuses any path outside `outputs/world_inputs` (Task 2). The fix: Rust passes the flag only for an
     operator-registered path. The runner's refusal of arbitrary paths stays.
7. **World reference run (done by Opus on HPC, job 20713):**
   - Run `w6-dbc5278ec7d46aca`, executed by `run_one`. Lap times: 103.083 (lap 1, standing start), 98.342, 98.883,
     95.733 (pit-in), 126.500 (pit-out on hards).
   - `laps.json` carries `pit_in`, `pit_out`, `compound_id` and `fuel_mass_kg`. Task 1 uses those flags for lap fitness
     and records fuel from them.
   - Local copy: `outputs/qss_world_reference/w6-dbc5278ec7d46aca/`.

## Contract: registered input set `parc.world.qss_inputs/1`

An operator stages a set directory `outputs/world_inputs/<set_id>/` that holds only copies, never symlinks:

```
qss_inputs.json                 the registration (below)
ggv/ggv_capability.json         World GGV capability export
geometry/track_data.json        World track pack geometry
geometry/manifest.json          World track pack manifest
world_run/w6_run.json           World run record
world_run/inputs/*.json         run inputs (field, pit_plan, race_events, run_request)
world_run/export/manifest.json, laps.json, race.json, traces/<DRIVER>.json
```

```json
{
  "schema": "parc.world.qss_inputs/1",
  "set_id": "<directory name>",
  "ggv":      {"relpath": "...", "sha256": "sha256:..."},
  "geometry": {"relpath": "...", "sha256": "sha256:...", "pack_manifest_relpath": "...", "pack_manifest_sha256": "...",
               "track_id": "catalunya", "source_kind": "world_track_data",
               "processing": {"ds_m": 5.0, "curvature_window_m": 60.0, "label": "ASSUMED",
                              "source": "config/lab/w5_study.json#track_processing.curvature_window_m_world_track"}},
  "world_run": {"run_record": {"relpath", "sha256"}, "export_dir_relpath": "...",
                "files": {"<relpath>": "sha256:...", ...}, "driver_code": "REF", "lap_number": 2}
}
```

No timestamps, keys sorted, so a registration is byte-reproducible. Every relpath is repository-relative and lies
inside the set directory.

## Task 1 (Haiku 1): validated circuit geometry and input registration

**May modify or create only:**
- `src/parc/world/qss_inputs.py` (new)
- `tests/world/test_qss_inputs.py` (new)
- `tests/world/test_hpc_replay.py`: the case-insensitive assertion only
- `src/parc/world/hpc_replay.py`: only if a test proves a defect, and the reason must be reported

**Reuse:**
- `parc.lab.track_io.load_world_track_data`
- `parc.lab.ggv_adapter` (`capability_to_envelope` / its loader)
- `parc.world.hpc_replay.build_hpc_lap_replay`

**Interfaces (exact names):**
- `SCHEMA = "parc.world.qss_inputs/1"`; `ALLOWED_PREFIX = ("outputs", "world_inputs")`
- `class QssInputError(ValueError)`
- `stage_inputs(root, *, set_id, ggv, track_pack_dir, world_run_dir, driver_code, lap_number, ds_m, curvature_window_m) -> Path`
  - copies files into `root/outputs/world_inputs/<set_id>/`;
  - writes `qss_inputs.json`;
  - validates;
  - refuses an existing set directory, so sets are never overwritten.
- `validate_registration(root, relpath) -> ValidatedQssInputs`, a frozen dataclass with these fields:
  - `registration`, `registration_sha256`;
  - `ggv` (dict), `ggv_sha256`;
  - `track` (`LoadedTrack`), `geometry_sha256`, `track_id`;
  - `replay` (dict from `build_hpc_lap_replay`);
  - `file_hashes` (relpath → sha256, every file used);
  - `compatibility` (dict);
  - `limitations` (list of str).
- `track_line_input(v: ValidatedQssInputs) -> dict`: a graph input with unit `ds_m, curvature_inv_m; SI` and value
  `{ds_m, curvature_inv_m, name}`. Its provenance has `evidence_class ["MODELLED", "ASSUMED"]`, the geometry relpath as
  `source`, and a caveat.
- CLI: `python -m parc.world.qss_inputs stage ...` and `... validate --relpath ...` (prints JSON summary).

**`validate_registration` refuses with `QssInputError` when any of the following holds:**
- path:
  - the relpath is absolute or contains `..`, or is not under `outputs/world_inputs/<set_id>/`;
  - any referenced file resolves outside the set directory (symlinks included);
- integrity: any sha256 differs from the recorded one;
- GGV: not `export_kind == capability` with provenance `origin world` and `label MODELLED`, or a `world_commit` that is
  not 40-hex;
- geometry:
  - the pack manifest `id` differs from `track_id`;
  - the pack manifest's `track_data.json` asset hash differs from the geometry sha256;
- World run:
  - `build_hpc_lap_replay` raises;
  - the replay `track_id` differs from the geometry `track_id`;
  - the export manifest `config_hashes.track.hash` is null or differs from the geometry sha256;
  - the run's input files differ from the run record's `input_files` hashes;
- vehicle and source:
  - GGV `context.car_id` differs from the replay `vehicle_id`;
  - the GGV `world_commit` differs from the export `world_commit`;
- lap fitness:
  - `lap_number == 1`;
  - the first frame speed is below 5 m/s, or the first `distance_m` is below 0;
  - the run's `race_events.json` lists any event;
  - the lap is a pit-in or pit-out lap (`laps.json` `pit_in` / `pit_out`) or a lap with `track_state` other than green;
- operating conditions:
  - GGV `context.dry` is not true;
  - any geometry node has `|κ| > lateral_max(v_min) / v_min²`, with `v_min` the envelope's lowest speed. The message
    names the node distance and the radius.

**Recorded, not refused** (`compatibility`), each item `{ggv, world, status}`, where status is one of
`matched` / `recorded_difference` / `unavailable`:
- GGV `track_id` (`flat_pad`) vs the circuit;
- compound (World `starting_compound_id` from `race.json`);
- fuel (`unavailable` in the World export);
- car config hash (`unavailable` on the World side);
- driver pace;
- the envelope's top speed vs the World lap's maximum speed.

**Tests (synthetic, written first, in `tmp_path` roots, generators that never import the code under test):**
- one passing registration;
- one test for each refusal above;
- a byte-reproducible `qss_inputs.json`;
- a refusal to overwrite an existing set;
- `track_line_input` labels that are never MEASURED or SYNTHETIC.

**Gate (run and report the output):**
- `uv run --extra lab --extra optim --extra dev pytest tests/world/test_qss_inputs.py tests/world/test_hpc_replay.py tests/world/test_agreement.py tests/lab/test_w5_track_io.py -q`
- `ruff check` and `ruff format --check` on the new and changed files.

## Task 2 (Haiku 2): comparison engine, runner program, Rust registration

**May modify or create only:**
- `src/parc/world/qss_replay_comparison.py` (new)
- `src/parc/world/agreement.py`: extract a helper only. `compare_lap` results must stay identical, and
  `tests/world/test_agreement.py` must still pass.
- `scripts/platform_lab_runner.py`
- `contracts/lab/v1/graph_catalog.json`: add a graph and leave `world_ggv_to_qss` byte-for-byte unchanged
- `platform/src/application/{lab_workspace,submissions}.rs` and `platform/tests/{lab_workspace,submissions}.rs`
- `tests/world/test_qss_replay_comparison.py` and `tests/lab/test_platform_lab_runner.py`
- `Makefile`: `lab-platform-*` file lists only

**Comparison (`compare_qss_to_world(qss: dict, track: LoadedTrack, replay: dict) -> dict`):**
- Shared coordinate: lap fraction. QSS nodes are at `cumsum(ds)/L_geom`; World samples are at
  `distance_m / L_world`, where `L_world` follows `agreement.lap_length_m`'s rule. Samples outside [0, 1) are dropped
  and counted.
- Refuse (`QssInputError` or `ValueError` with a message) when:
  - `|L_world − L_geom| / L_geom > 0.01`, which would mean the geometry and distance coordinate aren't the same lap;
  - the median of `|f_projected − f_world|` exceeds 0.005, where `f_projected` comes from projecting the World positions
    (x, −z) onto `track.centreline_xy`. This is an independent identity check of the distance coordinate.
- Metrics:
  - `qss_lap_time_s`, `world_lap_time_s`;
  - `delta_s` (QSS − World), `delta_pct` (relative to World);
  - `speed_mae_mps`, `speed_rmse_mps` (distance-weighted as in `agreement`), `speed_max_abs_mps`;
  - `n_world_samples`, `n_dropped`;
  - `profile`: aligned arrays `fraction`, `distance_m`, `qss_speed_mps`, `world_speed_mps` on the World samples.
- No tolerance, no pass/fail. `verdict: "NOT_REVIEWED"`.

**Runner program `world_qss_vs_replay`:**
- Arguments: `--qss-inputs-relpath outputs/world_inputs/<set>/qss_inputs.json`. There is no synthetic fallback: a
  missing argument is an error.
- Steps: `validate_registration`, then the graph (envelope + `lab.qss.fixed_line` on `track_line_input`), then
  `compare_qss_to_world`.
- Writes `qss_world_comparison.json` with:
  - `schema: parc.lab.qss_world_comparison/1`;
  - `graph_id: world_ggv_qss_vs_world_replay`, `graph_version: "1"`, and `functions`;
  - `parameters` (`top_knot_policy`, `integrator`, plus `ds_m` and `curvature_window_m` from the registration, both
    ASSUMED);
  - `configuration`;
  - `inputs` (each relpath with its sha256);
  - `outputs.qss` (lap time, converged, `max_lateral_utilisation`, speed);
  - `outputs.world` (`replay_id`, `source_run_id`, `race_id`, lap, lap time, `world_commit`, `vehicle_id`, `track_id`);
  - `outputs.comparison`;
  - `compatibility` and `limitations`;
  - `provenance`: `evidence_class ⊆ {MODELLED, ASSUMED}`, caveats for both the World and QSS sides;
  - `verdict`.

  It has no timestamps and `sort_keys`, so the bytes are reproducible.
- `configuration` holds:
  - the hash of `graph_catalog`;
  - the hashes of the top-level `configuration_files`;
  - the hashes of this graph's own `configuration_files` (`qss_inputs`, `qss_replay_comparison`, `agreement`,
    `hpc_replay`, `track_io`);
  - each registered input's hash.
- The existing `world_ggv_to_qss` program and its output are unchanged apart from formatting.

**Graph catalog:** `world_ggv_qss_vs_world_replay@1` has:
- `"program": "world_qss_vs_replay"`;
- its own `configuration_files`;
- `"operator_registration": {"env": "PLATFORM_WORLD_QSS_INPUTS_REL_PATH", "schema": "parc.world.qss_inputs/1"}`;
- `inputs: []` in the checked-in file. The inputs come from the registration.

**Rust:**
- `lab_workspace::graph_catalog`:
  - top-level `configuration` and `input_artifacts` are computed from `world_ggv_to_qss` only, as before;
  - the new graph gets a per-graph `configuration` and `input_artifacts` when the env var names a valid registration.
    The registration must be under `outputs/world_inputs/`, use normal components, be contained, and have the right
    schema. Every referenced file must be contained and its hash must equal the recorded hash;
  - otherwise the graph gets `"available": false` and an `unavailable_reason`;
  - a missing registration never fails the catalog endpoint.
- `submissions`:
  - allow-list `world_qss_vs_replay`;
  - the request must name the graph, carry `scenario.track_id` equal to the registration's `track_id`, and have
    `track_length_m` null;
  - `configuration` and `inputs` must equal the graph's own;
  - the manifest's `track_version_id` is the geometry sha256, the provenance is MODELLED + ASSUMED (no SYNTHETIC), and
    the limitations state the comparison is model against model;
  - the runner gets fixed arguments;
  - the output is verified: schema, `graph_id`, configuration and inputs equal, no `MEASURED` anywhere in
    `provenance`, and `verdict == "NOT_REVIEWED"`.
- Tests:
  - the catalog without the env var still serves `world_ggv_to_qss`, with the new graph unavailable;
  - the existing `world_ggv_to_qss` e2e and independent reproduction still pass;
  - a registration outside `outputs/world_inputs` or with a tampered hash is refused;
  - a request with the wrong `track_id` is refused;
  - the new graph's e2e, run against a synthetic registration written under a test-only
    `outputs/world_inputs/_rust_test_<pid>/` directory that is removed afterwards. It submits, verifies, retrieves the
    artifact and runs an independent reproduction with identical bytes;
  - the pre-existing fixture-path bug is fixed: Rust passes `--world-ggv-relpath` only for an operator-registered path,
    and the existing `world_ggv_to_qss` e2e passes with `PLATFORM_WORLD_GGV_REL_PATH` unset.

**Gate:**
- Task 1's gate;
- `make lab-platform-verify`;
- `pytest tests/world/test_qss_replay_comparison.py`;
- Rust: `cargo test --offline --locked` on HPC (see Logistics).

## Task 3 (Haiku 3): end-to-end, integrity, reproducibility, documentation

**May modify or create only:**
- `tests/world/test_qss_world_e2e.py` (new)
- `docs/INTEGRATION_MATRIX.md`, `docs/IMPLEMENTATION_STATUS.md`, `docs/PHASE_1_1_AND_2_ACCEPTANCE.md`

(With the workers in parallel, every Rust test, the new graph's e2e included, belongs to Task 2, so no two workers
edit the same file.)

**Tests:**
- a full synthetic set staged, then the runner run twice into different directories, giving identical bytes;
- an independent recomputation of MAE/RMSE/delta from the artifact's own profile arrays, as a second implementation;
- tampering each registered file is refused;
- `MEASURED` appears nowhere in the artifact.

**Docs:** record only the commands actually run, with their real output and the real Catalunya numbers Opus supplies.
Model against model, not validation.

## Logistics and stop conditions

- **Opus, between tasks:**
  - reviews the diff;
  - reruns the gates;
  - rechecks the UI fingerprint (`site ui web halo-spark portal world` diff plus untracked hash; baseline
    `4917f823…`);
  - runs the Rust gate on HPC (snapshot to `~/f1_qssworld`, `~/rust/bin`, `--offline`, `.venv` linked);
  - stages the real Catalunya set and runs the real comparison after Task 2.
- **Workers stop and report, not improvise, if any of the following happens:**
  - a check would have to be loosened;
  - the maths model would have to change;
  - a file outside the task's list would have to change;
  - the real inputs fail validation.
- **Out of bounds:**
  - no commits by workers; Opus commits accepted work with explicit paths;
  - nothing is pushed;
  - nothing is merged.
