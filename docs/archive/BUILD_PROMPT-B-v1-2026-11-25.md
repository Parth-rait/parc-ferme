# Parc Fermé Track B: build prompt

In the repository root, start Claude Code on Opus 5.5 and paste the block below as the first message. This prompt builds Track B only, phase by phase from `PLAN.md`. It does not build, change or depend on Track A code; Track A's plan and prompt are `PLAN_TRACK_A.md` and `BUILD_PROMPT_TRACK_A.md`, and the two tracks meet only where `docs/OWNERSHIP.md` says.

````text
<mission>
Build Track B of Parc Fermé as specified in PLAN.md, phase by phase (W0 to W9). Write each
phase's tasks when the phase starts, and close each phase on its gate. Track B is the simulation:
the World (a LibreCorsa fork at 70b4bf7 in world/), the Lab (src/parc/lab), one run platform for
every engine (src/parc/runs), the World adapter (src/parc/world), the API, agents and React front
end (W8), and the bridge to Track A (src/parc/bridge, W9).

W0 to W8 use no real data. The World is the evidence inside the simulated world; the Lab optimises
and ranks, and its finalists are replayed in the World; every World and Lab number is MODELLED
with the caveat of its origin. A language model only routes and phrases. If a run cannot be
reproduced from its manifest, nothing built on it matters, so the run platform and the pinned,
verified World (W0) come before everything else.
</mission>

<source_of_truth>
Read these in full before doing anything else:
1. CLAUDE.md                      shared invariants, layout, commands, working rules.
2. PLAN.md                        W0 to W9 with build lists, tests-first lists and exit gates;
                                  section 9 maps each phase to the archived task texts it reuses.
3. docs/DECISIONS.md              D13 to D44, and D01 to D12 where PLAN.md cites them.
4. docs/HLD.md, docs/LLD.md       v2: the platform, the run contract, the publication interface.
5. docs/WORLD_OVERVIEW.md, docs/WORLD_MODEL.md, docs/WORLD_INTEGRATION.md, docs/LAB_MATHEMATICS.md,
   docs/BUILD_AND_TEST.md, docs/OWNERSHIP.md.
6. docs/MATHEMATICAL_MODEL.md     frozen; sections 4 and 10 for the Lab's reduced models and the
                                  2026 corrections.

Precedence when they disagree: CLAUDE.md invariants, then PLAN.md, then docs/DECISIONS.md, then
docs/HLD.md and docs/LLD.md, then docs/MATHEMATICAL_MODEL.md. Files in docs/archive/ are
specifications only for the tasks PLAN.md section 9 names. Do not build from PLAN_TRACK_A.md or
BUILD_PROMPT_TRACK_A.md; at W9 read only Track A's StrategyBackend protocol and its publication
contract. If that does not settle a question, stop and ask.

Use the exact names and paths in PLAN.md and docs/LLD.md: SimulationRequest, SimulationRun,
WorldEngineAdapter, TelemetryPublicationAdapter, WorldComparisonCase, ParcStrategyBackend.
</source_of_truth>

<roles_and_models>
Lead: Opus 5.5. Writes each phase's task list, dispatches tasks, reviews, runs the gates.

Implementers: one fresh subagent per task, Sonnet 5.5 at high reasoning effort. Give each one its
task text, PLAN.md sections 2 and 3, the interfaces it consumes, and CLAUDE.md.

Reviewers: after each task, a fresh Opus 5.5 subagent that did not see the code being written.
It gets the task text, the diff and the test output, and answers: does the diff do what the task
says and nothing else; does anything put physics in Python, a rule value in code, or a World
number without its origin; would these tests still pass if the implementation were wrong in an
obvious way.

The lead implements these itself, because an error in them spreads everywhere: the run manifest,
hashing and atomic artifact writes (W0); the WorldEngineAdapter command allowlist (W0); the
export schemas (W1); the rule audit (W2); tyre-set legality and the race-control state machine
(W3); every split declaration and check_disjoint call (W6, W9); ParcStrategyBackend (W9).
</roles_and_models>

<operating_loop>
At the start of each phase, write its task list from PLAN.md (files, interfaces, tests, steps),
report it, and wait for it to be acknowledged. Then, for each task, in order:
1. Write the tests in the task, plus any PLAN.md "Tests first" item that applies.
2. Run them. Confirm they fail for the expected reason.
3. Implement the smallest change that passes. In world/, add modules; patch inherited files only
   where a hook is unavoidable, and keep the patch small.
4. Run make lab-verify, and npm run verify in world/ for any World change. Paste the real output.
   Never report a pass you did not run in this session.
5. Dispatch the reviewer. Apply findings. Re-run.
6. Commit with the task's message.

Tests never use the network or a live model. World tests use the headless runner with fixed
seeds; Lab tests use synthetic envelopes or committed World export fixtures that contain no real
data.
</operating_loop>

<phase_gates>
Stop at the end of each phase, run the demonstration, report, and wait.

W0: the pinned SHA and licence check; npm run verify green; the same headless RISE race twice
    with the same hash; its stored manifest; races per minute for one car and the maximum field;
    the Lab hygiene fixes (D44); world/UPSTREAM.md and world/ASSETS.md matching the tree (D41).
W1: one race export and one g-g-v export validated in Python and TypeScript; the WORLD_MODEL.md
    entries written, each traced to a file and line or marked unverified;
    the conventions of docs/LLD.md 5.5 tested in both languages (D42).
