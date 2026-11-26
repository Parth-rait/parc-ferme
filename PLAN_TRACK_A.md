PLAN_TRACK_A.md — Parc Fermé Track A: real telemetry and deployment estimation
Date: 26 November 2026
Owner: Neeti (Track A: real-world telemetry and real-race investigation)
Target window in the original plan: 24 November–6 December 2026; demonstration target 7 December 2026. The owner must rebaseline dates if this window changes.
Scope: Track A only. Track B's World, Lab, simulator, race strategy search and simulation product remain in PLAN.md and are not duplicated here.

Document status: This is the standalone Track A plan, organised from the previously agreed Part A scope and the current Track B ownership/interface contract. It is not a claim that a previously missing PLAN_TRACK_A.md was recovered verbatim. Neeti should review and freeze this file before implementation proceeds against it.
0. Goal
For a 2026 F1 session, produce a trustworthy, cut-aware account of what each car did on each straight and lap:
- classify the observed driving state over time and distance: deploying, energy-limited, harvesting or braking;
- estimate where electrical deployment appears to end, with an uncertainty interval;
- estimate relative deployment energy, without claiming that battery state of charge is directly measured;
- state which conclusions are measured, inferred or modelled, and how much each can be trusted;
- preserve enough provenance for another person to reproduce every result from the frozen source snapshot, rule bundle, estimator version and split.
The real-side pipeline must be independent of Track B's simulation assumptions. It is tested against independently generated synthetic ground truth and real events where the regulations constrain the answer. The final output is an immutable, versioned publication bundle consumed by Track B and by Track A's own real-race tools.
1. Non-negotiable architecture and evidence rules
1. Track A is the real-data producer. It owns acquisition, normalisation, quality reporting, real-lap reconstruction, deployment estimation, real-race retrieval and its data/estimate agents.
2. Track A does not import Track B's models. No imports of Track B's lap solver, energy model, powertrain, race engine, World adapter or Lab estimators. Track B does not import Track A's estimator or synthetic generator.
3. No circular calibration. Track B's simulated laps may be used as an external test of a Track A estimator, but never to tune that estimator. Track A's independent generator and Track B's lap solver remain separate implementations.
4. Every read has a knowledge cut. No row, message, telemetry sample, regulation update or later session beyond the requested Cut may influence an ex-ante answer. A reconstructed lap must be unchanged when later data is altered.
5. Every number has provenance. User-facing values are tagged MEASURED, INFERRED or MODELLED. Inferred/modelled figures carry a caveat and uncertainty. Battery state of charge is not measured: deployment inference is INFERRED; any SoC trace is MODELLED.
6. Ex-ante and ex-post are distinct. Use the canonical labels ex_ante (information available at the cut) and ex_post (hindsight). Never blend them without labelling the result.
7. Unknown rules produce an explicit refusal. A rule-dependent estimate must cite the dated primary source and effective date. If the source does not resolve the question, return an explicit unknown/unsupported result rather than guessing.
8. A person owns final decisions. Agents may retrieve, estimate, explain and stress-test; they do not silently promote estimator versions or make an operational race decision.
9. Reproducibility before scale. Tests use frozen fixtures and no live network or live model. Real snapshots are explicit, rate-limited, cached and hashed artifacts.
2. Ownership boundary and Track B interfaces
Track A owns
- OpenF1 acquisition and source snapshot creation;
- gold-table normalisation and quality reports;
- shared provenance/cut primitives assigned to Track A;
- synthetic telemetry with known planted truth;
- track geometry/trace contracts and real-lap reconstruction;
- calibration/comparison split and pre-registration;
- date-aware regulation lookup for interpreting real telemetry;
- deployment-endpoint and relative-energy estimator, its baselines and validation;
- the real-data API, read-only tools, agents, user-facing trust panel and handover package;
- the Track A publication bundle and the Track A-side StrategyBackend protocol.
Track B owns
- the LibreCorsa-based World and its physical/race-control extensions;
- the Python Lab, QSS/OCP, simulation-derived pace models and strategy search;
- World-run orchestration and simulated race outputs;
- the Track B implementation of a StrategyBackend that Track A can call, plus the later sim-versus-real consumer bridge.
Track A must not fetch raw telemetry on behalf of Track B or expose raw provider access as the integration contract. Track B consumes the versioned publication bundle through its read-only adapter. Track A calls a backend through a stable protocol; it must not import Track B implementation modules.
Shared contracts
- Track A creates the shared Cut, provenance labels and Figure primitives in parc/core; Track B adopts those types rather than forking them. Changes to shared types require both owners' review.
- Segment, TrackModel and LapTrace are shared physics/telemetry boundary types. Freeze their fields, units, coordinate frame and semantics before either side builds dependent code.
- The canonical publication bundle is specified in docs/LLD.md §12. It must be versioned and carry source-manifest hash, quality flags, cut semantics, split hash, rule-era metadata and estimator/model versions.
- Track A owns the StrategyBackend protocol at src/parc/strategy/protocol.py; Track B supplies the implementation behind that protocol. Freeze the protocol at the agreed Track A interface task before either side depends on implementation details. Record the protocol version in the publication/integration contract.
- Track A and Track B maintain their own operational rule configurations where their purposes differ. Track A's date-aware regulation lookup supports interpretation of observed telemetry; Track B independently maintains FIA-derived World-enforcement configuration. They may cross-check citations and schema, but neither silently consumes the other's derived constants as ground truth.
3. Workstreams and milestones
Workstream	Owner	Target	Main output
Part 0 — shared foundation	Both; explicit owner per shared file	First	Core provenance/cut types, frozen trace contracts, gate/CI interfaces
A1 — data and source snapshot	Neeti	24 Nov onward	Cached OpenF1 fetcher, immutable snapshot, quality report and data card
A2 — regulations lookup and shared interfaces	Neeti, with Track B review for shared interfaces	Before estimator freeze	Dated rule lookup, citations, golden questions, regime metadata, frozen boundary protocol
A3 — synthetic ground truth	Neeti	Alongside A1/A2	Independent straight-line energy/telemetry generator and truth artifacts
A4 — telemetry and reconstruction	Neeti	After A1/A3 foundations	Track model, real LapTraces, per-lap features and driving-state labels
A5 — split and pre-registration	Neeti; human approval	Before inspecting test-race estimator results	Frozen config/splits.yaml, hypotheses, thresholds and leak checks
A6 — deployment estimator and validation	Neeti	After A2–A5	Versioned per-straight estimates, intervals, controls and evaluation report
A7 — service, agents and interface	Neeti	After stable A1–A6 contracts	Health/metrics API, read-only tools, agent playbook, map/trust UI and handover


