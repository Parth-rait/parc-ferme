# Track A: interface requests from Track B

Owner: Neeti (Track A). Started 26 November 2026, from Parth's Track B summary of the same day.
This is a holding list, not a plan change. `PLAN_TRACK_A.md` is not updated yet; each item
below goes into it, or into `docs/DECISIONS.md`, when it is settled.

## What Track B asked for, and where Track A's plan stands

| # | Request | Track B needs it at | In PLAN_TRACK_A.md | Status |
|---|---|---|---|---|
| 1 | `Cut`, provenance labels, `Figure` in `parc.core` | W0 adoption; W6 use | A1, `src/parc/core/figures.py`, five labels | covered by the plan (not built yet) |
| 2 | `Split`, `check_disjoint`, `OverlapError` | W6 | absent: Track A v1 has no fit/compare split | open |
| 3a | `find_unsourced_numbers` | W8 | A6, `src/parc/core/guard.py` | covered by the plan |
| 3b | `ScriptedLLM` | W8 | used in tests; home not named | open |
| 4a | `StrategyBackend` protocol | W9 | A2, `src/parc/strategy/protocol.py`, frozen at merge | covered by the plan |
| 4b | Publication bundle (fields in `docs/LLD.md` section 12) | W9 | no task produces it | open |

## Still open between the tracks

| # | Item | Status |
|---|---|---|
| 5 | `PLAN_TRACK_A.md` and `BUILD_PROMPT_TRACK_A.md` in the repo | done: commit `f66b899` |
| 6 | Whether trimmed real fixtures may be committed | open; Track A uses synthetic slices meanwhile |
| 7 | Roadmap R1 to R6 need location, qualifying, stint, interval and race-control publications; R4 needs 2026 energy | open; beyond Track A v1, and R4 conflicts with D39 |
| 8 | Pluggable strategy backend: `ServerConfig.backend_factory` (`--backend-factory module:callable`; unset means `BaselineBackend`), resolved like `index_factory`. Track B passes `parc.bridge.parc_backend:make_backend(store, strategy)`; Track A never imports Track B (W9; D28, D38) | open; requested by Track B on 4 December 2026 |

## Proposed resolutions (not yet agreed)

- **2:** decide with Parth whether these live in `parc.core`. If Track A builds them, add them to A1.
  Otherwise Track B keeps them in `parc.runs`, which `PLAN.md` W6 already allows (D36).
- **3b:** put `ScriptedLLM` in `parc.core` as a toy LLM, so Track B never imports `parc.agent`
  (CLAUDE.md invariant 9).
- **4b:** assign the bundle to a task, probably A7 with the handover.
- **7:** reply that these are after Track A v1 and need a new decision first; R4 would reverse D39.

## Corrections to pass to Parth

- Commit `461f51f` replaced `PLAN_TRACK_A.md` with a reconstructed plan; the original was restored in `f66b899`.
- These requests are not Track A's H9, which is registering the self-hosted runner. They are interface items.

## Does any of this block Track B now?

No. Track B is at W0, and every request is needed at W6 or later:

- 1 is adopted "once merged", and the Lab keeps its local contract models until then (PLAN.md W0, D36). Track A builds it in A1, well before W6.
- 2 has a fallback: Track B writes its own in `parc.runs` (PLAN.md W6).
- 3 is needed at W8; 4 is needed at W9, which depends on Track A's output by design.
- 6 is a Track A concern; Track B uses no real data before W9.
- 7 is after the first complete model (PLAN.md section 7).

The first real deadline is item 2, at Track B's W6, and it has a fallback.
