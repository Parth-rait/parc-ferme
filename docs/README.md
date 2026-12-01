# Documents

Where each document lives and what it is for. At the repository root: `CLAUDE.md` holds the shared invariants and working rules; `PLAN.md` and `BUILD_PROMPT.md` are Track B's plan (W0 to W9) and build prompt; `PLAN_TRACK_A.md` and `BUILD_PROMPT_TRACK_A.md` are Track A's, kept by Neeti. [`OWNERSHIP.md`](OWNERSHIP.md) says which track owns what.

## Shared

| Document | What it is | Read it when |
|---|---|---|
| [`OWNERSHIP.md`](OWNERSHIP.md) | Track A and Track B: who owns which files and packages, the two interfaces, what is still open | before touching a shared file or creating a package |
| [`DECISIONS.md`](DECISIONS.md) | What a person decided, its scope, the documents each decision changed, and the build log | before changing a plan, a design or the maths |
| [`MATHEMATICAL_MODEL.md`](MATHEMATICAL_MODEL.md) | The maths and physics: each model, what the data can identify, how each claim is tested, with a status label per claim. Frozen | before any model, fit, solver or estimator |
| [`MATHS_DATA_PIPELINE.md`](MATHS_DATA_PIPELINE.md) | The maths system's data pipeline, kept separate from the product | working on the maths system |
| [`RESEARCH_REGISTRY.md`](RESEARCH_REGISTRY.md) | Every outside source: licence, use, decision | before reading, reusing or testing against any outside source |
| [`A2B_WEEKEND_PRIOR_RESULT.md`](A2B_WEEKEND_PRIOR_RESULT.md) | Track A: result of the frozen weekend-prior comparison (A2b); the switch stays off | before changing or freezing the `weekend_prior` setting |
| [`investigations/`](investigations/) | Numbered investigations, their scripts, and the reviews of the maths | checking where a finding came from |

## Track B: simulation

| Document | What it is | Read it when |
|---|---|---|
| [`HLD.md`](HLD.md) | High-level design v2: one platform, two fidelities, ownership, stack | before any design change |
| [`LLD.md`](LLD.md) | Implementation contract v2: layout, imports, the run contract, export and publication interfaces | before writing code |
| [`WORLD_OVERVIEW.md`](WORLD_OVERVIEW.md) | The simulated World, subsystem by subsystem, and what flows between it and the Lab | first, for the World |
| [`WORLD_MODEL.md`](WORLD_MODEL.md) | The World's physics, traced to the pinned source. Incomplete until W1 and W2 | before changing World physics |
| [`WORLD_INTEGRATION.md`](WORLD_INTEGRATION.md) | How the LibreCorsa fork is brought in, patched and verified | at W0, and before any World patch |
| [`LAB_MATHEMATICS.md`](LAB_MATHEMATICS.md) | The Lab's executable mathematics: rules, battery, envelope, quasi-steady solver, optimal control, pace, race | before changing `src/parc/lab` |
| [`SIMULATION_ARCHITECTURE.md`](SIMULATION_ARCHITECTURE.md) | The first architecture of the World and the Lab (D13 to D20), with its research | checking why the World is built as it is |
| [`TRACEABILITY.md`](TRACEABILITY.md) | What changed from the archived plan's tasks, and why | reusing an archived task |
| [`BUILD_AND_TEST.md`](BUILD_AND_TEST.md) | Environment, commands and test groups | setting up or running checks |
| [`IMPLEMENTATION_STATUS.md`](IMPLEMENTATION_STATUS.md) | What runs today, with its last verified output | before claiming anything works |
| [`ROADMAP.md`](ROADMAP.md) | The accuracy roadmap after the first complete model (R0 to R10): goal, methods, a gate that can fail, and dependencies per phase | when W6 has closed, and before planning any calibration or accuracy work |
| [`SPEC.md`](SPEC.md) | What the race layer must do | before W6 and W8 |
| [`AGENTS.md`](AGENTS.md) | The agents inside the product | before W8 |
| [`archive/`](archive/README.md) | Superseded versions kept verbatim: the shared plan, the old build prompt, HLD v1, LLD v1 | when a current document points into them |

## When documents disagree

For Track B: `CLAUDE.md` invariants, then `PLAN.md`, then `DECISIONS.md`, then `HLD.md` and `LLD.md`, then `MATHEMATICAL_MODEL.md`. Track A's order is in its build prompt. `MATHEMATICAL_MODEL.md` changes only when a test fails or a decision requires it, and its section 11 lists where the product documents differed and the decision that settled each. The maths system does not edit the product documents (`MATHS_DATA_PIPELINE.md`); a person's decision does.