The target demo date in the source plan is 7 December 2026. Dates are planning targets, not evidence that a milestone is complete. A milestone closes only with test output, immutable artifact hashes and a short report.
4. A1 — Data acquisition and frozen source snapshots
Goal: Build one reliable, rate-limited and cached acquisition path. OpenF1 is the primary source; every network operation stays in the ingest layer.

Build
- Implement fetch(year, out, client, max_per_s=2.5) with retry/backoff for HTTP 429 and one JSON file per endpoint/session under bronze/.
- Initially ingest Race, Qualifying and Practice 1–3 sessions; on sprint weekends retain the defined session codes only: R, Q, FP1, FP2, FP3.
- Ingest the endpoints required by the gold tables: meetings, sessions, drivers, laps, stints, pit, position, race control, weather and track outline/location; add per-driver car_data and location telemetry only when telemetry=True and only for Race and Qualifying sessions.
- Normalise to gold tables: sessions, laps, pits, intervals, status, weather, track_outline, track_position, grid; telemetry mode additionally produces car_data and per-driver location.
- Join stints to laps for compound, stint and tyre age. pit_in marks the entry lap; pit_out marks the following lap. pit_lane_s uses the provider's lane-duration field, not total pit duration.
- Assign telemetry samples to laps by lap-start intervals; samples outside every lap receive a null lap and are counted/dropped by quality checks. Convert units to SI once, at ingestion, after checking the current provider documentation and recording undocumented conversion decisions.
- Write frozen, hashed snapshots. Large telemetry tables are partitioned by event/session; every partition is included in the manifest. Snapshot reads must preserve the Cut visibility rule and must not open partitions later than the requested session.
- Produce quality_report.json and a data card documenting coverage, exclusions, field meanings, units, known gaps and source dates.
- Develop the pipeline using 2025 data; estimate 2026 sessions. Freeze the 2026 source snapshot on a fixed, owner-declared date before final evaluation.
Gold-table semantics
- laps: event, session, driver, lap, lap time, compound, tyre age, stint, pit-in/out, track status, wet flag, position and cumulative time.
- pits: event, session, driver, lap and pit-lane duration.
- intervals: event, session, driver, lap, gap ahead and gap to leader; choose the record nearest lap end and preserve nulls.
- status: most severe status active during the lap, using the documented severity ordering.
- weather: rainfall and air/track temperatures by event/session/lap.
- car_data: UTC and lap-relative time, speed, throttle, brake, gear, RPM and DRS.
- location: UTC and lap-relative time and x/y/z coordinates in SI units.
Quality rules
- Missing required table/column, empty session, more than 5% of race laps dropped, or non-increasing cumulative time is fatal.
- Implausible/missing lap times are dropped and counted.
- For each session/driver, report median telemetry sample gap, share of samples assigned to a lap and location-scale checks. A failing session-driver telemetry pair is excluded from telemetry tables and listed in QualityReport.excluded; it is not silently accepted.
Minimum tests / gate
- Hand-written bronze fixtures normalise to expected gold values, including stint age, pit flags, status and cumulative time.
- HTTP 429 backoff is tested through a mock transport; tests never call the live network.
- Telemetry is off by default; when enabled, it is fetched only for Race and Qualifying.
- Every assigned sample lies within its lap; out-of-lap samples are counted.
- A cut cannot see later laps or later sessions; partition pruning must not open later partitions.
- Frozen snapshot manifests verify; rebuilding from identical bronze data produces identical gold content hashes.
Deliverable: one cached OpenF1 fetcher, bronze/gold snapshot store, quality report and data card.
5. A2 — Regulations lookup and shared interface contracts
Goal: Interpret observed 2026 telemetry against the rules effective on the relevant race date, and refuse questions the source does not settle.

