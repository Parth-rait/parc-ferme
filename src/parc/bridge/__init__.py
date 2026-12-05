"""Track B's bridge to Track A (W9). Imports `parc.core` and the `parc.strategy.protocol` module only.

It never imports `parc.strategy` beyond the protocol, `parc.data`, `parc.api` or `parc.mcp`. Track A
reaches it by a factory path named in an environment variable (see .parc/handoff/PROPOSED_TRACKA_BACKEND_SWITCH.diff).
"""
