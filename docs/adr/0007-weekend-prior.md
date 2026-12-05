# ADR 0007: The weekend prior ships off

Status: accepted. Decisions: D66, D48. Result: `docs/A2B_WEEKEND_PRIOR_RESULT.md`. Rule: `docs/COMPARISON_RULE.md`.

Context. Practice long runs might give a better prior for tyre wear and compound offset, but fuel load and engine mode are unknown in public data.

Decision. The comparison rule was written before any variant ran. The switch in `config/strategy.yaml` is `off` and `ASSUMED`. When on, a coefficient the weekend sets is `INFERRED`, a long run's slope gets the era fuel add-back, and the fuel add-back sd and run-mismatch sd are `ASSUMED` (D66). The chosen setting is recorded in `docs/FREEZE.md` at A7.

Consequences. Weekend data varies by race, so the prior is not relied on by default (see `docs/handover/do_not_use_for.md`).
