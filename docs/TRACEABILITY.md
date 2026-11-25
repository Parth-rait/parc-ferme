# PLAN.md Traceability — Original Plan to Simulation-First Build

**Purpose:** Make the deviations explicit so existing work is preserved and telemetry ownership is not duplicated. Task numbers refer to the archived plan, [`archive/PLAN-2026-11-25.md`](archive/PLAN-2026-11-25.md), whose task interfaces and tests the W phases reuse.

## 1. High-level change

The old plan started with a telemetry/data pipeline and a lap-level strategy simulator, then added a vehicle/lap model later. The latest D13–D20 decision changes Part 1's centre of gravity: the full-physics LibreCorsa fork becomes the World, and the Python Lab consumes its exports for optimal driving and fast strategy search. The telemetry producer remains independent. Part 2 is the bridge between the two.

## 2. Task mapping

| Original PLAN item | New disposition | What changes |
|---|---|---|
| Tasks 1–4: foundation, provenance, store and cut | Retain / strengthen; shared core first built by Track A | Track A builds its scaffold, `Cut` and store first (its task A1); Track B adopts the shared pieces (provenance labels, `Cut`) at W0 instead of building them twice (D36), and adds the engine-neutral SimulationRun, immutable artifacts, schema hashes and multi-engine provenance. Keep cuts for all ex-ante decisions. |
| Task 5: synthetic race with known truth | Retain | Keep as independent test fixture for the reduced race model; add full-physics World exports as richer synthetic truth. |
| Task 6: real-race ingest | Outside Track B's PLAN | Track A's (its plan uses FastF1 caches); Track B reads the published bundle at W9. |
| Tasks 6a–6d: telemetry acquisition, synthetic telemetry, tracks, traces and split | Outside Parth's PLAN | These belong to the independently managed telemetry producer. Parth consumes published artifacts only. No duplicate fetch, reconstruction or estimator. |
| Task 7: eras and rule changes | Split responsibility | Simulation FIA rules and event config are owned by the simulation workstream and sourced directly from primary rules. Telemetry producer may publish its own era metadata. Shared rule schema is reviewed; no Task 7 dependency blocks Part 1. |
| Task 8: lap-time model | Retain, redefine input | Fit the reduced pace model on World-generated races first. Keep the identifiability/prior-influence logic. Later consume published real data through the bridge. |
| Task 9: pit loss, neutralisations and parameters | Retain, strengthen | World provides true pit loss and event state for synthetic truth. Lab fast model fits those values and uncertainty. Rule bundle does not wait for telemetry tasks. |
| Task 10: race engine | Retain as Lab race surrogate | World is the full-physics race executor; Task 10 becomes the fast reduced-order Monte Carlo evaluator. One run orchestration contract covers both. |
| Task 11: candidate strategies | Retain, correct legality | Inventory-aware candidate generation consumes actual tyre sets; World validates execution. |
| Task 12: decisions and verdicts | Retain | Evaluate strategy with paired World counterfactuals/regret and Lab uncertainty; preserve “too close to call”. |
| Task 13: validation and tuning | Retain, extend | Add held-out World seeds/circuits, ranking agreement and simulator-vs-real holdout later. |
| Task 14: model client | Retain | Agents may request runs and explain results; no agent directly calculates race/physics outcomes. |
| Tasks 15–18: agent tools, playbooks and API | Retain | Agent tools call the Run Orchestrator and engine-neutral API; add `run_world`, `run_lab`, `replay`, `compare`. |
| Tasks 19–20: cockpit/chat and charts | Retain | UI shows run fidelity, provenance, manifests, uncertainty and replay. |
| Task 21: primitive 3D scene | Replace | The World is the 3D simulation view. Do not create a second car/track simulation renderer. Decide cockpit integration at W8. |
| Task 22: evaluation | Retain / broaden | Add physics, numerical convergence, 22-car, World/Lab ranking and run reproducibility metrics. |
| Task 23: deployment/operations | Retain / stage | Local-first first; monitoring/queue/orchestration services added by measured requirement. |
| Phase 7–11 broader simulation work | Re-map to W0–W9 | Follow root `PLAN.md`; do not run old phase numbering in parallel. |

## 3. Contradictions removed

1. Old global caveat “ignores tyre temperature, damage and driver error” no longer applies to full-physics World output.
2. World and Lab are not alternative sources of transient car physics. World owns it; Lab uses reduced surfaces/responses.
3. `D06` inventory cannot be absent from strategy search while present in World race control. It is included in candidate generation.
4. Node 20 in the old web stack is EOL as of 2026. The React front end in `web/` moves to a supported LTS; whether it merges with the World's viewer is decided at W8 (D34).
5. Rule config is no longer dependent on Neeti's telemetry Task 7; the simulation rules bundle is independently maintained.
6. The ideal-driver tolerance and `WORLD_MODEL.md` completion now have explicit gates.
7. Every engine run, including an agent-started run, is recorded under one SimulationRun contract.

## 4. What is not being changed

- Neeti's Track A scope, backlog, code, estimation methods and milestones are not rewritten by this plan; its plan is `PLAN_TRACK_A.md` and its build prompt `BUILD_PROMPT_TRACK_A.md`.
- The existing mathematical model remains the reference for its reduced equations unless a reproducible counterexample proves an equation wrong.
- D01–D12 remain applicable where compatible. D23 changes D06's inventory handling for Track B's World and Lab only; Track A's baseline backend follows D06 as decided. D07 verdict logic remains for both.
- Part 1 still starts without real telemetry.
- Part 2 still uses disjoint calibration and comparison sets, with no tuning on the held-out comparison circuits.
