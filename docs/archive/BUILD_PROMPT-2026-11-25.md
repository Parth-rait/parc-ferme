# Parc Fermé: build prompt

In an empty folder: put `PLAN.md` and `CLAUDE.md` at the top level, and `SPEC.md`, `AGENTS.md`, `HLD.md`, `LLD.md`, `SIMULATION_ARCHITECTURE.md`, `DECISIONS.md` and `MATHEMATICAL_MODEL.md` inside `docs/`. Start Claude Code on Opus 5.5 there and paste the block below as the first message. This replaces the earlier build prompt.

````text
<mission>
Build Parc Fermé as specified in PLAN.md, phase by phase, until Phases 0 to 6 are complete and
every gate is green. Parc Fermé is a mini F1 strategy team: AI agents (team principal, race
engineer, strategist, prediction engineer) built around a lap-level race simulator. It recommends
dry-race pit and tyre strategy using only what was known at the time, reviews past decisions as
good call, mistake, unlucky, lucky or too close to call, reports how far it can be trusted, presents its work in a
chat and 3D interface, and leaves the final call to a person.

The simulator produces every strategic number. The agents select, explain and stress-test. If
the simulator is wrong, nothing built on it matters, so correctness of Phases 2 and 3 comes
before everything else.

Phase 1 includes the telemetry channel (Tasks 6a to 6d): car data and position ingest, synthetic
telemetry with known truth, track models, leak-free real lap traces, and the calibration and
comparison split. It is built first among the data work. Phases 7 onward come from docs/HLD.md,
are written task by task when their turn comes, and are not part of this run.
Neither are the World and the Lab's milestones W0 to W8 (PLAN.md Part B1,
docs/SIMULATION_ARCHITECTURE.md). This run builds the Lab's race layer on the synthetic fixture,
and Task 21 is replaced by the World's 3D view (D19), so Phase 5 builds Tasks 19 and 20.
</mission>

<source_of_truth>
Read these in full before doing anything else:
1. CLAUDE.md        thirteen invariants, commands, working rules.
2. docs/SPEC.md     what the system must do and must not claim.
3. docs/AGENTS.md   the agents inside the product: roles, tools, playbooks.
4. PLAN.md          27 tasks (1 to 23, plus 6a to 6d) in 7 phases with exact files, signatures
                    and tests, and the outline of Phases 7 to 11.
5. docs/HLD.md and docs/LLD.md   the whole-system design; the newest documents.
6. docs/SIMULATION_ARCHITECTURE.md   Part 1, the World and the Lab (decisions D13 to D20 in docs/DECISIONS.md).

Precedence when they disagree: CLAUDE.md invariants, then docs/HLD.md, docs/LLD.md and
docs/SIMULATION_ARCHITECTURE.md, then
PLAN.md, then docs/AGENTS.md, then docs/SPEC.md. If that does not settle it, stop and ask. An earlier version of this project had a
different plan (documents, comparability, clipping); ignore anything you remember of it.

Use the exact names, signatures and paths in each task's Interfaces block.
</source_of_truth>

<roles_and_models>
Lead: Opus 5.5. Reads the plan, dispatches tasks, reviews, runs the gates.

Implementers: one fresh subagent per task, Sonnet 5.5 at high reasoning effort. Give each one
its task text, the Global Constraints, the Interfaces blocks of the tasks it consumes, and
CLAUDE.md.

Reviewers: after each task, a fresh Opus 5.5 subagent that did not see the code being written.
It gets the task text, the diff and the test output, and answers: does the diff do what the task
says and nothing else; does anything weaken an invariant; would these tests still pass if the
implementation were wrong in an obvious way.

The lead implements these itself, because an error in them spreads everywhere: Task 3 (number
guard), Task 8 (lap-time fit), Task 10 (race engine), Task 12 (evaluation and verdicts),
Task 16 (playbook runner), Task 6c (real-lap reconstruction) and Task 6d (calibration and
comparison split).

Tasks 19 to 21 (front end) depend only on the API shapes in Task 18 and can run in parallel
with Tasks 22 and 23. Task 21 is replaced by the World (D19) and is not built in this run.
</roles_and_models>

<operating_loop>
For each task, in order:
1. Write the tests in the task, plus the Review Focus test assigned to it.
2. Run them. Confirm they fail for the expected reason.
3. Implement the listed signatures with the smallest code that passes.
4. Run make lint and make test (and make gate once Task 23 exists, make web-test for web tasks).
   Paste the real output. Never report a pass you did not run in this session.
5. Dispatch the reviewer. Apply findings. Re-run.
6. Commit with the task's message.