Build
- Maintain config/regimes.yaml and the Track A regulation lookup bundle with effective dates, rule identifiers, exact source title/version/date, article/section, quoted or transcribed operative value, units, applicability and reviewer status.
- Cover the values needed by the estimator: power limits, recharge limits, ramp rates, Overtake eligibility/behaviour and relevant event-specific or package changes.
- Return the rule set effective for the event/session date. Never apply today's rules retrospectively to an earlier event.
- Build approximately 30 golden regulation questions with expected answers and source citations. Include boundary cases, event/date changes and questions for which the correct outcome is “not established by the source”.
- Populate the Track A real-telemetry interpretation rules. Track B's World enforcement constants remain independently owned and verified by Track B under its plan; cross-check source interpretation but do not create a hidden shared owner for World configuration.
- Freeze the shared Cut, provenance, Figure, Segment, TrackModel and LapTrace contracts with both owners' review where they are shared.
- Own and publish the Track A StrategyBackend protocol at src/parc/strategy/protocol.py; define typed inputs, cut semantics, supported what-if operations, output provenance, unsupported responses and protocol version. Track B implements the backend; Track A must not import that implementation.
Minimum tests / gate
- Golden questions pass against the dated primary documents.
- Effective-date boundary tests choose the correct rule version.
- Missing or ambiguous source coverage returns an explicit refusal, never a guessed constant.
- Every rule-derived figure carries its citation and effective date.
- Protocol contract tests can be run by both tracks without importing the other track's implementation.
- Shared type/schema drift is detected in CI.
Deliverable: cited, date-aware regulation lookup; regime metadata; frozen cross-track contracts and protocol.
6. A3 — Synthetic telemetry and deployment ground truth
Goal: Independently test whether the estimator can recover a known energy/deployment policy from telemetry shaped like the real source.