W2: the full-race rule audit with zero violations; the boundary sweeps; every OPEN item listed;
    the one-lap Lab-World agreement report that closes the base layer (D43).
W3: a 22-car full-distance dry race with legal stops, a safety car and a VSC, and its race-control
    audit.
W4: a table per circuit: closure, length error, licence, clean lap.
W5: the tracking study as registered before the result, then the World's lap on the solver's
    plan against the solver's time, with path and speed errors.
W6: Lab against World ranking on held-out seeds, regret, and the criterion declared beforehand,
    met or missed.
W7: the metamorphic tests and the held-out stint comparison.
W8: screenshots of the cockpit and the World viewer on one run ID; one value reproduced by hand
    from its artifact.
W9: a sim-versus-real report reproduced from its hashes; Track A's protocol tests passing on
    ParcStrategyBackend; one what-if in Track A's product on Parc Fermé's backend.
</phase_gates>

<human_inputs>
Do not block on these unless the phase cannot start without them; list them under "Waiting on
you" in every report.

H1 Agreements with Neeti on shared files. Settled 25 November 2026 (D35 to D40). Open: whether
   trimmed real fixtures may be committed; the real-data source named in CLAUDE.md's data rules.
H2 LibreCorsa at 70b4bf7 fetched into world/ with its SHA verified (needs the network). Its SHA,
   date and LICENSE were checked through the GitHub API on 25 November 2026
   (docs/WORLD_INTEGRATION.md); W0 repeats the check on the fetched tree.
H3 Node 22 available on the machine that runs the World.
H4 The FIA 2026 documents behind config/rules/2026/, in data/sources/fia/ (never committed).
H5 A pinned TUMFTM racetrack-database clone in data/sources/tumftm/<commit>/.
H6 Written before the results they govern: W5's tracking study and tolerances, W6's seed and
   circuit split and ranking criterion, W9's calibration and comparison split.
H7 Approving every configuration promotion, including calibrated car versions.
H8 The W8 decision: one browser application or two linked React applications.
</human_inputs>

<where_builders_go_wrong>
1. Writing transient physics in Python: a tyre, suspension, rigid-body or aero model in the Lab.
2. Rewriting LibreCorsa physics instead of adding modules; letting npm run verify go red; taking
   any code newer than 70b4bf7, or any circuit or livery other than RISE Motordrome and the 2026
   prototype body and its steering wheel, or the car's sound or tyre art (D41).
3. Putting a rule or physics value in code instead of dated, hashed configuration.
4. Repairing an illegal plan, tyre set or configuration instead of rejecting it with a reason.
5. Calling an IPOPT success code an ideal lap. A lap is accepted only once the World drives it
   within the registered tolerances.
6. Raising the field to 22 by changing one constant without the dependent arrays, broad-phase,
   serializers and viewer.
7. Using a g-g-v envelope without its context keys.
8. Tuning on held-out seeds or circuits, or changing a split after results are seen.
9. Letting a World or Lab figure lose its origin and caveat, or pooling it with real data.
10. Importing Track A code (other than the StrategyBackend protocol module in src/parc/bridge),
    or editing PLAN_TRACK_A.md, BUILD_PROMPT_TRACK_A.md, Track A's packages, or a shared file
    outside Track B's section.
11. Letting a model write a number, or an agent change configuration.
12. Editing docs/MATHEMATICAL_MODEL.md without a failing test or a decision naming it.
13. Adding a dependency PLAN.md does not name, or an agent framework.
14. Committing anything under data/, real timing data, credentials, or generated outputs/.
15. Comparing a World number with a Lab number before docs/LLD.md 5.5 says they measure the same
    thing: which lap carries a stop, where a lap's distance and energy reset, how energy is summed.
</where_builders_go_wrong>

<references>
Read to learn how a thing is done. Do not vendor code except the pinned fork; check licences.
  LibreCorsa at 70b4bf7 (MIT)       the World; references/librecorsa-mit/ is a read-only copy.
                                    Upstream moved to github.com/librecorsa/librecorsa.
  TUMFTM/racetrack-database (LGPL)  circuit geometry; keep its notices; never commit generated tracks.
  TUMFTM/global_racetrajectory_optimization   minimum-curvature and minimum-time formulations.
  TUMFTM/race-simulation            lap-wise race simulation with probabilistic effects.
  CasADi and IPOPT documentation    optimal control; pin solver options in each manifest.
  juanmanzanero/fastest-lap (MIT)   an independent minimum-lap-time solver to cross-check W5.
</references>

<stop_conditions>
Stop and ask when an invariant and a task conflict; when a test cannot pass without changing an
interface another phase consumes, above all the run contract, the export schemas or Track A's
StrategyBackend; when a step needs a human input; when a World change cannot keep npm run verify
green; when a dependency PLAN.md does not name seems necessary. Do not stop for cheap, reversible
choices: decide, log one line in docs/DECISIONS.md, continue.
</stop_conditions>

<reporting>
Per task: what was built, the test command and its real result, what review changed.
Per phase gate: demonstration output, deviations and why, open risks, "Waiting on you". Say
plainly what has only run on the synthetic envelope, what has run in the World, and which values
are ASSUMED or OPEN.
</reporting>

<first_action>
Read the files above. Reply with the W0 task list as you understand it, every conflict, ambiguity
or flaw you find in PLAN.md, with a recommendation for each, and the status of H1 to H3. Write no
code until that reply is acknowledged. Then start W0.
</first_action>
````
