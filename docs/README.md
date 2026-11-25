# Documents

Where each document lives and what it is for. `CLAUDE.md` (repository root) holds the invariants and working rules; `PLAN.md` (root) holds the build tasks; `BUILD_PROMPT.md` (root) is the prompt that starts a build.

| Document | What it is | Read it when |
|---|---|---|
| `SPEC.md` | What the race layer must do | first |
| `HLD.md` | High-level design of the whole sim-versus-real system | before any design change |
| `LLD.md` | How each part is built: modules, interfaces, import rules | before writing code |
| `AGENTS.md` | The agents inside the product | working on the agent team |
| `DECISIONS.md` | What a person decided, the documents each decision changed, and the build log | before changing a plan, a design or the maths |
| `MATHEMATICAL_MODEL.md` | The maths and physics: each model, what the data can identify, how each claim is tested, with a status label per claim | before any model, fit, solver or estimator |
| `MATHS_DATA_PIPELINE.md` | The maths system's data pipeline, kept separate from the product | working on the maths system |
| `RESEARCH_REGISTRY.md` | Every outside source: licence, use, decision | before reading, reusing or testing against any outside source |
| `investigations/` | Numbered investigations (`INDEX.md`, `PROTOCOL.md`), their scripts (`scripts/`), and the reviews of the maths (`reviews/`) | checking where a finding came from |

When documents disagree: `CLAUDE.md` says `HLD.md` and `LLD.md` win over older documents. `MATHEMATICAL_MODEL.md` is the reference for the maths. It is frozen: it changes only when a test fails or a decision in `DECISIONS.md` requires it, and its section 11 lists where the product documents differed and the decision that settled each. The maths system does not edit the product documents (`MATHS_DATA_PIPELINE.md`); a person's decision does.
