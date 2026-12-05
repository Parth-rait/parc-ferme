# ADR 0001: One package, rooted at `src/parc/`

Status: accepted. Decisions: D35, D36, D40.

Context. Two tracks build one product. They need shared types and clear ownership.

Decision. One Python package, `parc`, at `src/parc/`. A new top-level name is claimed in `docs/OWNERSHIP.md` first. Shared types live in `parc.core`, built once and imported by both tracks. Track A's packages never import Track B's, and the reverse. Nothing imports `parc.api`.

Consequences. Import rules are enforced by `lint-imports` in `make lint`. Track A's extra is `track-a`.
