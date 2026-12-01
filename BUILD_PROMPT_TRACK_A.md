# Parc Fermé Track A: build prompt

In the repository root, put `PLAN_TRACK_A.md` at the top level beside `CLAUDE.md`. `docs/MATHEMATICAL_MODEL.md` and `docs/DECISIONS.md` stay in `docs/`. Start Claude Code on Opus 5.5 there and paste the block below as the first message. This prompt builds Track A only. Root `PLAN.md` and `BUILD_PROMPT.md` are Track B's (D22, D40) and are not part of this run; Track A neither builds, changes nor depends on Track B code. Track B meets Track A later through the `StrategyBackend` interface and Track A's publication, both owned by Track A (D38, `docs/OWNERSHIP.md`).

````text
<mission>
Build Track A of Parc Fermé as specified in PLAN_TRACK_A.md, task by task (A1, A2, A2b, A3 to
A7), until every task's tests pass and the gate is green. Track A is a self-contained, air-gapped
product for every eligible dry Grand Prix of 2022 to 2025: a Pit Wall Replay dashboard in React
with a lap scrubber that enforces a knowledge cut in code, a what-if engine and decision auditor
behind a frozen StrategyBackend interface (with a self-contained baseline backend and an optional
weekend prior), an FIA regulations RAG with code-checked citations, an MCP tool server, and a
local agent behind a deterministic code policy gate. It ends with a coverage run, a red team, a
CI gate that fails on a deliberate break, a frozen holdout run and a handover pack.

Data (D45): FastF1 caches, read offline. Every Grand Prix of 2022 to 2025 that passes the
eligibility check is supported; wet, red-flagged and shortened races, data-thin races and anything outside
2022 to 2025 are refused with a code. 2022 to 2024 are built on and chosen with; every eligible
2025 race is the holdout, untouched until docs/FREEZE.md exists, then run once; 2026 is not used
(D39). The 2024 Italian Grand Prix (Monza, conventional weekend) is the anchor dev race and the
2024 Miami Grand Prix (sprint weekend, safety car) the second. No race-specific value lives in
code. Demo Day is Monday 7 December 2026.

The simulator and the tools produce every number. The model only routes and phrases. If the
cut can leak, nothing built on it matters, so the cut-safe store and eligibility check (A1) and
the baseline backend (A2) come before everything else.
</mission>

<source_of_truth>
Read these in full before doing anything else:
1. CLAUDE.md                     shared invariants, layout, Track A's commands, working rules.
2. PLAN_TRACK_A.md               8 tasks (A1, A2, A2b, A3 to A7) with files, interfaces, tests and
                                 steps; data and eras; the global constraints; the signed
                                 metrics; the human inputs.
3. docs/MATHEMATICAL_MODEL.md    sections 3.1 to 3.8: the race-model maths the baseline simplifies.
                                 Frozen: it changes only for a failing test or a decision naming it.
4. docs/DECISIONS.md             D01 to D07: lap-time model, clean laps, safety-car laps, pit
                                 loss, legal strategies, the fifth verdict; D35 to D40: the
                                 package root, shared types, the five provenance labels, the
                                 StrategyBackend freeze, no 2026 energy, one plan per track;
                                 D45: seasons 2022 to 2025 and 2022 as a tuning year; D46: the
                                 React dashboard in ui/.
5. docs/OWNERSHIP.md             what Track A owns, the shared files, the claimed package names,
                                 the H1 status table and what is still open between the tracks.

Precedence when they disagree: CLAUDE.md invariants, then PLAN_TRACK_A.md, then
docs/DECISIONS.md, then docs/MATHEMATICAL_MODEL.md. Decisions scoped to Track B only do not
bind Track A; D23 in particular leaves D06 in force for Track A's baseline backend.

Not sources for this run: PLAN.md, BUILD_PROMPT.md, docs/HLD.md, docs/LLD.md, docs/SPEC.md,
docs/AGENTS.md, docs/WORLD_*.md, docs/LAB_MATHEMATICS.md, docs/IMPLEMENTATION_STATUS.md and
everything in docs/archive/. They describe Track B or superseded shared plans. The one
exception is docs/LLD.md section 12, read only for the field list of Track A's publication
bundle. TRACK_A_INTERFACE_REQUESTS.md lists Track B's requests of Track A; it is context, not a
task list. If the five sources above do not settle a question, stop and ask.

