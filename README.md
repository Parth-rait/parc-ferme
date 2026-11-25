# Parc Fermé

A motorsport engineering system built on two tracks that meet at two interfaces ([`docs/OWNERSHIP.md`](docs/OWNERSHIP.md)).

- **Track A, telemetry and real-race investigation (Neeti).** A Pit Wall Replay with an enforced knowledge cut, a what-if engine and decision auditor, FIA rules retrieval with checked citations, an MCP tool server and a local agent. Plan: `PLAN_TRACK_A.md`; build prompt: [`BUILD_PROMPT_TRACK_A.md`](BUILD_PROMPT_TRACK_A.md).
- **Track B, simulation (Parth).** A full-physics simulated 2026 World (a LibreCorsa fork in [`world/`](world/README.md)), a Python Lab that optimises against it (`src/parc/lab`), one run platform for every engine, and a bridge that sets real races beside their simulated replays. Plan: [`PLAN.md`](PLAN.md) (W0 to W9); build prompt: [`BUILD_PROMPT.md`](BUILD_PROMPT.md).

Every number comes from a simulator, a measurement or a cited source, never from a language model, and every simulated number says where it came from. The shared rules are in [`CLAUDE.md`](CLAUDE.md); the documents are mapped in [`docs/README.md`](docs/README.md); decisions are in [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Track B quick start

```bash
uv sync --extra lab --extra optim --extra dev     # Python 3.11
make lab-verify                                   # lint, 46 Lab tests, synthetic demo, architecture checks
```

The Lab runs on synthetic inputs until the World is brought in at W0; what runs today is in [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md).