Build
- Implement a straight-line car generator under the dated 2026 energy rules.
- Model power limit versus speed, separately for normal and Overtake operation, ramp rates and recharge caps using the Track A rule bundle.
- Plant a known deployment policy and known point(s) where deployment ends or becomes energy-limited.
- Sample the generated signals with OpenF1-like irregular timestamps, sampling gaps, quantised speed and separate clocks where the fixture requires them.
- Save the exact generating parameters, planted deployment schedule, event conditions and truth labels in truth.json beside the generated fixture.
- Keep this generator independent of parc.physics, parc.telemetry, parc.correlate, Track B's Lab and World code. It is a second implementation, not a wrapper around the estimator.
Minimum tests / gate
- Generator is deterministic for a fixed seed.
- Truth file exactly records the planted policy and relevant physical/rule parameters.
- Estimator recovery is scored against known synthetic truth, including uncertain endpoint intervals.
- Generator imports no estimator, simulator or World implementation.
Deliverable: reproducible synthetic ground-truth dataset with a known deployment policy.
7. A4 — Track model, real-lap reconstruction and driving-state labels
Goal: Reconstruct a trustworthy per-lap trace from sparse, noisy, irregular telemetry without leaking future information.

Build
- L0 reconstruction: implement reconstruct using car_data and location through the cut-filtered snapshot API. Project location samples onto the track line using a spatial index followed by local refinement; reject samples too far from the line; cross-check projected distance against integrated speed.
- Resample speed onto a declared distance grid. Mark samples invalid across gaps longer than the allowed threshold; never interpolate across a long gap. Estimate v_sigma_mps from speed rounding, sampling and alignment uncertainty. Take lap and sector times from the timing table, not reconstructed distance integration.
- L1 track model: produce Segment, TrackModel and LapTrace contracts. Prefer pinned static TUMFTM geometry where available and licensed; use it as a cross-check. When geometry is derived from telemetry, use a session outside the comparison side, record that source session/cut, and permit it only for later cuts. Do not derive a track from a comparison event and then evaluate the same event with it.
- L2 per-lap features: compute distance/segment features and compare reconstructed lap/sector times with timing records and speed traps where available. Preserve validity masks and uncertainty; do not turn gaps into apparently precise data.
- L3 driving-state labeller: label deploying, energy-limited, harvesting and braking states using measured channels, rule constraints and explicit inference logic. Each label has a confidence/uncertainty representation and supporting interval/segment evidence.
- Maintain explicit origin and provenance: directly sampled values may be MEASURED; projected, resampled or aligned values are INFERRED.
Minimum tests / gate
- Closed-circle curvature and length checks; invalid closure or length mismatch is rejected.
- Synthetic corners/straights match planted geometry.
- Reconstructed speed matches synthetic truth within its declared uncertainty on valid samples.
- Planted telemetry gaps remain invalid, not interpolated.
- Lap/sector times come from the timing source.
- Reconstructing lap N is invariant to any mutation of data after lap N; a request beyond the cut is rejected.
- Track geometry derived from telemetry obeys its source-cut restriction.
- Run make lint && make test; import boundaries remain enforced.
Deliverable: versioned track models, real LapTraces, per-lap features and driving-state labels with validity and uncertainty.
8. A5 — Calibration/comparison split and pre-registration
Goal: Freeze how the estimator will be evaluated before looking at the 2026 test-race outcomes.

Build
- Create config/splits.yaml with one split per relevant era: calibrate, compare, author and written date.
- Place the 2–3 feasibility races and all pooled fitting on the calibrate side. Keep the designated 2026 test races on the compare side.
- Pre-register research questions, hypotheses, primary metrics, thresholds, exclusion rules, baselines, positive/negative controls and the treatment of null results before any estimator run on test races.
- Implement OverlapError, load_splits and check_disjoint. Every fit, refit, pooled estimate and comparison checks circuit disjointness. Every version records fitted_on.
- Do not edit the split after test results are seen. Any necessary change creates a new, explicitly versioned evaluation protocol and invalidates the old comparison claim.
Minimum tests / gate
- Any circuit on both sides hard-fails and is named.
- Fit on a comparison circuit hard-fails.
- Comparison against a version trained on that circuit hard-fails.
- Synthetic fixture split is disjoint and has the intended planted held-out circuit.
- Pre-registration file and split hash are frozen before test-race evaluation.
Deliverable: frozen split, pre-registration and automated overlap guard.
9. A6 — Deployment estimator and validation
Goal: Estimate where a car's electrical deployment appears to end on each straight, with calibrated uncertainty, and compare cars without pretending to observe battery SoC directly.

