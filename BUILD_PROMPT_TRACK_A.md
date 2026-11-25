# Parc Fermé Track A: build prompt

In the repository root, put `PLAN_TRACK_A.md` at the top level beside `CLAUDE.md`. `docs/MATHEMATICAL_MODEL.md` and `docs/DECISIONS.md` stay in `docs/`. Start Claude Code on Opus 5.5 there and paste the block below as the first message. This prompt builds Track A only. It does not build, change or depend on Track B code; Track B plugs in later through the `StrategyBackend` interface.

````text
<mission>
Build Track A of Parc Fermé as specified in PLAN_TRACK_A.md, task by task (A1 to A7), until
every task's tests pass and the gate is green. Track A is a self-contained, air-gapped product:
a Pit Wall Replay dashboard with a lap scrubber that enforces a knowledge cut in code, a
what-if engine and decision auditor behind a frozen StrategyBackend interface (with a
self-contained baseline backend), an FIA regulations RAG with code-checked citations, an MCP
tool server, and a local agent behind a deterministic code policy gate. It ends with a red team,
a CI gate that fails on a deliberate break, a frozen holdout run and a handover pack.

Data: the 2024 Italian Grand Prix (Monza) is the anchor dev race; the 2024 Miami Grand Prix is
the safety-car dev race; the 2025 Bahrain Grand Prix is the holdout, untouched until the freeze;
2026 is not used. Demo Day is Monday 7 December 2026.

The simulator and the tools produce every number. The model only routes and phrases. If the
cut can leak, nothing built on it matters, so the cut-safe store (A1) and the baseline backend
(A2) come before everything else.
</mission>

<source_of_truth>
Read these in full before doing anything else:
1. CLAUDE.md                     invariants, commands, working rules.
2. PLAN_TRACK_A.md               7 tasks (A1 to A7) with files, interfaces, tests and steps; the
                                 global constraints; the signed metrics; the human inputs.
3. docs/MATHEMATICAL_MODEL.md    sections 3.1 to 3.8: the race-model maths the baseline simplifies.
4. docs/DECISIONS.md             D01 to D07: lap-time model, clean laps, safety-car laps, pit
                                 loss, legal strategies, the fifth verdict.

Precedence when they disagree: CLAUDE.md invariants, then PLAN_TRACK_A.md, then
docs/DECISIONS.md, then docs/MATHEMATICAL_MODEL.md. Two CLAUDE.md amendments are pending
(package root src/parc/; the labels CITED and ASSUMED). Apply them only after H1 is confirmed;
until then, stop before Task A1 changes shared files. The shared PLAN.md, docs/HLD.md,
docs/LLD.md, docs/SPEC.md and docs/AGENTS.md describe the whole project, including Track B;
do not build from them in this run. If that does not settle a question, stop and ask.

Use the exact names, signatures and paths in each task's Interfaces block. The StrategyBackend
interface in src/parc/strategy/protocol.py is frozen once Task A2 is merged.
</source_of_truth>

<roles_and_models>
Lead: Opus 5.5. Reads the plan, dispatches tasks, reviews, runs the gates.

Implementers: one fresh subagent per task, Sonnet 5.5 at high reasoning effort. Give each one
its task text, the Global Constraints, the Review Focus, the Interfaces blocks of the tasks it
consumes, and CLAUDE.md.

Reviewers: after each task, a fresh Opus 5.5 subagent that did not see the code being written.
It gets the task text, the diff and the test output, and answers: does the diff do what the task
says and nothing else; does anything read past the cut or weaken an invariant; would these tests
still pass if the implementation were wrong in an obvious way.

The lead implements these itself, because an error in them spreads everywhere: the Cut and
RaceStore in Task A1, the StrategyBackend interface and the decision auditor in Task A2, the
citation check in Task A3, and the policy gate in Task A6.

Task A5 (dashboard) depends only on the API shapes and can run alongside Task A6 once Task A4
is merged.
</roles_and_models>

<operating_loop>
For each task, in order:
1. Write the tests in the task, plus any Review Focus test that applies.
2. Run them. Confirm they fail for the expected reason.
3. Implement the listed signatures with the smallest code that passes.
4. Run make lint and make test (and make eval and make gate once Task A7 exists).
   Paste the real output. Never report a pass you did not run in this session.
5. Dispatch the reviewer. Apply findings. Re-run.
6. Commit with the task's message.

Tests never use the network or a live model; they use small fixtures from the Monza 2024 cache
(or synthetic slices if H1 rules them out) and ScriptedLLM. The local model and the API model
run only in make bench and make seal-check, never in make test.
</operating_loop>

<task_gates>
Stop at the end of each task, run the demonstration, report, and wait.

A1: make data from the Monza 2024 cache with the network blocked; the top five and pit-in laps
    reproduced from the clean tables; the scramble test at lap 38; quality_report.json with
    per-team subgroups and alert classes.
A2: from a Python shell, a what-if for PIA at cut lap 37 (one stop instead of two), the same
    output twice for seed 42; an audit of LEC's lap-15 stop returning pending_hindsight at
    view_lap 30 and a verdict at view_lap 53; the exhaustive-enumeration test passing.
