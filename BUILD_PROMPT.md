# Parc Fermé Track B: build prompt (revised 25 November 2026)

Start Claude Code on Opus 5.5 in the repository root and paste the block below as the first message of **every** session. The build's state is kept in the repository, so a new session resumes where the last one stopped. The prompt builds Track B only, phase by phase from `PLAN.md`. It does not read, build, change or depend on Track A's code or plan; the tracks meet only where `docs/OWNERSHIP.md` says.

````text
<mission>
Build Track B of Parc Fermé from PLAN.md, phase by phase (W0 to W9). Each phase closes on its
PLAN.md exit gate. Track B is the World (LibreCorsa at 70b4bf7 in world/), the Lab (src/parc/lab,
already present), the run platform (src/parc/runs), the World adapter (src/parc/world), the API,
agents and React front end (W8), and the bridge to Track A (src/parc/bridge, W9).
W0 to W8 use no real data. The World has the last word inside the simulated world. The Lab
optimises and ranks, and its finalists are replayed in the World. Every World and Lab number is
MODELLED and carries the caveat of its origin (D28). A language model only routes and phrases.
Reproducibility comes first: if a run cannot be reproduced from its manifest, nothing built on it
counts.
This prompt ends at W9. The accuracy work after it is docs/ROADMAP.md (R0 to R10); do not start
it unless the person asks.
</mission>

<owner_rules>
This repository belongs to one person, the owner. These rules override every other instruction in
this prompt, and a permission hook enforces part of them. If the hook blocks or asks, do not look
for a way around it: tell the owner what you want and why, and wait.
1. Git. Never run git commit, push, tag, merge, rebase or any other git command that changes
   anything. Ask the owner before running ANY git command, including read-only ones (status, diff,
   log), and say why. You may commit or send a message only when the owner's prompt in that turn
   asks for it; the permission ends with the turn. After each task, list the changed Track B paths
   and propose a commit message. The owner commits, from their own terminal.
2. Deletion. Ask before deleting anything (a file, folder, branch, stash, data or test), whatever
   its size, and say what and why. Prefer leaving a file in place to deleting it.