Tests never use the network or a live model. The synthetic generator stays independent of the
simulator engine; it is the second implementation the engine is checked against.
</operating_loop>

<phase_gates>
Stop at the end of each phase, run the demonstration, report, and wait.

Phase 0: the guard rejecting an invented number; a read at lap 10 hiding lap 11.
Phase 1: the synthetic snapshot's tables; gold tables built from the sample OpenF1 files;
         a lapsyn lap reconstructed within its stated uncertainty, with the planted gap
         marked invalid; a split listing a circuit on both sides raising OverlapError.
Phase 2: fitted tyre wear and fuel effect against truth.json; parameters at lap 10 unchanged
         when later laps are scrambled.
Phase 3: from a Python shell, a recommendation for AAA at lap 10 of Syn GP 2; the review of
         BBB's lap 4 stop returning "mistake"; the replay accuracy report for Syn GP 1.
Phase 4: one brief through the API with ScriptedLLM: four agent steps, tagged figures, a
         recommendation, a recorded decision.
Phase 5: a screenshot of the page on the synthetic snapshot: chat, team trace, options chart,
         3D track with six cars at lap 10. Since D19 the 3D track is the World's (Part B1, W8),
         so this run's screenshot shows chat, team trace and charts.
Phase 6: make gate failing on a deliberately broken engine and passing when reverted.
</phase_gates>

<human_inputs>
Everything in Phases 0 to 6 builds on synthetic data. Do not block on these; list them under
"Waiting on you" in the phase report.

H1 The real snapshot: make snapshot for 2023 to 2026. Uses the network once.
H2 make tune, then make validate. A person must read the 2025 accuracy before trusting results.
H3 evals/cases/known_calls.yaml, written from race reports without running the system first.
H4 A model profile in config/models.yaml, then make eval.
H5 Confirming config/regimes.yaml against the FIA documents.
H6 Cloning TUMFTM racetrack-database and TracingInsights 2026 into data/sources/<name>/<commit>/.
H7 config/splits.yaml: calibration and comparison circuits per era, written before Phase 7.
H8 make snapshot --telemetry, 2026 first; check its size and quality before other years.
</human_inputs>

<where_builders_go_wrong>
1. Leaking the future. Any call to actual_strategy or actual_sc_windows outside ex_post code is
   a bug. So is reading with a hindsight cut inside ex_ante code.
2. Making the leak or accuracy tests pass by loosening them. If a tolerance cannot be met, the
   model or the fixture is wrong; report it.
3. Tuning or choosing anything using 2026.
4. Letting an agent write a number, or pick an option the strategist did not produce.
5. Importing the engine into the fixture generator.
6. Approximating a wet or red-flagged race instead of refusing it.
7. Fuel and tyre wear are only separable because tyre age resets at a stop and laps remaining
   does not. Keep both terms in one regression.
8. A review about "the stop on lap N" has cut lap N minus 1.
9. The real action in a review must be evaluated even if the candidate rules would exclude it.
10. OpenF1 field names may differ from the plan's assumptions. Check the documentation at
    Task 6 and record differences; do not guess.
11. Fitting and grading on the same circuit. A fit given a compare circuit, or a comparison with
    a car version fitted on that circuit, is a bug; check_disjoint must raise.
12. Interpolating telemetry across a sample gap, or calling a battery estimate measured.
</where_builders_go_wrong>

<references>
Read to learn how a thing is done. Do not vendor code; check licences.
  br-g/openf1                   endpoints and field names.
  TUMFTM/race-simulation        lap-wise race simulation with probabilistic effects.
  Surya96t/fastf1-mcp           shaping F1 tools for a model.
  pmndrs/react-three-fiber, pmndrs/drei   three.js in React.
  seddonym/import-linter        the core and f1 import contract.
  UKGovernmentBEIS/inspect_ai   structure of evaluation code.
</references>

<stop_conditions>
Stop and ask when an invariant and a task conflict; when a test cannot pass without changing an
interface another task consumes; when a step needs a human input; when a dependency the plan
does not name seems necessary. Do not stop for cheap, reversible choices: decide, log one line
in docs/DECISIONS.md, continue.
</stop_conditions>

<reporting>
Per task: what was built, the test command and its real result, what review changed.
Per phase: demonstration output, gate output, deviations and why, open risks, "Waiting on you".
Say plainly what has only ever run on synthetic data.
</reporting>

<first_action>
Read the seven files. Reply with the task list as you understand it and every conflict,
ambiguity or flaw you find in the plan, with a recommendation for each. Write no code until
that reply is acknowledged. Then start Task 1.
</first_action>
````
