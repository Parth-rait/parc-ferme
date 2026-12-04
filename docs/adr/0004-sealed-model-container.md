# ADR 0004: The model runs in a sealed container

Status: accepted. Decisions: D51, D71, D74.

Context. The agent must not send race data anywhere, and must not fetch anything while running.

Decision. The model service and the app sit on a Compose network marked `internal: true`. A proxy sits on that network and a second one, and publishes ports on `127.0.0.1` only. Weights are a read-only mount. `scripts/seal_break.sh` proves the app container cannot reach the outside (`make seal-check`).

Consequences. The rules index and the model are built or pulled by a person before sealing (D71). The sealed CPU container misses the 1.5 s time-to-first-token target and is reported separately (D74). There is no login, so the stack is local only.