Estimator design
- For each car/straight, compare a no-derate explanation with alternatives in which a derate begins at candidate location s.
- Produce an estimated deployment-end location/probability and uncertainty interval, or an explicit “not identifiable / insufficient evidence” result.
- Estimate relative deployment energy only to the extent supported by observed channels and rule constraints. Do not report absolute battery SoC as measured.
- Pool engine-power information at power-unit-maker level and drag information at team/circuit level only where the pre-registered model and identifiability checks support pooling. Report uncertainty and prior influence.
- Enforce the A2 rule constraints by date and operating mode.
- Version every fit, input snapshot, split, rules bundle and estimator configuration.
Required baselines
- f1-battery threshold estimator (MIT; credit the source and version used).
- A clearly specified naive rule baseline.
- The Track A estimator.
Research questions and controls
- RQ1 — Synthetic recovery: can the estimator recover known planted deployment endpoints and intervals on A3 synthetic ground truth?
- RQ2 — Real-event controls: do positive controls behave as expected where regulations fix or constrain the answer? The original plan names Overtake eligibility, per-event recharge limits and the April package as positive controls. Include negative controls where no deployment-end change should be inferred.
- Report false positives, false negatives, interval coverage, endpoint error, calibration and abstention/identifiability rates.
- Report a null result with its uncertainty/bound. Do not convert “not detected” into “did not happen”.
- Perform prior-dominance and sensitivity checks; where priors dominate, identify the parameters and downgrade confidence rather than presenting a precise point estimate.
Minimum tests / gate
- Synthetic planted endpoint recovery meets the pre-registered thresholds.
- Positive controls are detected in the expected direction; negative controls do not generate unsupported detections.
- Baselines are run on the same frozen data and cuts.
- Held-out comparison circuits are never used for fitting, feature selection or threshold changes.
- Rule constraints are checked at all relevant points; source gaps produce abstention.
- Every estimate is reproducible from immutable inputs and carries an interval, caveat, estimator version and evidence trace.
Deliverable: versioned deployment estimator, baseline comparison and RQ1/RQ2 evaluation report.
10. A7 — Service, agents, interface and handover
Goal: Make the real-data product inspectable and usable without allowing an LLM to invent measurements or estimates.

Build
- API with health and metrics endpoints; expose only versioned, cut-aware read operations over the published data and estimate artifacts.
- Read-only MCP tools for event/session selection, per-driver/lap trace retrieval, deployment estimates, rule/source lookup, quality status and uncertainty inspection.
- One bounded playbook:
  1. Data agent: returns measured figures and quality/source evidence.
  2. Estimate agent: returns inferred deployment estimates, intervals, caveats and dated rule citations.
  3. Principal summary: synthesises the tool outputs and flags disagreements/unknowns; it does not create numerical results.
