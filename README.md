# Parc Fermé

**A simulated 2026 Formula 1 world, a lab that does the maths on it, and a team of agents that explain the results. The final call stays with a person.**

[![Watch the 2-minute demo](docs/media/demo-poster.jpg)](https://github.com/Parth-rait/parc-ferme/releases/download/demo-2026-12-07/parc-ferme-demo.mp4)

▶ **[Watch the 2-minute demo](https://github.com/Parth-rait/parc-ferme/releases/download/demo-2026-12-07/parc-ferme-demo.mp4)** (MP4, 2:02) · [release page](https://github.com/Parth-rait/parc-ferme/releases/tag/demo-2026-12-07)

| A recorded World lap, replayed | Halo Spark, the engineering workbench |
|---|---|
| ![World replay, onboard](docs/media/demo-onboard.gif) | ![Halo Spark front page: the title over a bare-metal car](docs/media/halo-spark.jpg) |

Everything in the video is a recording of our own software. Every World figure is **modelled**: it comes from a simulator, not from a real car.

---

## The idea in one minute

Real race data tells you **what happened**. It can't tell you what would have happened if a team had pitted two laps earlier, because you can't rewind a real race.

So we built a **World**: a full-physics racing simulation where we control everything. We can run the same race again with one decision changed and measure the difference.

A simulator on its own is just a game, though. To make it useful for engineering we added three things:

1. **A Lab** that turns the World's output into fast mathematical models. We can test thousands of ideas cheaply there and send only the promising ones back to the World.
2. **Agents**, each with one job: drivers that race, a race control that judges incidents, an optimiser that solves the ideal lap, a learner that learns when to pit, and a team of language-model agents that explain the numbers.
3. **A workbench (Halo Spark) and a run platform** that record every input, fingerprint every output, and let anyone run the same experiment again.

> We built a world. We made it measurable. We made it experimental. Now other teams can use it to test their own engineering systems.

---

## What the demo shows

| Time | On screen | What it means |
|---|---|---|
| 0:00 | The Parc Fermé site | The front door: the World and Halo Spark are two rooms of one project. |
| ~0:20 | The World: RISE Motordrome, the 2026 prototype car | The simulated 2026 world, with fictional drivers. |
| ~0:40 | **Sim Replay** of a verified World HPC lap | A lap computed headless on a computing cluster, replayed from its saved trajectory. The overlay shows speed, gear, throttle and brake, all labelled *MODELLED*. |
| ~1:00 | Chase, trackside and cockpit cameras | The same recorded lap from different views. Playback follows the saved data. |
| ~1:20 | Halo Spark | The Lab's showroom and workbench. |
| ~1:50 | The workbench: Lab QSS lap vs World lap | Two models compared on matched, fingerprinted inputs. Runs are listed as `SUCCEEDED` with verdict `NOT_REVIEWED`. |

---

## Architecture

### The two tracks

Parc Fermé is built by two people on two tracks that meet at two defined interfaces ([`docs/OWNERSHIP.md`](docs/OWNERSHIP.md)). Neither track imports the other's code.

```mermaid
flowchart LR
  subgraph A["Track A · Real races (Neeti)"]
    A1["Pit Wall Replay<br/>with a knowledge cut"]
    A2["What-if engine and<br/>decision auditor"]
    A3["FIA rules retrieval<br/>with checked citations"]
    A4["MCP tool server<br/>and local agent"]
  end
  subgraph B["Track B · Simulation (Parth)"]
    B1["World<br/>full-physics 2026 sim"]
    B2["Lab<br/>maths and optimisation"]
    B3["Run platform (Rust)<br/>+ Halo Spark workbench"]
    B4["Bridge<br/>real vs simulated"]
  end
  A2 -- "StrategyBackend protocol" --- B4
  A4 -- "versioned publication bundle" --> B4
```

- **Track A, telemetry and real-race investigation (Neeti).** A Pit Wall Replay with an enforced knowledge cut, a what-if engine and decision auditor, FIA rules retrieval with checked citations, an MCP tool server and a local agent. Plan: `PLAN_TRACK_A.md`; build prompt: [`BUILD_PROMPT_TRACK_A.md`](BUILD_PROMPT_TRACK_A.md).
- **Track B, simulation (Parth).** A full-physics simulated 2026 World (a LibreCorsa fork in [`world/`](world/README.md)), a Python Lab that optimises against it ([`src/parc/lab`](src/parc/lab)), one run platform for every engine ([`platform/`](platform/)), and a bridge that sets real races beside their simulated replays ([`src/parc/bridge`](src/parc/bridge)). Plan: [`PLAN.md`](PLAN.md) (W0 to W9); build prompt: [`BUILD_PROMPT.md`](BUILD_PROMPT.md).

The interfaces are the `StrategyBackend` protocol ([`src/parc/strategy/protocol.py`](src/parc/strategy/protocol.py)) and Track A's published bundle. Track A's `BaselineBackend` is the default; Track B's backend is opt-in through `config/strategy.yaml`.

### Track B: World → Lab → back to the World

The World is the **only authority on physics**. The Lab never keeps a tyre model of its own: it takes what the World's car can do and builds fast, simpler models from that. Anything the Lab finds has to be driven again in the World before it counts.

```mermaid
flowchart TB
  W["<b>WORLD</b> · TypeScript, LibreCorsa fork<br/>6-DoF car, tyres, aero, 2026 powertrain and ERS,<br/>12 AI drivers, race control, pit stops, SC/VSC"]
  E["<b>Exports</b><br/>race tables, traces, track geometry,<br/>GGV envelope (what the car can do at each speed)"]
  L["<b>LAB</b> · Python<br/>QSS lap solver · ideal driver (CasADi + IPOPT)<br/>energy plans · race strategy search · RL experiments"]
  P["<b>Run platform</b> · Rust<br/>validate request → run Python → store artifact + hash"]
  H["<b>Halo Spark</b><br/>workbench: compare, inspect provenance, run again"]
  W --> E --> L
  L -- "promising plans and laps" --> W
  L --> P --> H
  H -- "a person reviews" --> V(("Verdict"))
```

**Who does what:** Rust verifies. Python calculates. The World simulates. A person decides.

### One run through the platform

```mermaid
sequenceDiagram
  participant C as Caller (Halo Spark, a script, another team's system)
  participant R as Rust platform
  participant Py as Python runner
  participant S as Artifact store
  C->>R: POST /api/v1/runs (typed request, registered graph)
  R->>R: validate request and graph, create run and job
  R->>Py: start the allow-listed program
  Py->>Py: World GGV → envelope → QSS lap → compare with World lap
  Py-->>R: artifact JSON
  R->>S: store artifact with sha256, evidence labels, verdict NOT_REVIEWED
  C->>R: GET /api/v1/runs/{id}/artifacts
  R-->>C: result + provenance
```

---

## The agents: different jobs, different kinds of intelligence

"Agent" means several different things in this project. They don't all learn, and the ones that do learn don't learn the same way.

| Agent | What it does | How it decides | Does it learn? |
|---|---|---|---|
| **12 AI drivers** (World) | Race the cars | Feedback control along a racing line, plus racecraft rules | A little: bounded corner-by-corner adjustments, lap to lap |
| **Race control** (World) | Judges contacts, shows flags, runs SC/VSC | Fixed rules on what happened | No |
| **Ideal driver** (Lab) | Finds the fastest feasible lap | Solves an optimisation problem (CasADi + IPOPT) | No: solved fresh every time |
| **Racecraft search** (Lab → World) | Tunes how the AI drivers race each other | Cross-entropy search over whole World races | Searches for good settings |
| **Pit-strategy learner** (Lab) | Decides when to pit and for which tyre | Reinforcement learning (Q-learning, REINFORCE) | **Yes**, from reward over many races |
| **Strategy team** (LLM) | Explains the numbers and proposes a call | Fixed playbooks and fixed tools | No: it only explains tool output |

The progression runs from *solve it exactly* (the ideal driver), through *search for good settings* (racecraft) and *learn from experience* (pit strategy), to *don't learn, just explain* (the strategy team).

### 1. The 12 AI drivers (World)

Each of the 12 cars is a full-physics car with its own driver stack, in [`world/src/lib/sim/`](world/src/lib/sim/):

```mermaid
flowchart LR
  T["Target line + speed profile"] --> M["<b>ai-mpc</b><br/>racing-line controller<br/>(speed + yaw feedback)"]
  M --> Car["Car physics<br/>500 Hz step, 2 kHz substeps"]
  Car --> M
  RC["<b>ai-racecraft</b><br/>overlap, who owns the corner,<br/>one defensive move, flags"] --> M
  CC["<b>ai-car-control</b><br/>reaction time after a knock,<br/>spin, rejoin"] --> Car
  LL["<b>ai-learning</b><br/>per-corner nudges,<br/>lap to lap"] --> T
```

- **`ai-mpc`** follows a target line and speed. It turns the errors into throttle, brake and steering, and never asks the tyres for more than they can give.
- **`ai-racecraft`** makes the judgements a racing driver makes: is that car alongside, who owns the corner, can a pass be completed before the braking zone ends, yellow and blue flags.
- **`ai-car-control`** gives the driver human hands. After a knock there is a reaction time, and a slide past what a driver could catch becomes a spin.
- **`ai-learning`** lets each driver adjust itself corner by corner. Running wide or locking a wheel means it brakes a little earlier next lap; a clean corner means it brakes a touch later. The changes stay within fixed limits, and with a fixed seed the race learns the same way every run.

The drivers are fictional: their skill, style and reaction settings belong to no real driver. They can follow the Lab's ideal line through the `labTargets` hook, which is off by default.

### 2. Race control (World)

[`race-incidents.ts`](world/src/lib/sim/race-incidents.ts) works like the stewards. It investigates contacts (from behind, or side by side: who moved across), shows yellow flags at a stopped or spinning car, and hands out penalties. A driver found at fault races more cautiously for a while. Parc Fermé's `raceEvents` hook adds the Safety Car and VSC: no overtaking and a follow cap while they're out.

### 3. The ideal driver (Lab): solved, not trained

[`ideal_driver.py`](src/parc/lab/ideal_driver.py) treats a lap as an optimisation problem:

1. Cut the lap into small segments. In each segment the unknowns are the speed and how hard the car accelerates or brakes.
2. Obey physics: `v²(next) = v² + 2·a·ds`.
3. Stay inside the car's grip: the **GGV envelope** the World exports, which says how hard the car can accelerate, brake and corner at each speed.
4. Minimise the total lap time. IPOPT solves every segment at once, starting from a quick QSS speed profile.

There are no episodes, no reward and no memory: the same input always gives the same lap. A **driving style** changes the problem, not the lap time. Tyre saving caps how much grip may be used; race pace must end the lap with as much battery charge as it started with ([`styles.py`](src/parc/lab/styles.py)). A solved lap only counts as "ideal" once the World drives it and the times match.

### 4. Racecraft search (Lab → World): the cross-entropy method

[`crash_search.py`](src/parc/learn/crash_search.py) tunes four racecraft settings (`reactGapS`, `attackPush`, `followRelAccel`, `followFadeM`):

1. Sample 6 sets of settings.
2. Run each set through 3-lap, 12-car World races on 8 training seeds.
3. Score each with `−(contacts + 10·spins + 50·retirements) − 0.1 × % slower`.
4. Keep the best quarter, re-centre the search on them and narrow it. Repeat for 5 generations.
5. Test the winner on unseen seeds (2001–2006) and on Monza.

It never looks inside a race; it only sees the final count of incidents and the lap times. Its bounds and reward weights are labelled ASSUMED in [`config/learn/crash_search.json`](config/learn/crash_search.json).

### 5. The pit-strategy learner (Lab): genuine reinforcement learning

[`env_pit.py`](src/parc/learn/env_pit.py), [`agents.py`](src/parc/learn/agents.py), [`train.py`](src/parc/learn/train.py)

```mermaid
flowchart LR
  S["<b>State</b><br/>laps left, tyre age,<br/>compound, rule met, SC"] --> A["<b>Action</b><br/>stay out, or pit for<br/>soft / medium / hard"]
  A --> R["<b>Reward</b><br/>minus the lap time;<br/>penalty for breaking the<br/>two-compound rule"]
  R --> U["<b>Update</b><br/>Q(s,a) ← Q(s,a) + α[r + γ·max Q(s′,a′) − Q(s,a)]"]
  U --> S
```

- One episode is one race, with one decision per lap. Tyre wear, pit loss and Safety Car timing are drawn at random and hidden from the agent, so it has to decide under uncertainty.
- **Q-learning** keeps a table of how good each action is in each situation. Exploration falls from 100% to 5% over the first 70% of training.
- **REINFORCE** learns the action probabilities directly (a softmax policy with a running baseline).
- It trains on seeds 0–999 and is graded on 200 unseen races (seeds from 1,000,000) against a hindsight-perfect oracle and a "pit at half distance" rule.

It is a **tabular** learner, not a neural network, and it learns in a **simplified 30-lap Lab race**, not in full-physics World races.

### 6. The strategy team (LLM): explains, never invents

Four roles, defined in [`docs/AGENTS.md`](docs/AGENTS.md) and built in [`src/parc/agent`](src/parc/agent). They run on a local model and learn nothing: their behaviour is fixed by playbooks.

```mermaid
flowchart LR
  Q["Your question<br/>+ knowledge cut (lap N)"] --> P1["<b>Team Principal</b><br/>intake, picks the playbook"]
  P1 --> E["<b>Race Engineer</b><br/>tyre_state · track_position<br/>pit_rejoin · pace_summary"]
  E --> PR["<b>Prediction Engineer</b><br/>event_risk · model_trust"]
  PR --> ST["<b>Strategist</b><br/>strategy_options"]
  ST --> CH["<b>Prediction Engineer</b><br/>sensitivity: what flips the call?"]
  CH --> P2["<b>Team Principal</b><br/>recommendation"]
  P2 --> H(("A person<br/>makes the call"))
```

- **The knowledge cut.** Every tool read takes a cut: at lap N nothing from lap N+1 onward can be seen, so a recommendation at lap N is the same whatever happens later.
- **Tools at fixed points.** Each agent owns its own tools, runs once in a fixed order, and may make at most two extra calls from its own tools. There is no agent-to-agent chat and no loop.
- **The number guard.** An agent never writes a number of its own; every number must come from a tool result. Text with an unsourced number gets one rewrite, then it is replaced by a template.

The Race Engineer, following the race at the cut, is the team's **tracking** role. Running this team on World races is milestone W8, which has **not started** yet.

---

## Results

All of these are model results and are labelled as such. Limits come first.

### World vs Lab on Catalunya (model against model)

The Lab's fast QSS solver drove a lap on the World's Catalunya geometry using the World's GGV envelope. We compared it with lap 2 of a World run (`w6-dbc5278ec7d46aca`: one fictional driver at an assumed pace of 1.0). Lap 2 was chosen before any result was seen.

| Quantity | Value |
|---|---|
| Lab QSS lap | 89.655 s |
| World lap 2 | 98.342 s |
| QSS − World | −8.687 s (−8.83 %) |
| Speed error, distance-weighted MAE / RMSE | 4.52 / 6.40 m/s |
| Largest speed gap | 21.98 m/s |
| Samples / dropped | 984 / 0 |
| Verdict | `NOT_REVIEWED` |

**Why they differ (recorded, not hidden):**

| Input | QSS / GGV | World |
|---|---|---|
| Where the envelope was measured | a flat pad | Catalunya |
| Fuel | 35 kg | 82.69 kg |
| Top speed | 80 m/s (the envelope's last point) | 85.421 m/s |
| Driver | steady-state limit sweep | AI driver with transient physics |
| Line | smoothed centreline | the World's driven line |

Geometry spacing (5 m) and curvature smoothing (60 m) are ASSUMED. Nothing was tuned to close the gap. This is a **model-to-model comparison, not validation** against a real car. What it shows is that two different models can be compared on matched, fingerprinted inputs, with the reasons they disagree recorded beside the numbers.

**Reproducibility.** Running it twice on one machine gives identical bytes. A second submission through the Rust platform on the HPC reproduced its artifact byte for byte. Across operating systems the numbers differ only by floating-point noise (at most 2.4e-8 m/s), so the artifact hash is platform-specific.

### Pit-strategy learner (EXPERIMENTAL, simplified Lab race)

200 unseen races, averaged over 4 training seeds. *Regret* is how many seconds slower the agent was than a hindsight-perfect strategy.

| Run | What changed | Q-learning regret | REINFORCE regret | Q beats "pit at half distance" |
|---|---|---|---|---|
| First try | 50,000 episodes | 55.6 s | 542.7 s (legal in only 50 % of races) | 0 % |
| Reward rescaled | reward `−(lap − reference)/10` | 22.1 s | 296.6 s | 18.3 % |
| Long run | Q-learning only, 300,000 episodes | **3.5 s** | dropped | **87.5 %** |

- With enough training, Q-learning got within about 3.5 s of the hindsight-perfect strategy and was legal in every race.
- REINFORCE never learned reliably, so the long run kept only Q-learning.
- Rescaling the reward was the fix that mattered: raw race times of about 2,800 s swamped the learning signal.

**Caveat:** this is graded by the same simplified model that trained it, so it shows that the method works, not that the strategy is right. A version calibrated on real races (fit on 2022–23, graded on 2024, never touching 2025) is queued on the HPC and so far has only partial data (`PRELIMINARY_PARTIAL_DATA`).

### Racecraft search

The CEM runs were done on the HPC. Their outputs aren't in this repository yet, so only the method is reported here.

### World health checks

- **2026 rules and energy (W2):** in full 58-lap, 12-car World races the rules audit found 0 violations, and the energy bookkeeping closes to within about 0.004 MJ over a race.
- **Full 12-car race gate (W3): FAIL.** The races run their full distance with all 12 drivers classified, but too many cars retire (on one seed, 2 finished and 10 retired), and the pit and race-control audits were not part of that run. This is the World's main open problem.

---

## Who this is for

We're not offering a pre-trained racing brain. We're offering a **controlled, repeatable racing environment** in which engineering systems can be tested.

- **Test your systems.** Connect a telemetry pipeline, a strategy engine or race-control logic to a simulation that behaves the same way every time for a given seed.
- **Develop agents.** Evaluate decision-making agents under identical conditions and measure their regret.
- **Build reduced models.** Fit fast models on World output and check them against the full simulator.
- **Integrate.** Submit typed runs to the platform's HTTP API and get results back with fingerprints and evidence labels.

---

## Rules the project holds itself to

1. **The simulator produces the numbers; the agents explain them.** Every number a user sees is tagged `MEASURED`, `INFERRED`, `MODELLED`, `CITED` or `ASSUMED`.
2. **No information from the future.** Every read takes a knowledge cut.
3. **Hindsight is labelled.** "What was known at the time" and "what we know now" are never mixed.
4. **Simulator output is always modelled**, and carries the caveat of the model that produced it.
5. **Fitting and grading never share data.** Circuits and seeds are split before any fit.
6. **A person makes the call.** The system proposes; the choice is stored.
7. **Decisions and outcomes, not people.** No driver or engineer is ever characterised.

The full list is in [`CLAUDE.md`](CLAUDE.md); decisions are in [`docs/DECISIONS.md`](docs/DECISIONS.md); the documents are mapped in [`docs/README.md`](docs/README.md).

---

## Run it yourself

```bash
# Python Lab (Python 3.11, uv)
uv sync --extra lab --extra optim --extra dev
make lab-verify          # lint, Lab tests, synthetic demo, architecture checks
make learn-verify        # tests for the RL learner and the racecraft search
```

```bash
# The World (Node 22+)
cd world && npm install && npm run dev
```

```bash
# Run platform (Rust 1.86+) and Halo Spark
make platform-verify
cd halo-spark && npm install && npm run dev   # http://127.0.0.1:4175
```

Without the platform running, Halo Spark shows the pinned recorded result and says so. [`docs/BUILD_AND_TEST.md`](docs/BUILD_AND_TEST.md) has the details.

## Host it live

The site, the World and Halo Spark all build to plain static files, so they can be hosted for free with no server. We recommend **Cloudflare Pages**: three projects from this one repository, each at its own address, rebuilt on every push. Netlify and Vercel work the same way.

In Cloudflare, go to *Workers & Pages → Create → Pages → Connect to Git*, pick this repository, and create one project per app:

| Project | Root directory | Build command | Output directory |
|---|---|---|---|
| Site | `site` | `npm ci && npm run build` | `dist` |
| World | `world` | `npm ci && npm run build` | `out` |
| Halo Spark | `halo-spark` | `npm ci && npm run build` | `dist` |

Then set these environment variables in each project, using the addresses Cloudflare gives you (for example `https://parc-ferme.pages.dev`), and redeploy:

| Project | Variable | Value |
|---|---|---|
| all three | `NODE_VERSION` | `22` |
| Site | `VITE_LINK_WORLD` | the World's address |
| Site | `VITE_LINK_HALO_SPARK` | Halo Spark's address |
| Site | `VITE_LINK_PIT_WALL` | the Pit Wall's address, if it is hosted |
| World | `NEXT_PUBLIC_HOSTED_CONTENT` | `1` (lists the hosted cars and circuits) |
| World | `NEXT_PUBLIC_SITE_URL` | the World's own address |
| Halo Spark | `VITE_LINK_SITE` | the site's address |

Without these variables, the links point at the local dev servers (`localhost`), which is what you want on your own machine.

**What works online:** the site; the World's driving, AI races and the recorded HPC replays; and Halo Spark with its pinned, hash-checked results. Live runs in Halo Spark need the Rust platform, which isn't hosted, so the page shows the recorded result and says so. The World's online leaderboard stays off unless `NEXT_PUBLIC_ONLINE_API` is set.

**GitHub Pages instead?** It works, but a repository gets one site, at `parth-rait.github.io/parc-ferme/`, so the three apps would have to share it as sub-folders. The World supports that (`NEXT_PUBLIC_BASE_PATH`); Halo Spark loads its data from root paths and would need changes first.

## Repository map

```
world/              the World: LibreCorsa fork (TypeScript) with Parc Fermé hooks for rules, race weekend, exports
src/parc/lab/       the Lab: QSS, ideal driver, energy, styles, race model
src/parc/learn/     RL pit learner, CEM racecraft search, real-data calibration
src/parc/world/     Python side of the World: exports, audits, gates, the QSS-vs-World comparison
src/parc/agent/     LLM strategy team: playbooks, routing, guards
src/parc/strategy/  StrategyBackend protocol and the baseline backend
src/parc/bridge/    Track B's backend for the real-vs-simulated bridge
platform/           Rust run platform: HTTP API, jobs, artifacts
halo-spark/         the workbench
site/               the project's front door
ui/, web/           Track A's Pit Wall Replay; Track B's cockpit
contracts/          JSON Schemas shared by the World and the Lab
docs/               design (HLD, LLD), decisions, agents, status
```

## Status

| Milestone | State |
|---|---|
| W0–W2: fork, exports, 2026 car and rules | built; rules audit clean |
| W3: race weekend, 12-car field | built; full-race gate fails on retirements |
| W4: circuit packs | Catalunya, Monza and Silverstone run in the World |
| W5: ideal driver | solver built; acceptance against the World under study |
| W6: strategy on World races | pilot runs |
| W7: styles, multi-lap tyre and energy | in progress |
| W8: agents on World races, cockpit | not started |
| W9: real-vs-simulated bridge | `StrategyBackend` implemented, opt-in |

Details: [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md).

## Credits and licences

- **World** is a fork of [LibreCorsa](https://github.com/KhazP/librecorsa) by KhazP, pinned at `70b4bf7` (MIT). No later upstream code is used.
- **2026 prototype car:** "F1 2026 concept" by Qvist Designs, AM26 steering wheel by DeX (CC BY 4.0), changed for the simulator.
- **RISE Motordrome** circuit (CC BY-NC-SA 4.0). While the World carries it, the World is **non-commercial**.
- **Halo Spark's hero car:** Ferrari F40 model by BlackSnow02 (CC BY 4.0), re-finished in bare metal.
- Full asset notices: [`world/ASSETS.md`](world/ASSETS.md) and [`world/UPSTREAM.md`](world/UPSTREAM.md).

World drivers and teams are fictional. This project is not affiliated with Formula 1, the FIA or any team.
