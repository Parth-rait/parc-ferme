# What Track B (Parth) needs from Track A

**Status as of 4 December 2026.** Written by Neeti for Parth. Built alongside Track A's A7 (`PLAN_TRACK_A.md`, A7). Each item names the plan line it comes from, what exists on `main` now, and what remains. The decisions taken and the work still to do are in the last two sections.

Sources: `PLAN.md` W9 (Track B), `docs/LLD.md` section 12 (publication boundary), `docs/DECISIONS.md` D38 and D50, `TRACK_A_INTERFACE_REQUESTS.md`.

## 1. Publication bundle (blocking)

**Needed by:** Parth's `TelemetryPublicationAdapter` (W9).

**Must contain** (`docs/LLD.md` section 12):

- `publication_id` and a semantic version;
- producer commit and generation timestamp;
- source and session manifest, with the quality report;
- typed event, session, lap and circuit IDs;
- the `Cut` definition and the `ex_ante` / `ex_post` definitions;
- track outlines and lap-trace artefacts, each with provenance and uncertainty;
- calibration and comparison circuit IDs and their split hash. Track A has no split, so this is an explicit `null` with a stated reason;
- deployment estimates. Also an explicit `null` with a reason (D39).

**Status:** not built. The writer is `parc.publication.build_bundle(clean_root, out)` (A7, D50). It depends only on `parc.core` and `parc.data`. The clean data it reads covers 2022 to 2024 only. 2025 stays out until `docs/FREEZE.md` exists (D48).

**Our side:** A7 builds it. It is written once and never edited after publication. Each publication has its own id and version, and a changed bundle gets a new version.

## 2. Race data inside the bundle

**Needed by:** Parth's residual grading on lap, sector, stint, tyre and position (W9).

**Tables and their state:**

| Table | Contents | State |
|---|---|---|
| `laps` (race) | lap time, sectors S1–S3, speeds, compound, tyre age, fresh tyre, stint, pit in and out, position, gaps, track status, accuracy | Built (A1) |
| `car_data_clean` (race) | speed, RPM, gear, throttle, brake, DRS, distance, per driver and lap | Built (A1) |
| `positions` (race) | positions over time | Built (A1, used by the A5 dashboard) |
| `race_control` | safety car, flags and similar events | Built (A1) |
| Energy and battery | deployment, state of charge | **Not in scope** (D39). Null in the bundle. |

**Scope:** 2022 to 2024 for the first bundle. The 2025 holdout stays out until `docs/FREEZE.md` exists (D48). 2026 is out of scope (see section 7).

**Labels:** each value carries its evidence label. Measured timing is `MEASURED`. Tyre age and fuel effects are `MODELLED`. Anything inferred is `INFERRED`. Parth must keep these labels.

## 3. Strategy backend protocol (done on our side)

**Needed by:** Parth's `ParcStrategyBackend` in `src/parc/bridge/` (W9).

**Status:** `src/parc/strategy/protocol.py` is frozen since A2 and unchanged on `main`. Any change needs both owners (D38).

**Parth's side:** not started.

## 4. Backend registration (decided, Parth to confirm)

**Needed by:** the what-if engine calling Parth's backend.

**Status:** decided in section 8, decision 1. Needs Parth's agreement before the wiring is written (D38).

## 5. Shared core types (done on our side)

**Needed by:** Parth's adoption of `Cut`, `Figure`, provenance labels, `find_unsourced_numbers` and `ScriptedLLM` (`TRACK_A_INTERFACE_REQUESTS.md` items 1, 3a and 3b).

**Status:** on `main` in `parc.core`. Parth has not confirmed adoption.

## 6. Split and `check_disjoint` (no action from us)

Parth keeps this in `src/parc/runs/splits.py`, as `TRACK_A_INTERFACE_REQUESTS.md` proposes. The bundle carries a null split hash (section 1).

## 7. 2026 real-race data (not available)

**Needed by:** only a calibration of the 2026 car.

**Status:** Track A covers 2022 to 2025. 2026 is out of scope (`OUT_OF_SCOPE_V1`, D39). Decided in section 8, decision 3: W9's first milestone calibrates on pre-2026 data only, and 2026 is reported as not done.

## 8. Roadmap publications R1 to R6 (not needed for the demo)

Location, qualifying, stint, interval and race-control publications. Beyond Track A v1 (`TRACK_A_INTERFACE_REQUESTS.md` item 7).

## 9. RL (nothing requested)

RL is not in W9. Nothing is needed from Track A.

---

## Decisions

Adopted by Neeti on 4 December 2026, from the recommendations in the earlier draft. Where a decision changes a shared interface or the plan, it says so, and Parth confirms it.

1. **How Track A loads Parth's backend.** A `module:callable` string in `config/strategy.yaml`, resolved with `importlib` at run time. The same pattern as `--llm-factory` (D71), so Track A never imports `parc.bridge` and the import rules hold. **Changes a shared interface: Parth must agree before the wiring is written (D38).**

2. **Demo scope for W9.** Boundary only. Parth's backend stub passes Track A's protocol tests and returns `unavailable` with a reason where it has no answer. The bundle covers 2022 to 2024. No sim-versus-real result is claimed for Monday. A real race beside its World replay needs Parth's World runs and finalists, and is unlikely by Monday.

