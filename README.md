# Parc Fermé

A motorsport engineering system built on two tracks that meet at two interfaces ([`docs/OWNERSHIP.md`](docs/OWNERSHIP.md)).

- **Track A, telemetry and real-race investigation (Neeti).** A Pit Wall Replay with an enforced knowledge cut, a what-if engine and decision auditor, FIA rules retrieval with checked citations, an MCP tool server and a local agent. Plan: `PLAN_TRACK_A.md`; build prompt: [`BUILD_PROMPT_TRACK_A.md`](BUILD_PROMPT_TRACK_A.md).
- **Track B, simulation (Parth).** A full-physics simulated 2026 World (a LibreCorsa fork in [`world/`](world/README.md)), a Python Lab that optimises against it (`src/parc/lab`), one run platform for every engine, and a bridge that sets real races beside their simulated replays. Plan: [`PLAN.md`](PLAN.md) (W0 to W9); build prompt: [`BUILD_PROMPT.md`](BUILD_PROMPT.md).

Every number comes from a simulator, a measurement or a cited source, never from a language model, and every simulated number says where it came from. The shared rules are in [`CLAUDE.md`](CLAUDE.md); the documents are mapped in [`docs/README.md`](docs/README.md); decisions are in [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Demo

**[Watch the two-minute demo video](https://github.com/Parth-rait/parc-ferme/releases/download/demo-v1/parc-ferme-demo.mp4)** (1280×720, ~1 min 55 s; [release page](https://github.com/Parth-rait/parc-ferme/releases/tag/demo-v1)). It walks through the portal, the simulated 2026 World, the game UI, Sim Replay of a verified World HPC lap, and the Halo Spark workbench.

[![Parc Fermé demo](docs/media/demo/00_poster.jpg)](https://github.com/Parth-rait/parc-ferme/releases/download/demo-v1/parc-ferme-demo.mp4)

| | |
|---|---|
| ![Landing page](docs/media/demo/01_landing.jpg) | ![Title screen](docs/media/demo/02_title.jpg) |
| **Landing page.** The front door to the project. | **Title screen.** The 2026 F1 race-strategy World. |
| ![Main menu](docs/media/demo/03_main_menu.jpg) | ![Sim Replay](docs/media/demo/04_sim_replay.jpg) |
| **Main menu.** Drive, Race AI, Sim Replay, circuit, car, garage and lap times. | **Sim Replay.** A World lap run on the Plaksha HPC cluster, replayed with its telemetry labelled MODELLED. |
| ![Cockpit replay](docs/media/demo/05_cockpit_replay.jpg) | ![Halo Spark](docs/media/demo/06_halo_spark.jpg) |
| **Cockpit camera.** The same replayed lap from the driver's seat. | **Halo Spark.** The Lab's showroom. |
| ![Workbench provenance](docs/media/demo/07_workbench_provenance.jpg) | |
| **Workbench.** Every run listed with its evidence class (MODELLED, ASSUMED) and review verdict. | |

The World is a simulator: its laps are model output, not telemetry.

## Track B quick start

```bash
uv sync --extra lab --extra optim --extra dev     # Python 3.11
make lab-verify                                   # lint, 46 Lab tests, synthetic demo, architecture checks
```

The Lab runs on synthetic inputs until the World is brought in at W0; what runs today is in [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md).
