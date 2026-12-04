# ADR 0002: Track A ships its own baseline backend behind `StrategyBackend`

Status: accepted. Decisions: D38, D52, D61, D62, D63, D64.

Context. The what-if engine and auditor must work without Track B's simulator.

Decision. `StrategyBackend` (`src/parc/strategy/protocol.py`) is the one runtime meeting point between the tracks. Track A implements `baseline_v1` against it. Track B adds a second backend at W9. Neither track changes the protocol alone. Verdicts, ties and the what-if baseline follow D52 and D61.

Consequences. The baseline's simplifications are stated in its caveats (D61). Its output is `MODELLED` and scored by the simulator that made it.