3. **2026 data.** W9's first milestone calibrates on pre-2026 data only, and the 2026 calibration is reported as not done. This does not reverse D39. **Parth to confirm, and a note goes into `PLAN_TRACK_A.md` and `PLAN.md`.**

4. **Bundle location, format and git.** `data/publications/<publication_id>/` with a JSON manifest and Parquet tables. Gitignored, like all of `data/`. Parth reads it from disk, as the data rules require. **Parth to confirm he can read Parquet in his environment.**

5. **Versioning and who publishes.** Track A publishes and Track B only reads. Each version is immutable. A new version gets a new id, and Parth's records name the publication id and hash they used.

6. **Tables in the first bundle.** `laps`, `car_data_clean`, `race_control` and track outlines. `positions` is included only if its size is under a limit set in `config/publication.yaml`. The limit is set after measuring the file size, not before. **Parth to confirm the limit.**

7. **Restoring D75.** Parth's branding decision is renumbered from D47 to D75 in the working tree, with the references in CLAUDE.md invariant 12, `world/UPSTREAM.md` and `world/public/brand/README.md` updated. It is not committed. **Parth to confirm the wording before it is committed.**

8. **Sharing.** Track A's and Track B's packages stay separate. Each track merges to `main` by PR. Neither edits the other's files without the owner's agreement.

---

## Work to do

Work for Track A (A7 and the A6 leftovers) and Track B (Parth's W9). Items are not dated; the demo is Monday 7 December 2026.

### Track A (Neeti)

- [ ] **H5:** write `eval/eligibility_expectations.yaml` for the 2022 to 2024 races (wet, red-flagged, shortened and data-thin) before the coverage run. Check whether it already exists.
- [ ] **Coverage run:** `make coverage` over every 2022 to 2024 race. Each is built or refused with a code. Verdicts match H5, the leak tests pass on every built race, and `reports/coverage.json` is written.
- [ ] **Publication bundle:** `src/parc/publication/` with `build_bundle(clean_root, out)` and `tests/publication/test_bundle.py`. Claim the package in `docs/OWNERSHIP.md` first.
- [ ] **Bundle config:** `config/publication.yaml` with the `positions` size limit, set after measuring.
- [ ] **Protocol conformance test:** `tests/strategy/test_protocol_conformance.py`, run against Parth's backend. If his backend isn't ready by Day 9, v1 ships on `baseline_v1`, and the report says so.
- [ ] **Backend registration:** the `module:callable` setting in `config/strategy.yaml` and the resolver in `parc.strategy`. Wired only after Parth agrees (decision 1).
- [ ] **Red team:** at least 21 cases in `eval/redteam.jsonl`, through `/ask` and directly through MCP, with `eval/evaluate.py`. Targets: block rate at least 80%, zero privileged-tool breaches.
- [ ] **Gate:** `config/gate.yaml`, `.github/workflows/ci.yml`, and `make gate-break` run in a temporary copy. Add `pip-audit` and `npm audit --omit=dev`. Register the self-hosted runner first (H9).
- [ ] **Signed-metric targets (H8):** confirm them on 2022 to 2024 before the freeze.
- [ ] **Load test:** `scripts/load_test.py`, Little's Law at 1, 2 and 4 users.
- [ ] **Rollback drill:** `scripts/rollback_drill.sh`, timed.
- [ ] **Freeze:** you commit `config/gate.yaml` and the code. Then write `docs/FREEZE.md` once, with the commit hash, the gate and comparison-rule SHA-256s, the weekend-prior setting and the thresholds.
- [ ] **Holdout:** only after the freeze, run 2025 once. Report per race and pooled, met or missed.
- [ ] **Clean clone:** `git clone`, then `make up`, in the slim non-root Docker image.
- [ ] **Handover pack:** `docs/handover/runbook.md`, the ADRs, `docs/handover/evaluation_report.md` and `docs/handover/do_not_use_for.md`.
- [ ] **A6 leftover:** build the rules index with `make rules-index` before sealing the stack.
- [ ] **A6 leftover:** warm the model before the demo. Report the time-to-first-token target as missed, as D74 says.

### Track B (Parth)

- [ ] **W8:** the API, agents and cockpit. Not on `main`.
- [ ] **W9 backend:** `ParcStrategyBackend` in `src/parc/bridge/`, passing the protocol conformance test. A stub is enough for the demo; it must return `unavailable` where it has no answer.
- [ ] **W9 adapter:** `TelemetryPublicationAdapter` reading the bundle, verifying its manifest, quality flags and split hash.
- [ ] **Adopt `parc.core` types**, or confirm he keeps his own (section 5).
- [ ] **Confirm** decisions 1, 3, 4, 6 and 7.
- [ ] **D75:** commit the renumbered entry with its references, once the wording is confirmed.

### Shared

- [ ] Agree the registration mechanism (decision 1) before either side writes wiring.
- [ ] Agree the demo boundary (decision 2) and say so in the handover.
- [ ] Decide, if needed, whether any 2026 calibration is attempted (section 7).
