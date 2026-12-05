# ADR 0005: Five provenance labels, and the mode on every figure

Status: accepted. Decisions: D37, D49, D28, D53.

Context. Every number a user sees must say where it came from, and whether it was known at the time.

Decision. Five labels: `MEASURED`, `INFERRED`, `MODELLED`, `CITED`, `ASSUMED` (D37). A `Figure` also carries its mode, `ex_ante` or `ex_post` (D49). Model-written text passes the number guard: one regeneration, then a template (D53).

Consequences. A language model never computes a number. Simulator output is always `MODELLED` with its caveat. A prior-dominated coefficient stays `ASSUMED` unless a weekend prior sets it (D66).