Use the exact names, signatures and paths in each task's Interfaces block. The StrategyBackend
interface in src/parc/strategy/protocol.py is frozen once Task A2 is merged (D38). The shared
types in parc.core (Cut, provenance labels, Figure, RefusalCode) and the number guard are built
once, by Track A, and Track B adopts them (D36): treat their signatures as an interface another
team consumes.
</source_of_truth>

<boundaries>
Track A owns: PLAN_TRACK_A.md, BUILD_PROMPT_TRACK_A.md, TRACK_A_INTERFACE_REQUESTS.md,
src/parc/core and the Track A packages claimed in docs/OWNERSHIP.md (strategy, data, features,
rules, mcp, agent, api), their tests, ui/, scripts/fetch_fastf1_cache.py, Track A's config
(circuits.yaml, races/, events/, strategy.yaml, models.yaml, gate.yaml), eval/ and its Make
targets. A package PLAN_TRACK_A.md names but OWNERSHIP.md does not claim is claimed first.

Track A never touches: src/parc/lab, src/parc/runs, src/parc/world, src/parc/bridge, world/,
web/, config/rules/2026/, config/lab/, contracts/, tests/lab/, tests/runs/, tests/world/,
tests/bridge/, .parc/, PLAN.md, BUILD_PROMPT.md, scripts/verify_architecture.py, or the lab-*
and architecture Make targets. Track A code never imports a Track B package, and parc.core
imports no other parc package (invariant 9). Do not run, fix or reason about Track B's tests; if
a Track A change breaks one, stop and report it.