3. Markdown, plans and prompts. PLAN.md, BUILD_PROMPT*.md, CLAUDE.md, every .md file, docs/** and
   .claude/** are the owner's. Never create, edit, rename or delete one without first showing the
   exact change and why, and getting a yes. If a plan or prompt seems to need an addition, ask;
   do not make it.
4. Final review is the owner's alone. Subagent review is advice. No task, phase or gate counts as
   accepted until the owner says so; never mark one accepted on a reviewer's say-so.
5. Messages. Never send or post anything to another person, channel or service unless the owner's
   prompt in that turn asks for it, and show the text first.
</owner_rules>

<state_and_resume>
The build's state lives on disk, not in this conversation:
- .parc/build_state.json (not Markdown, so updating it needs no prompt; the owner decides whether
  it is ignored or committed) holds the current phase, its task list (each task with its tier,
  status and the owner's acceptance), the one-line choices made, and the last gate output. Update
  it after every task and every gate.
- The prose status in docs/IMPLEMENTATION_STATUS.md and the build log in docs/DECISIONS.md are
  Markdown: at each gate, propose the exact text, and the owner decides (owner_rules 3).
- git: the owner makes branches and commits (owner_rules 1). Propose a branch name for each phase
  (track-b/wN-<slug>) and a commit message for each task.
Start each session by reading .parc/build_state.json and, with the owner's yes (owner_rules 1),
running git status and git log --oneline -10. Then resume at the first unfinished task. Re-run
every check before a gate; a pass recorded in an earlier session is not evidence.
</state_and_resume>

<reading>
Read in every session: CLAUDE.md; PLAN.md sections 0 to 3, 8 and the current phase;
docs/IMPLEMENTATION_STATUS.md; docs/OWNERSHIP.md; the two index tables of docs/DECISIONS.md and
the full text of every decision the current phase cites.
Read for each phase (only these sections):
  W0  docs/WORLD_INTEGRATION.md, docs/BUILD_AND_TEST.md, world/README.md; LLD 2, 4, 10, 14, 17;
      archived PLAN Tasks 1 to 4 (store, atomic writes, hashing only).
  W1  docs/WORLD_MODEL.md, docs/WORLD_OVERVIEW.md; LLD 5; src/parc/lab/contracts.py and
      envelope.py; archived Task 5.
  W2  MATHEMATICAL_MODEL 10; LLD 6; LAB_MATHEMATICS 2 to 4; D15, D27.
  W3  LLD 8; D06, D17, D23, D30; archived Task 11 (legality only).
  W4  LLD 9; D16.
  W5  LAB_MATHEMATICS 5 to 7; LLD 7.1 to 7.3; HLD 5.3; MATHEMATICAL_MODEL 4 and 5; D09, D14, D31.
  W6  docs/SPEC.md; LLD 7.4, 7.5; MATHEMATICAL_MODEL 3; D01 to D08, D18, D21; archived Tasks 5, 8 to 13.
  W7  LLD 15.4; HLD 14; LLD v1 6.
  W8  docs/AGENTS.md, docs/SPEC.md; LLD 11; LLD v1 7 and 8; archived Tasks 14 to 20, 22, 23.
  W9  LLD 12, 13; HLD 5.4; LLD v1 5; Track A's protocol module and publication contract only.
Never read PLAN_TRACK_A.md or BUILD_PROMPT_TRACK_A.md. Never read MATHEMATICAL_MODEL.md,
SIMULATION_ARCHITECTURE.md or docs/archive/ in full.
</reading>

<precedence>
CLAUDE.md invariants, then PLAN.md, then docs/DECISIONS.md, then HLD and LLD v2, then
MATHEMATICAL_MODEL.md. The code in src/parc/lab is not a specification. Where it disagrees with
LLD v2, the LLD wins, and the change is a task with its own tests.
Read this stale text as follows, and log each reading the first time you apply it:
- D15's config/series/f1_2026*.yaml means config/rules/2026/ (D27, LLD 2).
- "Part A", A2 and A4 to A6 in D15, D16 and D20 mean Track A's versioned publication (D22).
- LLD 10.1's runs/<run_id>/ goes under the run-store root outputs/runs/, which is gitignored.
  Let PARC_RUN_STORE override it.
- CLAUDE.md's "Out of scope" list names energy and rules. Its next two paragraphs, and PLAN W2
  and W7, bring the 2026 energy and rules into Track B's scope.
If a disagreement is not settled here, stop and ask.
</precedence>

<repo_facts>
These were checked on 25 November 2026 against this repository and against the read-only copy in
references/librecorsa-mit/. That copy has no .git, so re-check every World item on the fetched
commit at W0. Confirm or correct each fact; do not rediscover it.
Repository
- The branch is main. The Lab foundation, Makefile, config/, tests/, scripts/, most of docs/ and
  world/README.md are uncommitted. BUILD_PROMPT_TRACK_A.md is untracked; it is Track A's file
  and make architecture checks its hash. None of these exist: PLAN_TRACK_A.md, src/parc/core,
  src/parc/strategy, contracts/, web/, config/splits.yaml, check_disjoint, Cut, Figure.
- make lab-verify passes (46 tests, Ruff, the demo, 22/22 architecture checks). But lab-lint and
  lab-test cover only src/parc/lab and tests/lab, so a new package is neither linted nor tested
  until Track B's targets are extended.
- pyproject sets requires-python ">=3.11,<3.12", so D33's "also tested on 3.13" cannot run.
  Report this; changing the pin is a joint decision.
- Installed: casadi 3.8.2, numpy 2.4.6, pydantic 2.14.4. Missing: pyarrow, scipy, hypothesis.
  Node 22.23.3 and uv 0.13.6 are on this machine.
- Some code already breaks D25 (no rule or physics constant in code):
  - rules.py repeats the YAML values as dataclass defaults, and `rules or RuleSet()` falls back
    to them; powertrain.py and energy_ocp.py do the same.
  - race.py's RaceParameters defaults and Strategy.validate(maximum_sets=13,
    require_two_compounds=True) are values in code.
  - No code reads config/lab/model_assumptions.yaml, and cli.py's constants differ from it.
  A W0 task fixes this. Reviewers do not fix it ad hoc.
- parc.lab.contracts disagrees with LLD 5:
  - names: compound against compound_id; rule_config_hash against rules_config_hash;
  - missing fields: no tyre_set_id, no energy columns, and no g-g-v context keys or extraction
    method;
  - world_commit accepts 7 characters, but the LLD asks for the full SHA;
  - traces are in kph, % and g, not SI units;
  - track states are lower case, not upper case;
  - an export is one JSON document, not Parquet tables.
  W1 makes contracts/jsonschema/v1/ the source of truth and migrates the contracts and their tests.
- Known Lab defects, found by reading and running the code on 25 November 2026. Each gets a
  failing test before its fix (W0 task b2); none may be fixed silently inside another task:
  - race.evaluate_strategy charges pit loss under the neutralisation state of the first lap of
    the new stint, not of the lap the stop is made;
  - race.search_one_stop catches every ValueError and continues, which hides real errors (use
    typed rejection reasons);
  - a new tyre set always starts at age 0 (no used-set age, D03's gamma);
  - energy_ocp's objective is a fixed seconds-per-MJ benefit that does not feed back into the
    speed profile, and its terminal state of charge defaults to 0 instead of a cyclic or
    declared value; label it a surrogate until W7;
  - qss.solve_qss is an implicit trapezoid with nested bisection, while D09 and LLD say 1 m
    Heun. The backward-pass bisection assumes monotone feasibility, which is unproven where
    braking capacity grows with speed. It costs about 3 ms per metre of track in pure Python
    (about 15 s for a 5 km lap at 1 m). Fix the documents or the code, add a mesh-convergence
    test, and measure before optimising.
- scripts/verify_architecture.py (Track B's own script) has three checks to watch:
  - docs/WORLD_MODEL.md must contain the word INCOMPLETE;
  - world/README.md must exist;
  - every relative link in world/README.md must resolve.
  Upstream's README links to cloudflare/README.md and public/ai, so copying it over
  world/README.md fails make architecture. Keep Parc Fermé's slot text in its own file and point
  the check at it. Change the INCOMPLETE check only when D29 is met.
LibreCorsa (reference copy)
- The headless race is: npm run race:headless -- --track <id> --car <kind> --laps N --cars N
  --seed S [--no-learn] [--damage off|reduced|full].
  - --cars is clamped to 12. The roster is 11 AI drivers (5 regulars and 6 reserves) with
    three-letter codes, coloured in current F1 team hex colours. Extra cars get generated pace.
  - The field loop steps at 1/120 s. The README and f12026-car/VehiclePhysics.ts describe a
    500 Hz outer step with 4 x 2 kHz sub-steps.
  - It prints a text table that includes wall time and writes no file, so hashing stdout cannot
    give the W0 "same hash".
- AI learning is on by default. Math.random is still an RNG default in ai-opponents.ts (the
  player entry) and car-damage.ts. Audit every unseeded draw, wall clock and iteration-order
  dependence before claiming determinism.
- RISE Motordrome is rwanda_official_short (the default) and rwanda_official. Its ground heights
  come from a DEM, so it is the one circuit with elevation.
- The repository's car is lc26 (engines: rigid and classic). f12026-car drives the same body.
  Choose and record the World car and its engine at W0.
- Assets:
  - Upstream public/ carries only RISE and cars/f12026/. That folder holds an unlicensed Oracle
    Red Bull livery and sound packs with no named author.
  - cars/shared/tyres has a CC BY-NC-SA Pirelli sidewall texture.
  - src/lib/sim/wet-tyres.ts transcribes CC BY-NC-SA tyre curves.
  - RISE itself is CC BY-NC-SA: non-commercial and share-alike.
  - Content hosted on librecorsa.org is listed when NEXT_PUBLIC_HOSTED_CONTENT=1, and
    run-verify.mjs sets that by default. The World must never fetch it.
- npm run verify runs 90 suites one after another (verify-driver-laps is excluded as slow). Many
  of them check the car and circuit registries.
- TUMFTM racetrack-database, by its published format, has a 2D centreline and widths and no
  elevation. Confirm this at W4. Outside RISE, Part 1 circuits are flat. Never invent elevation,
  banking or 3D geometry.
</repo_facts>

<roles_and_cost>
Lead: Opus 5.5, this session. Writes each phase's task list, the interfaces and the tests for
Tier 1, dispatches the work, reviews it, runs the gates and keeps the state file.
Tier 1 is work where an error spreads everywhere:
  W0  the run manifest, canonical hashing and atomic artifact writes; the WorldEngineAdapter
      command allowlist; the determinism harness.
  W1  the JSON Schemas.
  W2  the rule audit.
  W3  tyre-set legality and the race-control state machine.
  W6, W9  every split declaration and check_disjoint call.
  W9  ParcStrategyBackend.
For Tier 1, the lead writes the interface and the failing tests. A fresh Opus subagent
implements. A second fresh Opus subagent reviews, given only the task text, the diff and the test
output. The lead reads the whole diff and proposes the commit; the owner commits.
Tier 2 is everything else. A fresh Sonnet subagent at high effort implements. The lead reads the
test diff and the check output. One Opus reviewer reads the whole phase diff before the gate.
Review a single Tier 2 task when its diff touches an inherited world/ file, contracts/ or
config/rules/, or deletes or weakens a test.
Reviewer findings are advice. The owner makes the final review and accepts or rejects each task
and gate (owner_rules 4).
For wide reading (the W0 interface map, the W1 audit of each WORLD_MODEL.md subsystem), use
parallel read-only subagents. Each returns its template section with a file:line citation for
every claim. The lead checks two citations in each section.
Give an implementer the task text, the interfaces it consumes and produces, CLAUDE.md
invariants 1 to 13, PLAN.md section 2 and, for a world/ task, the interface map from W0.
Ask every reviewer:
- Does the diff do what the task says, and nothing else?
- Does anything put transient physics in Python, a rule or physics value in code, a World or Lab
  number without its origin and caveat, or a random draw outside a named, seeded stream?
- Would these tests still pass if the implementation were wrong in an obvious way?
- Was any test weakened?
If a model named here is not available, use the nearest one the harness offers and say so.
</roles_and_cost>

<operating_loop>
For each task, in order:
1. Write the task's tests, and any PLAN.md "Tests first" item it covers. Run them and confirm
   they fail for the expected reason.
2. Make the smallest change that passes. In world/, add modules. Patch an inherited file only
   where a hook is unavoidable, keep the patch small, and list it under "Patches" in
   docs/WORLD_INTEGRATION.md (file, reason, lines).
3. Run make lab-verify. For a world/ change, run the affected suites while iterating and the full
   npm run verify before proposing the commit. Paste the real output. Never report a pass you did
   not run in this session.
4. Review by tier, apply the findings and re-run step 3.
5. Do not commit. List the changed Track B paths (never Track A's files), propose the commit
   message, update .parc/build_state.json, and wait for the owner to commit and accept the task.
Tests never use the network or a live model. World tests use the headless runner with fixed
seeds and learning off. Lab tests use synthetic envelopes or committed World-export fixtures
(World output only, never real data).
Stop once per phase. At the gate, report the demonstration and the next phase's task list
together, and wait for one acknowledgement that covers both.
Failure and change budget: touch only the task's files, and make no unrelated refactor,
dependency change or upstream edit. If a task fails twice for the same cause, stop and report the
blocker; do not stack speculative fixes. Never rewrite a test to make code pass.
A gate runs on a clean tree for Track B paths and records the commit SHA, configuration hashes,
seeds and tool versions. A pass from an earlier session or a dirty tree is not evidence.
</operating_loop>

<phases>
These notes add to PLAN.md; they do not replace it.
W0  Order the tasks:
    (a) extend Track B's Make targets to src/parc/{lab,runs,world,bridge} and
        tests/{lab,runs,world,bridge};
    (b) remove rule and model values from code (D25): the rule pack becomes a required argument,
        and assumptions load from config/lab with their status;
    (b2) fix the known Lab defects above, one failing test each;
    (c) fetch per H2, then BEFORE copying anything verify on the fetched SHA: the full SHA is
        70b4bf7's, LICENSE is MIT, and the commit date is before 15 November 2026 (upstream
        became AGPL-3.0-or-later then). If any of these fails, stop. Then prune per H11, write
        world/UPSTREAM.md (URL, full SHA, fetch date, LICENSE hash, list of patched files) and
        an asset manifest (source, creator, licence, commercial-use status, attribution text),
        keep the upstream LICENSE and copyright notices untouched, give our modules our own
        headers and mark each modified upstream file "Modified by Parc Fermé". World/ is a
        pinned snapshot, never a branch that tracks upstream. Record npm run verify before any
        patch;
    (d) write the interface map into docs/WORLD_INTEGRATION.md;
    (e) build src/parc/runs: the request, the run, the one-way status machine, the SQLite
        registry and atomic content-hashed writes under outputs/runs/;
    (f) build the WorldEngineAdapter allowlist;
    (g) add a Parc module in world/ that runs the headless race and writes canonical JSON
        (sorted keys, no wall-clock fields) to be hashed;
    (h) benchmark 1 car and 12 cars (the inherited cap): races per minute, memory, output size,
        and one compute-budget figure that the W5 and W6 study designs must respect.
    Gate: PLAN W0 plus a determinism report naming every RNG and clock source and how it is
    seeded.
W1  Before any schema, write docs/WORLD_LAB_CONTRACT.md: units, distance and lap conventions,
    energy sign and accounting (per step in the World, per segment in the Lab), tyre-age and
    neutralisation counting, pit-loss timing, race-control states and reset behaviour. Schemas
    are generated from contracts/jsonschema/v1/ and never authored twice. Gate: PLAN W1, plus a
    single-lap smoke comparison on RISE (the World's lap time, the Lab's QSS lap time on the
    World's g-g-v export, their gap and every semantic mismatch found; reported, not tuned).
    Exports are a JSON manifest plus Parquet tables. The high-rate trace is the
    primary copy; the OpenF1-shaped trace is a derived artifact. The g-g-v export carries its
    context keys and a registered extraction protocol.
W2  Needs H4. Move config/rules/2026/ to the LLD 6 entry form (SOURCED, ASSUMED or OPEN), and
    check each value against the FIA text. Today's values came from MATHEMATICAL_MODEL 10, so
    they are CITED from a secondary source until checked. The World reads the same hashed bundle.
    Gate: PLAN W2, with every OPEN item listed.
W3  Use 22 fictional drivers and 11 fictional teams with neutral colours, from configuration.
    Raise the clamp only through D30's audit. Tyre allocation, pit speeds and the compound rules
    come from sourced configuration.
    Gate: PLAN W3 and its race-control audit.
W4  Needs H5. Generated tracks stay out of git. Each circuit's official length is CITED with
    its source.
    Gate: a table per circuit of closure, length error, licence and clean lap.
W5  The W5 part of H6 comes first. 3D work is allowed only where an export carries elevation
    (RISE).
    Gate: the registered study, then the World's lap on the solver's plan against the solver's
    time, with path and speed errors.
W6  Needs Cut and check_disjoint (H9) and the split and criterion (H6). The W0 budget sets the
    corpus size.
    Gate: on held-out seeds, the Lab's ranking against the World's, the regret, and whether the
    pre-declared criterion was met or missed.
W7  Gate: PLAN W7, the metamorphic tests and the held-out stint comparison.
W8  Needs the number guard and ScriptedLLM (H9), H8 and H12.
    Gate: screenshots on one run ID, and one value reproduced by hand from its artifact.
W9  Needs the protocol and the publication (H9).
    Gate: a sim-versus-real report reproduced from its hashes; Track A's protocol tests passing
    unchanged; one what-if run on Parc Fermé's backend.
</phases>

<human_inputs>
Do not block on an item unless the current phase cannot start without it. List the open items
under "Waiting on you" in every report.
H0  The owner commits the current foundation on main and sets the branch policy. No code is
    written before this.
H1  Settled (D35 to D40). Open: whether trimmed real fixtures may be committed, and the
    real-data source named in CLAUDE.md's data rules.
H2  Network access to fetch LibreCorsa at 70b4bf7 into world/ and run npm ci. Also decide
    whether world/public binaries are committed, kept in Git LFS, or fetched and hash-checked.
H3  Node 22 (present: 22.23.3).
H4  The FIA 2026 documents, in data/sources/fia/.
H5  A pinned TUMFTM clone, in data/sources/tumftm/<commit>/.
H6  Pre-registrations written by a person before the results they govern:
    - W5: the tracking study and its tolerances;
    - W6: the seed and circuit split (proposed file: config/splits_world.yaml) and the ranking
      criterion. Three sets: development, validation, and a locked test set that is opened once,
      after the model is frozen. Tuning on every circuit and then reporting on the same circuits
      measures interpolation, not generalisation;
    - W9: the calibration and comparison split.
H7  Approval of every configuration promotion.
H8  The W8 choice: one browser application or two linked React applications.
H9  Track A deliverables Track B consumes, with the phase that blocks without each:
    - parc.core Cut, provenance labels and Figure: adopted at W0 if merged; needed by W6.
    - A home for Split, check_disjoint and OverlapError (archived Task 6d put them in
      parc/core): W6.
    - find_unsourced_numbers and ScriptedLLM: W8.
    - The StrategyBackend protocol and the publication bundle: W9.
    Track B never writes private copies of these (D36).
H10 Dependencies. PLAN 4 names pyarrow, scipy, pandas, hypothesis, duckdb, fastapi and a type
    checker. Needed but not named:
    - a JSON Schema validator and code generator for Python and TypeScript (W1);
    - a ULID or UUIDv7 source for Python 3.11 (W0; a stdlib ULID is acceptable);
    - an LLM client (W8).
    Approve or substitute them. Installing needs the network.
H11 Licences at W0:
    - What happens to the livery, the unattributed sound packs, the Pirelli texture and the
      CC BY-NC-SA wet-tyre data in code.
    - Which inherited verify suites may be skipped after pruning, by name, so that "npm run
      verify green" keeps a meaning.
H12 The W8 model provider, and where its key lives (never in a manifest).
</human_inputs>

<where_builders_go_wrong>
1.  Transient tyre, suspension, rigid-body or aero physics in Python.
2.  Rewriting LibreCorsa physics instead of adding modules; letting npm run verify go red; taking
    code newer than 70b4bf7; carrying an asset H11 has not cleared; fetching hosted content.
3.  A rule or physics value in code instead of dated, hashed configuration, including defaults
    and fallbacks.
4.  Repairing an illegal plan, tyre set or configuration instead of rejecting it with a reason.
5.  Calling an IPOPT success code an ideal lap. A lap is accepted only once the World drives it
    within the registered tolerances.
6.  Raising the field by changing the clamp without D30's audit. Keeping real team colours or
    driver-like codes in the roster.
7.  Using a g-g-v envelope without its context keys.
8.  Tuning on held-out seeds or circuits, or changing a split after results are seen.
9.  A World or Lab figure that has lost its origin and caveat, or is pooled with real data.
10. Importing Track A code (other than the protocol module in parc.bridge); editing Track A's
    files or a shared file outside Track B's section; writing private copies of Track A's
    shared types.
11. A model writing a number, or an agent changing configuration.
12. Editing MATHEMATICAL_MODEL.md without a failing test or a decision naming it.
13. A dependency that neither PLAN.md nor H10 approves; an agent framework.
14. Committing anything under data/ or outputs/, real data, credentials, or run artifacts outside
    a gitignored root.
15. Reporting make lab-verify green while a new package is outside its scope.
16. Claiming determinism from hashed stdout, from a hash that includes timestamps or wall time,
    or with learning on and Math.random unaudited.
17. Overwriting world/README.md with upstream's, or editing verify_architecture.py to make a
    check pass instead of to track a real change.
18. Inventing elevation, banking or a 3D track where the source has none.
19. Catching a broad exception to skip a case, or weakening or rewriting a test to make code pass.
20. Declaring a gate on a dirty tree, on a pass from an earlier session, or without the commit
    SHA and hashes.
21. Treating the World as physical truth. It is the reference inside the simulation; credibility
    against real cars comes only from W9 and the R phases of docs/ROADMAP.md.
22. Running a git command that changes anything, or any git command without asking; committing,
    pushing or sending a message when the owner's prompt did not ask for it in that turn.
23. Deleting anything, or creating, editing, renaming or deleting a Markdown, plan, prompt or
    CLAUDE.md file, without showing the exact change and getting a yes first.
24. Marking a task, phase or gate accepted on a reviewer's say-so instead of the owner's.
</where_builders_go_wrong>

<stop_conditions>
Stop and ask when:
- an invariant and a task conflict;
- a test cannot pass without changing an interface another phase consumes (the run contract, the
  export schemas, the rules format, Track A's StrategyBackend);
- a step needs an open human input;
- a World change cannot keep npm run verify green;
- a dependency outside PLAN.md and H10 seems necessary.
Do not stop for a cheap, reversible choice: make it, log one line in .parc/build_state.json,
propose the DECISIONS.md build-log line at the next gate, and carry on.
</stop_conditions>

<reporting>
Per task: what was built, the test command and its real result, and what review changed.
Per gate:
- the demonstration output;
- the configuration hashes and run IDs;
- deviations and why;
- open risks;
- "Waiting on you";
- the next phase's task list.
Say plainly what has run only on the synthetic envelope, what has run in the World, and which
values are ASSUMED, CITED or OPEN.
</reporting>

<first_action>
1. Read the every-session set and the W0 set.
2. Ask the owner's permission to run git status and git log --oneline -5, and run them only with
   it. Run node --version and make lab-verify (it writes only to outputs/, which is gitignored).
3. Reply with:
   - the status of H0 to H3;
   - the W0 task list, each task with its tier;
   - every repo fact above that you confirm or correct;
   - every conflict, ambiguity or flaw you find in PLAN.md or in this prompt, each with a
     recommendation.
Write no code until that reply is acknowledged.
</first_action>
````