- Ollama is the default local model endpoint. Record model identity, prompt/tool versions, token/cost and latency per brief. Tests use scripted model responses; no live model is required for CI.
- UI: 2D track map coloured by driving state; per-straight deployment endpoint and relative-energy view; trust/quality panel; data cut and source provenance; chat/brief view.
- Red-team the number guard, prompt/tool boundary, unsupported questions, future-data leakage and fabricated citations.
- Prepare a handover pack: how to fetch/freeze a snapshot, reproduce an estimate, interpret uncertainty, add a rule source, run the gate and publish a new version.
Minimum tests / gate
- API health/metrics and read-only tool contract tests.
- An answer cannot read beyond its cut.
- LLM output cannot introduce an unsupported number; one regeneration is allowed, then use a deterministic template.
- Every displayed number links to its measured/inferred provenance, uncertainty, caveat and source/run artifact.
- Unsupported/unknown rule questions produce explicit structured responses.
- Agent playbook order and tool budgets are enforced; model failure returns a degraded/template result without altering the numerical estimate.
- Red-team cases include planted future-data leakage, missing sources, contradictory rules, false precision and prompt injection in source text.
Deliverable: documented service, read-only tools, three-step playbook, trust-focused interface and handover pack.
11. Shared foundation and repository responsibilities
The original shared foundation is joint work, not an extra Track A-only simulator phase.
- Track A owns the shared core provenance/cut primitives and their contract tests: Cut, provenance labels, Figure and the canonical number guard interface.
- Both owners review the shared Segment, TrackModel and LapTrace fields before dependent work merges.
- Every shared file has one named implementation owner and a named reviewer from the other track. Record this in docs/OWNERSHIP.md.
- The gate/CI skeleton is shared; each track adds its own metrics. The shared rule schema and protocol changes require both owners' review, while each track retains ownership of its operational rule values for its distinct purpose.
- No task is complete because code exists. Close it only with passing tests, artifact hashes, a reproducible run ID where applicable and a concise report.
12. Evaluation discipline and global gates
- Synthetic fixtures are committed and deterministic. Unit tests never depend on live OpenF1 or a live model.
- Real snapshots are separately fetched, quality-checked, frozen and hashed. Do not overwrite a snapshot used by a published result.
- Every result records: source snapshot hash, source quality report, event/session/cut, rule bundle/version, split hash, track source/version, estimator version, configuration hash and publication version.
- All fitting uses calibrate; all final grading uses compare. check_disjoint runs at every fit and comparison; the gate requires overlap_free = 1.0.
- Data after the requested cut is invisible. A later row mutation test must leave earlier reconstructions and ex-ante answers byte-identical.
- Report uncertainty, missingness, exclusions, prior dominance and unsupported regimes beside headline estimates.
- No test can silently promote a model or modify the frozen split. Promotion requires a human decision recorded with the promoted version.
13. References and permitted use
Source	Track A use	Restriction / evidence rule
OpenF1	Primary source for timing, stints, pit, position, race control, weather and telemetry fields	Verify current field names/units at implementation time; cache, rate-limit and record snapshot provenance
FIA primary regulations and official statements	Date-aware regulatory constraints and golden-question answers	Cite the exact dated document, article/section and effective date; do not rely on model memory
TUMFTM racetrack-database	Static geometry source/cross-check where used	Pin the exact revision; retain LGPL notices; use only permitted geometry; never confuse static geometry with telemetry-derived geometry
f1-battery	Baseline threshold estimator	MIT; credit the exact source/version; do not assume it is ground truth
TUMFTM race-simulation	Conceptual reference only where relevant to race-event data interpretation	Read/design input only; do not copy implementation into Track A


14. Explicit non-goals
Track A does not:
- build or calibrate the LibreCorsa World;
- implement Track B's QSS solver, CasADi OCP, energy optimizer, race surrogate or strategy search;
- create a second transient vehicle/tyre/powertrain simulator;
- infer absolute battery state of charge as a measured quantity;
- tune its deployment estimator on Track B simulation outputs;
- expose raw OpenF1 access as Track B's integration interface;
- let an LLM manufacture numerical values or silently decide/promote a model;
- claim every 2026 session is identifiable or covered when source telemetry is incomplete.
15. Completion criteria
Track A is ready for Track B consumption when:
1. A frozen, quality-reported 2026 source snapshot and its manifest are reproducible.
2. Dated regulation lookup passes its golden questions and refuses unresolved cases.
3. Independent synthetic ground truth is generated and estimator recovery is measured.
4. Real LapTraces, track models and driving-state labels preserve uncertainty and cut semantics.
5. Calibration/comparison split and pre-registration are frozen; no overlap is possible without a hard failure.
6. The deployment estimator passes its pre-registered synthetic recovery and real positive/negative controls, or reports a bounded null/unsupported result honestly.
7. The versioned publication bundle passes schema, provenance, quality and reproducibility checks.
8. The Track A API, read-only tools and agent playbook pass their number-guard, cut-leakage and red-team gates.
9. Track B can consume the publication bundle and call through the frozen StrategyBackend protocol without importing Track A implementation code or raw provider clients.
10. A handover pack enables another person to reproduce one published estimate from the frozen snapshot.
If time runs short, cut in this order: pooled drag fitting, then L3 driving-state labels, then MCP. Always keep synthetic ground-truth recovery, at least one real positive control, the cut/leakage checks, the gate and the number guard.