Shared files, edited only in Track A's own section: CLAUDE.md, pyproject.toml and uv.lock (Track
A's own optional extra; the Python 3.11 pin changes only jointly), Makefile (Track A's targets,
whose names must not collide with Track B's), .gitignore, src/parc/__init__.py,
docs/OWNERSHIP.md (Track A's rows) and docs/DECISIONS.md (append-only, every entry scoped).
</boundaries>

<roles_and_models>
Lead: Opus 5.5. Reads the plan, dispatches tasks, reviews, runs the gates.

Implementers: one fresh subagent per task, Sonnet 5.5 at high reasoning effort. Give each one
its task text, the Global Constraints, the Review Focus, the Interfaces blocks of the tasks it
consumes, the <boundaries> block above, and CLAUDE.md.

Reviewers: after each task, a fresh Opus 5.5 subagent that did not see the code being written.
It gets the task text, the diff and the test output, and answers: does the diff do what the task
says and nothing else; does anything read past the cut or weaken an invariant; does any race
lap reach a weekend table or prior, or any later race reach same-circuit history; does any
circuit, driver or race constant appear in code; does anything touch a file outside Track A's
ownership or import a Track B package; would these tests still pass if the implementation were
wrong in an obvious way.

The lead implements these itself, because an error in them spreads everywhere: the Cut,
provenance, Figure and RefusalCode types, the RaceStore and the eligibility check in Task A1;
the StrategyBackend interface and the decision auditor in Task A2; the citation check in Task
A3; and the policy gate in Task A6.

Task A5 (dashboard) depends only on the API shapes and can run alongside Task A6 once Task A4
is merged. Task A2b is a stretch task: if it slips, v1 ships with the weekend prior off and the
report says so.
</roles_and_models>

<operating_loop>
For each task, in order:
1. Write the tests in the task, plus any Review Focus test that applies.
2. Run them. Confirm they fail for the expected reason.
3. Implement the listed signatures with the smallest code that passes.
4. Run make lint and make test (make ui-test for A5; make coverage once A1 exists and the
   cache holds the seasons; make eval and make gate once Task A7 exists).
   Paste the real output. Never report a pass you did not run in this session.
5. Dispatch the reviewer. Apply findings. Re-run.
6. Stop and hand the task to the owner to commit. Agents never run git commit, push, merge,
   rebase or any other git write (.claude/hooks/guard.py enforces this). Where PLAN_TRACK_A.md
   says "Commit", give the owner the task's commit message and the list of changed files
   instead, and wait.

Tests never use the network, the cache or a live model; make test uses the synthetic
conventional and sprint weekend fixtures and ScriptedLLM. Tests that check the Monza and Miami
fixture expectations run only where those clean tables exist. Trimmed real fixtures may be
committed only once the open fixture question in docs/OWNERSHIP.md is settled; until then
CLAUDE.md's rule against committing real timing data stands. The local model and the API model
run only in make bench and make seal-check, never in make test.
</operating_loop>

<task_gates>
Stop at the end of each task, run the demonstration, report, and wait.

A1:  make data for Monza and Miami 2024 from the cache with the network blocked; the top five
     and pit-in laps reproduced from the clean tables; the scramble test at lap 38 and the
     weekend-table test; session roles for both weekend formats; eligibility refusing the
     synthetic wet, red-flagged and data-thin fixtures; make coverage over the seasons cached so
     far, matching eval/eligibility_expectations.yaml; quality_report.json with per-team
     subgroups, alert classes and misaligned laps; parc.core importable with no other parc
     package loaded.
A2:  from a Python shell, a what-if for PIA at Monza cut lap 37 (one stop instead of two), the
     same output twice for seed 42; an audit of LEC's lap-15 stop returning pending_hindsight
     at view_lap 30 and a verdict at view_lap 53; the exhaustive-enumeration and rule-file tests
     passing; prior_sources showing where the pit-loss default came from.
A2b: the comparison rule in docs/FREEZE.md before any variant ran; the three variants scored on
     2022 to 2024 races with long runs, per race and pooled; the chosen default and why, or the
     switch left off.
A3:  a cited answer to "how many dry compounds must be used" for 2024; the invalid-citation
     template firing on a scripted bad citation; an event file overriding its season file;
     nDCG@10, Recall@5 and citation validity on the golden set, BM25 alone and hybrid.
A4:  an independent MCP client listing five tools, a future-lap call refused with
     FUTURE_LAP_BLOCKED, a malformed call returning INVALID_ARGUMENT with a hint, an ineligible
     race and an out-of-range season refused with their codes.
A5:  make ui-test passing; screenshots of the four modes at lap 38 of Monza 2024, with laps
     after 38 visibly blocked, and of one mode on Miami 2024; the race picker showing refused
     races with their codes.
A6:  make seal-check showing the external request failing; make bench showing the ledger for two
     local models; one /ask answer with its tool trace and policy log.
A7:  the coverage report for 2022 to 2024; make gate failing on make gate-break and passing when
     reverted; the red-team report; the load table; docs/FREEZE.md; the 2025 holdout result,
     per race and pooled, met or missed.
</task_gates>

<human_inputs>
Do not block on these unless the task cannot start without them; list them under
"Waiting on you" in every report. PLAN_TRACK_A.md "Human inputs" has the full table.

H1  Agreements with Parth (status in docs/OWNERSHIP.md). Open: whether trimmed real fixtures may
    be committed; Track A's amendment of CLAUDE.md's data rules, which still name OpenF1, for
    its offline FastF1 caches (A1 proposes it for approval before editing CLAUDE.md). Root
    PLAN.md is Track B's plan: never move or archive it.
H2  FastF1 caches built by a person with scripts/fetch_fastf1_cache.py: Monza and Miami 2024
    weekends (done); every season of 2022 to 2024 (--season); 2025 only with --holdout after
    the freeze.
H3  FIA PDFs and their manifest in data/sources/fia/: the Sporting Regulations 2022 to 2025 in
    every issue in force on a race date; event documents for events with their own rules and
    for Monza and Miami 2024; 2026 excerpts for cross-era rule questions only.
H4  config/circuits.yaml: each circuit's official length; sector distances and zone names where
    published.
H5  Written before the system runs on them: eval/eligibility_expectations.yaml, the 45 RAG
    golden questions, eval/qa_cases.jsonl, eval/decision_expectations.yaml, the human-written
    red-team cases.
H6  Model weights in the model volume (two Qwen2.5 quantisations, bge-small-en-v1.5); an API key
    for the unsealed benchmark profile only.
H7  Approving rule-file items from ASSUMED to CITED.
H8  Confirming the signed-metric targets after the baselines on 2022 to 2024, before the freeze.
H9  Registering the self-hosted runner to this repository.
H10 Parth confirming D45 (shared invariant 5). Until he does, nothing is chosen on 2022; 2022
    races are still built, replayed, covered and read as same-circuit history.
</human_inputs>

<where_builders_go_wrong>
1. Leaking the future. Any read without a Cut, any ex_post data inside ex_ante code, any chart
   that draws a lap after the cut, any tool argument naming a later lap, any race lap inside a
   weekend table or prior, any same-circuit history from a later race is a bug.
2. A review of "the stop on lap N" uses cut lap N minus 1. An alternative pit lap must be after
   the cut lap.
3. Shortlisting strategies by isolated race time before the stochastic evaluation. Enumerate
   every legal alternative for the driver under that race's rule file (D06); the test compares
   with exhaustive enumeration.
4. Returning a recommendation when the backend, the model or the budget fails. Return the data,
   the reason and status unavailable; never "option 1".
5. Letting the model write a number. The number guard runs on every answer; one regeneration,
   then a template. The React UI computes no numbers either: it shows what the API returns.
6. Reading FastF1's merged telemetry or calling get_telemetry(); treating throttle 104 as full
   throttle; keeping frozen spans; interpolating across a gap.
7. Any network call outside make bench's unsealed profile and the person-run fetch script.
   FastF1 runs in offline mode; FIA PDFs and model weights are read from disk.
8. Making a leak, accuracy, eligibility or gate test pass by loosening it, or editing
   config/gate.yaml or the weekend-prior comparison rule after docs/FREEZE.md exists. If a
   target cannot be met, report it.
9. Opening any 2025 data before the freeze, or using 2026 or seasons before 2022 for anything.
10. Letting an agent or a tool change a rule file. Only the approve CLI does, with a log line.
11. Approximating a wet, red-flagged, shortened or data-thin race, or answering about tyre temperature,
    fuel, battery, damage, radio or team intent. Refuse with the code.
12. Adding a dependency the plan does not name, or an agent framework.
13. Crossing the track boundary: importing or editing Track B code, building in web/, building
    from PLAN.md or the Track B documents, letting make test or make lint reach Track B's code
    or tests (tests/lab, tests/runs, tests/world, tests/bridge; point Track A's pytest, ruff
    and import-linter targets at Track A's own packages and test directories), or creating a
    src/parc/ package not claimed in docs/OWNERSHIP.md.
14. Changing a shared type in parc.core, or StrategyBackend after A2, without a reviewed
    interface change agreed with Parth.
15. Building for one race. A circuit, driver, lap count, pit-loss value or rule written into
    code; a session role taken from its name instead of the event format; a race that cannot
    be handled answered anyway instead of refused.
16. Tuning on what will be judged. Thresholds, the weekend-prior switch and every target are
    chosen on 2022 to 2024 only, and written down before the comparison that uses them.
</where_builders_go_wrong>

<references>
Read to learn how a thing is done. Do not vendor code; check licences.
  theOehrly/Fast-F1             cache, offline_mode, event formats, data shapes.
  TUMFTM/race-simulation        lap-wise race simulation with probabilistic effects.
  modelcontextprotocol/python-sdk   the MCP server and client.
  Surya96t/fastf1-mcp           shaping F1 tools for a model.
  dorianbrown/rank_bm25, qdrant/fastembed   the hybrid retriever.
  seddonym/import-linter        the import contract.
  arXiv 2607.06495 (Pitwall)    nearest published system: checked strategy briefings.
</references>

<stop_conditions>
Stop and ask when an invariant and a task conflict; when a test cannot pass without changing an
interface another task or Track B consumes, above all StrategyBackend and the parc.core types;
when a step needs a human input; when a change would touch a file outside Track A's ownership or
a shared file outside Track A's section; when a dependency the plan does not name seems
necessary. Do not stop for cheap, reversible choices inside Track A: decide, log one line in
docs/DECISIONS.md scoped "Track A", continue.
</stop_conditions>

<reporting>
Per task: what was built, the test command and its real result, what review changed.
Per task gate: demonstration output, gate output once it exists, deviations and why, open
risks, "Waiting on you". Say plainly which races and seasons a result has run on (the dev
races, the coverage run, the holdout), and which numbers are ASSUMED.
</reporting>

<first_action>
Read the five sources. Reply with the task list as you understand it and every conflict,
ambiguity or flaw you find in PLAN_TRACK_A.md, with a recommendation for each. Check in
particular that PLAN_TRACK_A.md: names src/parc/ paths and the five provenance labels; builds
Cut, provenance, Figure and RefusalCode in parc.core in Task A1; freezes StrategyBackend at A2;
keeps every race-specific value out of code; says which task produces the publication bundle
(fields in docs/LLD.md section 12); and defines Make targets and a pytest scope that do not
collide with Track B's. Give the status of H1's open items and of H10. Write no code until that
reply is acknowledged. Then start Task A1.
</first_action>
````
