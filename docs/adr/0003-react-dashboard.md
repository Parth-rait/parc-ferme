# ADR 0003: The dashboard is React, in `ui/`

Status: accepted. Decisions: D46 (Track A entry, 26 November), D69, D70.

Context. Track A needs a Pit Wall Replay with a scrubbable knowledge cut.

Decision. A React front end in `ui/`, separate from Track B's `web/`. It talks to `parc.api` only. The API allows the `localhost:5173` origin only (`ui/README.md`).

Consequences. Tests run with `make ui-test` and the build with `make ui-build`. Real position samples and real-time Play are in D69 and D70.