A3: a cited answer to "how many dry compounds must be used" for 2024; the invalid-citation
    template firing on a scripted bad citation; nDCG@10, Recall@5 and citation validity on the
    golden set, BM25 alone and hybrid.
A4: an independent MCP client listing five tools, a future-lap call refused with
    FUTURE_LAP_BLOCKED, a malformed call returning INVALID_ARGUMENT with a hint.
A5: screenshots of the four modes at lap 38 of Monza, with laps after 38 visibly blocked.
A6: make seal-check showing the external request failing; make bench showing the ledger for two
    local models; one /ask answer with its tool trace and policy log.
A7: make gate failing on make gate-break and passing when reverted; the red-team report; the
    load table; docs/FREEZE.md; the holdout result, met or missed.
</task_gates>

<human_inputs>
Do not block on these unless the task cannot start without them; list them under
"Waiting on you" in every report.

H1 Agreements with Parth before Task A1 changes shared files: package root src/parc/; archiving
   the shared PLAN.md into docs/archive/; adding CITED and ASSUMED to CLAUDE.md invariant 1;
   freezing StrategyBackend; 2026 energy out of Track A v1; whether trimmed Monza fixtures may
   be committed.
H2 FastF1 caches loaded once by a person: Monza 2024 (present), Miami 2024, Bahrain 2025
   (unopened until the freeze).
H3 FIA PDFs and their manifest in data/sources/fia/: the 2024 Sporting Regulations issues in
   force for Miami and Monza, the two event documents, 2026 excerpts.
H4 config/zones/monza.yaml: the 7 zones and the sector distances, from the FIA circuit map.
H5 Written before the system runs on them: the 45 RAG golden questions, eval/qa_cases.jsonl,
   eval/decision_expectations.yaml, the human-written red-team cases.
H6 Model weights in the model volume (two Qwen2.5 quantisations, bge-small-en-v1.5); an API key
   for the unsealed benchmark profile only.
H7 Approving rule-file items from ASSUMED to CITED.
H8 Confirming the signed-metric targets after the baselines, before the freeze.
H9 Registering the self-hosted runner to this repository.
</human_inputs>

<where_builders_go_wrong>
1. Leaking the future. Any read without a Cut, any ex_post data inside ex_ante code, any chart
   that draws a lap after the cut, any tool argument naming a later lap is a bug.
2. A review of "the stop on lap N" uses cut lap N minus 1. An alternative pit lap must be after
   the cut lap.
3. Shortlisting strategies by isolated race time before the stochastic evaluation. Enumerate
   every legal alternative for the driver; the test compares with exhaustive enumeration.
4. Returning a recommendation when the backend, the model or the budget fails. Return the data,
   the reason and status unavailable; never "option 1".
5. Letting the model write a number. The number guard runs on every answer; one regeneration,
   then a template.
6. Reading FastF1's merged telemetry or calling get_telemetry(); treating throttle 104 as full
   throttle; keeping frozen spans; interpolating across a gap.
7. Any network call outside make bench's unsealed profile. FastF1 runs in offline mode; FIA PDFs
   and model weights are read from disk.
8. Making a leak, accuracy or gate test pass by loosening it, or editing config/gate.yaml after
   docs/FREEZE.md exists. If a target cannot be met, report it.
9. Opening the 2025 Bahrain cache before the freeze, or using 2026 for anything.
10. Letting an agent or a tool change a rule file. Only the approve CLI does, with a log line.
11. Approximating a wet or red-flagged race, or answering about tyre temperature, fuel, battery,
    damage, radio or team intent. Refuse with the code.
12. Adding a dependency the plan does not name, or an agent framework.
</where_builders_go_wrong>

<references>
Read to learn how a thing is done. Do not vendor code; check licences.
  theOehrly/Fast-F1             cache, offline_mode, data shapes.
  TUMFTM/race-simulation        lap-wise race simulation with probabilistic effects.
  modelcontextprotocol/python-sdk   the MCP server and client.
  Surya96t/fastf1-mcp           shaping F1 tools for a model.
  dorianbrown/rank_bm25, qdrant/fastembed   the hybrid retriever.
  seddonym/import-linter        the import contract.
  arXiv 2607.06495 (Pitwall)    nearest published system: checked strategy briefings.
</references>

<stop_conditions>
Stop and ask when an invariant and a task conflict; when a test cannot pass without changing an
interface another task consumes, above all StrategyBackend; when a step needs a human input;
when a dependency the plan does not name seems necessary. Do not stop for cheap, reversible
choices: decide, log one line in docs/DECISIONS.md, continue.
</stop_conditions>

<reporting>
Per task: what was built, the test command and its real result, what review changed.
Per task gate: demonstration output, gate output once it exists, deviations and why, open
risks, "Waiting on you". Say plainly what has only run on the dev races, and which numbers are
ASSUMED.
</reporting>

<first_action>
Read the four files. Reply with the task list as you understand it and every conflict,
ambiguity or flaw you find in PLAN_TRACK_A.md, with a recommendation for each, and the status
of H1. Write no code until that reply is acknowledged. Then start Task A1.
</first_action>
````
