# Parc Fermé simulation architecture (Part 1)

25 November 2026 · Parth Rait. Agreed the same day and recorded as D13 to D20 in `docs/DECISIONS.md`. Working copy: the Claude Doc "Parc Fermé simulation architecture (Part 1)" (https://claude.ai/artifact/YTDRS2wJW1trVGHQfeQ2sp). This file is the repository's copy; the last section lists what was settled when it was merged into the other documents.

**Status, 25 November 2026 (D21 to D40):** this is the record and research of D13 to D20. Where it differs, [`HLD.md`](HLD.md) v2, root `PLAN.md` (Track B, W0 to W9) and D21 to D40 win: the Lab's race engine is the Lab race surrogate, checked by World replays (D21); "Part A" is now Track A with its own plan (D22, D40); Part 2 is W9. The section "Settled since" at the end lists how its open items were closed.

## What Part 1 is

Part 1 builds a simulated 2026 F1 world whose lap times, tyre states and race results come from its own physics. It is judged on internal consistency, rule correctness and numerical soundness, not on matching telemetry. A simulated g-force is right when it follows from the simulated car, tyres, track and inputs; nobody claims it is a real car's.

- **Parth, Part 1 (simulation):** the World (a playable, physics-based race simulation) and the Lab (the ideal driver, fast lap models and the strategy engine). This is PLAN.md's B1, "simulation from first principles, needs no real telemetry".
- **Neeti, Part A (telemetry):** OpenF1 ingest, lap reconstruction and the deployment estimator, as PLAN.md already has it. It runs in parallel and does not block Part 1.
- **Part 2 (mapping):** set the World beside the real races and telemetry. That is PLAN.md's B2. It starts only once the Part 1 core runs and Part A has outputs.

A "perfect race" here means ideal drivers, each with a chosen style, on chosen circuits under the 2026 rules. One critical point: ideal drivers with no randomness give a processional race, decided by car pace alone, and then strategy has nothing to work on. So the World keeps stochastic race events (safety cars, virtual safety cars, incidents, driver errors by style). Strategy is the art of acting under that uncertainty.

One conflict to settle before building: `docs/HLD.md` section 1 says the system is "not a racing game". Part 1 as described here includes a playable world, so that line needs a decision (a D13) once you agree with this document. Settled by D13: HLD section 1 now allows a playable World.

## The LibreCorsa decision: fork it as the World

**Decision: fork LibreCorsa at commit `70b4bf7`, the last MIT commit, and make it the World.** No other open codebase gives a playable, physics-based F1 race. Rebuilding its 500 Hz vehicle model in Python would take years and add nothing. What it lacks is exactly what Parc Fermé adds: race weekends, strategy, rule-correct 2026 energy, F1 circuits and an ideal driver.

What its code contains, read from the reference copy (README, `docs/race-ai.md`, `src/lib/sim/`):

| Area | LibreCorsa at `70b4bf7` | Gap for Parc Fermé |
| --- | --- | --- |
| Vehicle | 500 Hz fixed step (4 × 2 kHz substeps), 6-DOF rigid body, double-wishbone suspension from hardpoints, limited-slip differential, thermal brakes | none for Part 1 |
| Tyres | Pacejka-style slip curve, combined slip on a friction ellipse, load sensitivity, relaxation, inner, middle and outer tread temperatures over a carcass, gas pressure, wear | soft, medium and hard only; Pirelli runs C1 to C5 |
| Aero | ride-height-sensitive wings and floor, dirty air behind other cars, Z-mode and X-mode | none |
| 2026 power unit | 350 kW MGU-K, 4 MJ store, Overtake Mode | ERS-K speed caps, race-sector cap and recharge reductions wrong or missing (MATHEMATICAL_MODEL.md section 10); 40 kg default race fuel against the 70 kg target |
| Driver AI | racing line per car class, optimised by pattern search on a quasi-steady model and checked on full physics; pure pursuit plus yaw-rate control; skill levels, reaction times, learned braking points | no ideal-driver optimal control, no driving styles beyond skill |
| Racecraft | following, passing, corner ownership, defending, blue flags, contact, damage, penalties | none for Part 1 |
| Race | standing start, 1 to 50 laps (5 by default), up to 11 AI cars, results | **no pit stops** (an AI tyre change is "an instant change, standing in for a pit stop"); **no safety car** (`overtaking-rules.ts`); no tyre allocation, no strategy |
| Circuits | 14 circuits and 2 hill climbs; F1 venues among them: Monaco, Red Bull Ring, Istanbul Park | most are third-party assets used with permission and hosted only; a clone carries just RISE Motordrome |
| Tests | `npm run verify` suites; the GT3 within −13 % to +17 % of MoTeC logs; the 2026 car checked against engineering ranges only | the 2026 car has no reference data, so our consistency tests matter |
| Headless | `race:headless`: full-physics AI races without rendering, faster than real time | speed not measured yet |

Three constraints come with the fork:

1. **Licence.** Upstream switched to AGPL-3.0 on 15 November 2026. Fork from `70b4bf7` and never merge newer upstream code.
2. **Assets.** 3D models and audio carry their own licences, for non-commercial use. The commit carries RISE Motordrome (CC BY-NC-SA 4.0) and the 2026 prototype's body (CC BY 4.0, Qvist Designs). Our `references/` copy left `public/` out, so the fork takes those two from the commit itself. The other circuits are not ours to use.
3. **The World is not the strategy engine.** Monte Carlo search needs thousands of races per decision, and a full-physics race takes far longer than a lap-model race. The Lab's fast models are fitted to the World and checked against it; the World has the last word.

## The architecture

**One definition of the car, the rules and the circuits; one transient physics, the World; the ideal driver and the fast models in the Lab, fitted to the World and checked against it.**

```
                         Shared definitions, read by both
          2026 car sheet · compounds C1 to C5 · dated rules · circuits · driver styles
                       |                                           |
                       v                                           v
 +---------------------------------------+        +---------------------------------------+
 | World · TypeScript, LibreCorsa fork   | race   | Lab · Python, PLAN.md codebase        |
 | 500 Hz 6-DOF car, thermal tyres, aero | tables,| Ideal driver: optimal line, speed,    |
 | AI drivers, racecraft, contact, damage| traces,|   energy                              |
 | New: pit stops, tyre sets, SC and VSC | g-g-v  | Fast lap solver on World g-g-v (D09)  |
 | New: 2026 rule corrections,           | -----> | Race model from World races (D01-D05) |
 |   F1 circuits                         | <----- | Strategy search and verdicts (D06-D08)|
 | Playable in 3D, and headless for      | lines, | Tests: invariants, oracles,           |
 |   batches                             | energy |   cross-solver                        |
 +---------------------------------------+ plans  +---------------------------------------+
                       ^                                           ^
               show and operate                           same schema and code
                       |                                           |
 +---------------------------------------+        +- - - - - - - - - - - - - - - - - - - -+
 | Agents and interface (B1.4)           |        | Part 2, later                         |
 | Explain and operate the World         |        | OpenF1 races and telemetry (Part A)   |
 | The World is the 3D view              |        | enter the same Lab code; B2 compares  |
 +---------------------------------------+        +- - - - - - - - - - - - - - - - - - - -+
```

The World is the truth; the Lab is fitted to it and checked against it. World to Lab: race tables, traces and the g-g-v envelope. Lab to World: reference lines, energy schedules and strategy plans.

Data leaves the World as the same race tables real data will use. The Lab sends back reference lines, energy schedules and strategy plans, and re-runs its best strategies in the World before trusting them. Part 2 plugs real races into the same Lab code.

## The ideal driver and driving styles

**The ideal driver is the solution of a minimum-lap-time optimal-control problem, and a driving style is the same problem with a different objective or constraint.** Styles are never lap-time offsets. This is the established method: Kelly and Sharp built an optimal-control method to emulate the ideal driver ([Vehicle System Dynamics, 2010](https://www.bohrium.com/paper-details/time-optimal-control-of-the-race-car-a-numerical-method-to-emulate-the-ideal-driver/811751932799483905-3912)). Perantoni and Limebeer optimised the driven line, the driver controls and the car set-up together for a Formula One car ([VSD 52(5), 2014](https://pure.uj.ac.za/en/publications/optimal-control-for-a-formula-one-car-with-variable-parameters/)).

The Lab builds it in three stages. Each stage is used only once the one before it works:

1. **Free-trajectory quasi-steady optimal control on the World's g-g-v envelope.** It chooses the line, speed, throttle, braking and energy deployment together. Veneri and Massaro introduced the method on g-g maps ([2019](https://www.research.unipd.it/handle/11577/3297111)), and Lovato and Massaro extended it to three-dimensional tracks with g-g-g maps ([2021](https://www.research.unipd.it/handle/11577/3375385)). Van den Eshof and colleagues solve a free-line problem with the powertrain in seconds ([arXiv 2511.13522](https://arxiv.org/abs/2511.13522)). Start in 2D and move to 3D once circuits carry elevation.
2. **Tyre-thermal and multi-lap optimal control,** so race pace trades this lap's speed against later tyre condition: Tremlett and Limebeer ([2016](https://ui.adsabs.harvard.edu/abs/2016VSD....54.1448T)), and West and Limebeer ([2022](https://repository.up.ac.za/items/574ea0b5-6f6d-4b91-8859-a55942b1cf14)).
3. **Transient optimal control on a full vehicle model,** only if a consistency test shows the quasi-steady driver missing something that matters.

| Style | Objective | What changes in the problem |
| --- | --- | --- |
| Qualifying | minimum lap time | fresh tyres, full energy use within the lap's limits |
| Race pace | minimum stint time | tyre wear and temperature as states; energy balanced over each lap |
| Tyre saving | minimum time with a wear limit | a cap on the tyres' wear rate or slip power |
| Energy saving | minimum time with a harvest target | lift-and-coast allowed; a recharge target per lap |
| Attack | close the gap ahead | Overtake Mode deployment (C5.2.8(ii)); a smaller braking margin |
| Defend | hold position | a line constraint into braking zones |

The World's AI already drives a racing line and speed targets read from each circuit's `track_data.json`. The Lab writes those targets from its solution, and the World drives them on full physics, as LibreCorsa's own line optimiser already does. A driver's personality (skill, reaction time, errors) is how closely the World's AI tracks the reference. The perfect driver tracks it exactly.

The optimal-control stack is CasADi with IPOPT. CasADi is LGPL-3.0 and IPOPT is under the Eclipse Public License, both fine for this project. IPOPT finds local optima on these non-convex problems, so a solution is called optimal only together with the check that the World drives it.

## Car, tyres, powertrain, energy and aero

**The World already has a richer car than anything we planned, so the work is correcting and completing it, not adding a second physics.** The transient tyre, suspension and aero models live in the World only. The point-mass and axle-car maths of MATHEMATICAL_MODEL.md section 4 become the Lab's reduced models and the checks run against the World, never a parallel car.

The corrections register starts from section 10 of the maths file, which already lists where LibreCorsa's 2026 car departs from the FIA text. In order:

1. **ERS-K speed caps (C5.2.8):** the normal curve (1800 − 5v kW below 340 km/h, 6900 − 20v from 340 to 345, zero from 345; the full table is in MATHEMATICAL_MODEL.md section 10), the Overtake curve (7100 − 20v below 355) and the 250 kW race-sector cap. LibreCorsa's taper gives 53.8 kW at 345 km/h where the rule gives zero.
2. **Recharge per lap (C5.2.10):** 8.5 MJ, the FIA's reduction to 7 MJ where it applies, and the qualifying limits.
3. **Fuel (C5.2.3 to C5.2.5):** fuel modelled as energy flow with its rpm and partial-load limits, and a race load near the 70 kg target, so mass falls over a race.
4. **Mass (C4.1):** 724 kg plus nominal tyre mass, without fuel.
5. **Compounds:** five dry compounds, C1 to C5, ordered in grip, wear rate and temperature window, with three nominated per event as hard, medium and soft. Their values are plausible choices, not Pirelli data.
6. **Wear over a race distance:** tuned so a stint length and a soft-versus-hard gap fall inside public ranges, a plausibility target fixed before any strategy result is seen.
7. **Energy policy:** the deployment and harvest schedule comes from the Lab's optimal-control solution per circuit and style, replacing the AI's fixed rules.

Each correction lands with a test that fails without it: the deployed power never exceeds the cap at any speed, the state of charge stays inside the 4 MJ window, and recharge per lap stays within its limit. A rule value sits in one dated, sourced file, never as a constant in code.

Not added: CFD, a new tyre model, a new suspension. Each would need a failing test that the existing World models cannot pass.

## Circuits

**F1 circuits come from our own track generator, fed by TUMFTM geometry, because LibreCorsa's F1 venues are other people's assets.** TUMFTM's racetrack-database (LGPL-3.0, 25 tracks, last changed 18 September 2021) gives a centreline with track widths for 16 of the 26 venues raced from 2023 to 2026 (investigation 03).

What TUMFTM lacks, and where each piece comes from:

| Piece | Source | Status |
| --- | --- | --- |
| Centreline and widths | TUMFTM | measured; a layout changed after 2021 fails the length check |
| Elevation | OpenF1 `location` z averaged over many laps, which surveys the track and maps nothing | derived; flat with a note where missing |
| Banking | not available | zero, stated |
| Kerbs and run-off | placed by rule at apexes and exits | approximate, stated |
| Pit lane | entry, exit and length from published circuit maps | static geometry |
| Sectors, speed traps | published circuit data | static geometry |

The generator writes the World's track format (`track_data.json` plus a collider mesh, as `docs/PORTING-TRACKS.md` describes) and keeps TUMFTM's licence notice with each circuit. Every circuit passes the same checks before use: the line closes, its length matches the official length within 1 %, and the World's AI completes a clean lap.

First benchmark set, chosen for physics coverage:

| Circuit | Why it is in the set |
| --- | --- |
| RISE Motordrome | ships with the fork; the bring-up circuit before the generator exists |
| Monza | low drag, top speed, energy-limited straights |
| Silverstone | sustained high-speed cornering, aero load, tyre load |
| Spa-Francorchamps | elevation, long full-throttle runs, energy |
| Catalunya | mixed corners; a 3D benchmark in Lovato and Massaro; TUMFTM may predate the 2023 final-sector change (unverified, the length check decides) |
| Red Bull Ring | short lap, traction zones, climbs; LibreCorsa's own version is a cross-check of the generator |

Monaco is not in TUMFTM and LibreCorsa's copy is a permission asset, so it waits for a source we can use.

## Race world and strategy

**The World runs the race; the Lab's existing race engine searches strategies on a fast model fitted to World races; the best candidates are then re-run in the World.** None of decisions D01 to D12 is lost. In Part 1 they run on World data, and in Part 2 the same code runs on real data.

What the World gains for a race weekend:

- a full grid (LibreCorsa allows up to 11 AI cars), full race distance, fuel load and mass falling over the race;
- a pit lane with entry, exit, the 80 km/h limit (60 km/h at Monaco), a stationary time and a tyre change;
- tyre sets per driver (2 hard, 3 medium, 8 soft; at most 13 dry sets used), the two-compound rule and the special event rules of D06;
- safety car and virtual safety car as race-control states: an SC leads a bunched field, a VSC holds delta times;
- each AI car following a strategy plan from the Lab (stop laps and compounds), re-planned at a neutralisation. Red flags stay out of version one.

How the existing decisions apply in the World:

| Decision | In Part 1 |
| --- | --- |
| D01 to D03, lap model | fitted on World laps; in the World the safety-car tyre and fuel weights are known, so D03's priors can be checked against truth |
| D04, pit loss | measured exactly: the World knows lane time and the bypassed track time |
| D05, passing | the probability model tuned on World races, the fixed rule as fallback |
| D06, legality | the same rule table, enforced by the World's race control |
| D07, five verdicts | applied to World decisions |
| D08, accuracy | stop-lap regret is exact: the World replays the same seed with the other strategy |

That last row is the main strength of simulation first. Against a real race, regret can only be estimated, but in the World the counterfactual race can be run. So the strategy engine is graded against true regret.

The search runs on two levels. The Lab's Monte Carlo ranks many strategies on the fitted model, then the top few are re-run in the World over several seeds. If the two disagree on the order, the fitted model is wrong for that race, and the report says so.

## How we know it is right without telemetry

**Five kinds of test, none of which needs a real lap.** Each one can fail, and each failure points at an equation or at code.

| Kind | Examples | What a failure means |
| --- | --- | --- |
| Invariants and rules | energy conserved through the powertrain and store; deployed power never above the C5.2.8 cap at any speed; state of charge inside 4 MJ; recharge per lap within its limit; same seed, same race; results independent of frame rate | a broken equation or a rule not enforced |
| Analytic oracles | steady skidpad against the g-g-v envelope; straight-line acceleration and braking distance against the quasi-steady solver; with traffic and noise off, the best stop lap against the closed forms of MATHEMATICAL_MODEL.md 3.8 | the solver and the model disagree |
| Metamorphic | more power is never slower on an unconstrained lap; more grip is never slower; a heavier car is never faster; changing one set-up value moves only what depends on it | an interaction is wired wrongly |
| Cross-solver | the ideal driver's lap against the World driving the same line; the Lab's fitted race model against World races on held-out seeds | the fast model is not a model of the World |
| Plausibility bands | public figures used only as sanity bands, never fitted: lateral g by speed (LibreCorsa uses 2.2 to 3.8 g at 120 km/h for a 2026 car), top speed, lap time against a published pole | the World is internally right but unlike F1; reported as "plausibility", never as validation |

The train/test question becomes simple in Part 1:

- **Physics needs no split.** The World computes its own truth, so every run is a test.
- **Anything fitted needs one.** The Lab's race model is fitted on one set of seeds and circuits and scored on others, and nothing scored is used to fit.
- **Tuning knobs are fixed first.** Wear rates set to plausibility bands are frozen before any strategy is scored.
- **The era rules wait for Part 2.** Tune on 2023–24, validate on 2025 and test once on 2026: those apply only to real data. In Part 1 the era is the 2026 world.

## What stays, what moves, what is dropped

**Nothing is dropped. One item is replaced to avoid a second 3D renderer, and a few things move later.** These are proposals until you agree; then each becomes a line in `docs/DECISIONS.md`, and the files change to match. Agreed on 25 November 2026: D13 to D20.

| Item | Proposal | Why |
| --- | --- | --- |
| `MATHEMATICAL_MODEL.md` (frozen) | stays | the reference for the Lab's reduced models and for the checks on the World; the World's own physics gets its own spec, `WORLD_MODEL.md`, written from the fork's code |
| D01 to D12 | stay | run on World data in Part 1 and on real data in Part 2 |
| PLAN.md Phase 0, Tasks 1 to 4 | stay, first | the shared foundation for both parts |
| PLAN.md Tasks 5 and 8 to 13 (race layer) | stay | they read World race tables first; the Task 5 synthetic race stays as the unit-test fixture |
| PLAN.md Tasks 6 to 6d, Part A | stay, Neeti, in parallel | unchanged |
| B1.1 physics core | moves | the Lab's quasi-steady solver (D09) runs on the World's g-g-v envelope; the point mass is the reduced model, not a second car |
| B1.2 energy lab | stays | its optimal-control policy becomes the World's deployment schedule; RL later |
| B1.3 race simulation | grows | the World's race weekend plus the Lab's fitted model and Monte Carlo |
| B1.4 agents and team | stays, after the core | they explain and operate the World |
| B2, sim against real | Part 2 | unchanged |
| HLD.md section 1, "not a racing game" | changes | Part 1 includes a playable World |
| PLAN.md Task 21, a 3D scene from primitives | replaced | the World is the 3D view; two renderers of one race would drift apart |
| Task 6b telemetry generator (D10) | stays | Neeti's test truth; the World's exported traces later become a richer one |
| Residual learner, RL, CFD, Formula E | later | each waits for a failing test that needs it |

## Build order

**Nine milestones in order, each closed by a gate that could fail; the Part 1 core is done at W6.** W7 and W8 deepen it, and Part 2 waits for both W6 and Part A's first outputs.

| Milestone | What it builds | Gate: what must pass |
| --- | --- | --- |
| W0 Foundations | PLAN.md Tasks 1–4; the fork builds; headless race on RISE | Same seed, same race; races per minute measured |
| W1 Exports | World writes Task 5 race tables, traces and the g-g-v | Task 5 schema tests pass on World output |
| W2 Rule-correct 2026 car | Corrections from section 10 of the maths file | No rule breach in a full race: caps, 4 MJ window, recharge per lap |
| W3 Race weekend | Full grid and distance, pit stops, tyre sets, SC and VSC | A full race with stops runs headless, with race control enforcing the rules |
| W4 F1 circuits | Track generator from TUMFTM; the benchmark circuits | Line closes, length within 1 %, and the AI drives a clean lap |
| W5 Ideal driver | Lap solver on World g-g-v; optimal line and speed | The World drives the optimal line within tolerance of its lap time |
| **W6 Strategy on World races** (Part 1 core) | PLAN.md Tasks 8–13 fitted on World races; true regret | The fitted model ranks strategies as the World does on held-out seeds |
| W7 Styles and energy | Driving styles, energy control, multi-lap tyre control | Styles keep their expected order, and the metamorphic tests pass |
| W8 Agents and interface | B1.4 on the World; the World is the 3D view | Every answer carries its source and the simulator caveat |

In parallel: Neeti, Part A (PLAN.md Part A, A1 to A7, which starts with Tasks 6 to 6d). Part 2 starts once W6 is done and Part A has its first outputs.

The first measurement in W0, full-physics races per minute, decides how much work the Lab's fitted model has to do in W6.

## Hooks for Part 2

**Part 2 needs no rewrite, because the World speaks the same formats as the real data from day one.** Five hooks, each built in Part 1:

1. **One race-table schema.** The World writes `laps`, `pits`, `status`, `intervals`, `grid` and `weather` exactly as Task 5 and Task 6 define them. The race layer then runs on World races or OpenF1 races unchanged.
2. **One trace format.** The World can export `car_data`- and `location`-shaped traces, downsampled to about 3.7 Hz with speed rounded to whole km/h. Neeti's reconstruction then runs on World traces whose truth is known, battery state included, which gives Part A the ground truth it can never get from real cars.
3. **One car sheet.** Part 2's calibration changes parameters in the same file the World reads, then re-runs the World.
4. **Provenance labels.** World outputs are `MODELLED`, real data `MEASURED` and estimates `INFERRED`, using the `Figure` provenance PLAN.md already defines.
5. **The split rules switch on with real data.** The era rule (CLAUDE.md invariant 5), the circuit split (invariant 13) and the leak rule (D11) apply from the first real lap, not before.

## Risks and critical points

**The largest risk is two versions of the car, one in TypeScript and one in Python, drifting apart.** The rule that prevents it: transient physics exists only in the World. The Lab takes its envelopes from the World and never keeps a tyre model of its own.

| Risk | What we do |
| --- | --- |
| Two physics sources drift apart | the Lab uses World-extracted envelopes; the cross-solver tests of the test section fail on drift |
| The World is too slow for Monte Carlo | measure headless race speed in the first milestone; the fitted Lab model does the search either way |
| Licences | fork only `70b4bf7`; never merge AGPL upstream; use only assets we hold a licence for; no team, F1 or Pirelli branding, as CLAUDE.md already requires |
| "Perfect" read as "real" | every World number is `MODELLED` and carries the simulator caveat; plausibility bands are never called validation |
| Processional races | stochastic safety cars, incidents and style-dependent errors stay on by default |
| Scope creep | an addition enters only with the test that fails without it; a fitted part also names its split |
| A large inherited codebase | keep Parc Fermé's changes in a few new modules (race weekend, rules, exports, strategy hook), with LibreCorsa's own `verify` suites green on every change |
| Local optima in optimal control | an optimal lap counts only once the World drives it and its time matches |

One open number decides how heavy the Lab's model must be: how many full-physics races per minute the World runs headless. Nobody has measured it for a full grid over a full distance, and LibreCorsa allows only 11 AI cars today. It is the first measurement of the build.

## Settled when merged into the repository (25 November 2026)

Each point below is how a gap or conflict between this document and the others was closed. The decisions are in `docs/DECISIONS.md`; the interfaces are in `docs/LLD.md` §3.3.

1. **Where the fork lives:** `world/` in this repository, with LibreCorsa's MIT `LICENSE` and the two asset licences kept inside it (Parth's choice). Nothing in `parc/` imports it; the Lab and the World meet through files and the World's headless command. The pinned copy in `references/librecorsa-mit/` stays read-only.
2. **The 3D car:** CLAUDE.md invariant 12 now allows the generic 2026 prototype body (CC BY 4.0, Qvist Designs, credited) in the World; still no team logos, liveries, sponsor marks or F1 branding, and LibreCorsa's livery folders are not carried (Parth's choice).
3. **One race simulator:** the World is the test world, not a second race simulator, so HLD decision 5 holds. The Lab's race engine (PLAN.md Tasks 10 to 13) is the only race simulator; in Part 1 the World plays the part real races play in Part 2.
4. **World data is modelled data:** a snapshot made from World races records `origin: world`; every figure read from it is `MODELLED` with the World caveat, including the figures the race engineer reads from World race tables; it is never pooled with OpenF1 data; and nothing fitted or tuned on World races tunes or chooses anything on real data (CLAUDE.md invariant 5).
5. **Hook 5, read with the invariants:** the era rule, the circuit split and D11's exemptions are rules about real data. Every read still takes a `Cut` on World data too (invariant 3) and the leak tests run on every change. Anything fitted on World races names its split of seeds and circuits before fitting and checks it with `check_disjoint` (PLAN.md Task 6d).
6. **Elevation:** "OpenF1 `location` z averaged over many laps" comes through Part A's published track models (A4), built only from sessions outside the comparison side, each carrying the sessions it came from as its cut (D11, LLD §2.1). Until they exist, circuits are flat with a note. Part 1 reads no raw telemetry.
7. **"Operate the World":** agents run headless World races through their own tools, as the strategist runs the simulator. They stay read-only (HLD §7) and never change the car sheet, the rules or the circuits.
8. **World drivers are fictional:** a style, skill, reaction-time or error setting is never assigned to or described as a real driver's (CLAUDE.md invariant 11).
9. **ERS-K normal curve:** MATHEMATICAL_MODEL.md section 10 has a third piece, 6900 − 20v kW from 340 to 345 km/h; item 1 of the corrections register now includes it.
10. **Node:** the fork uses Node 22 (LibreCorsa's `CONTRIBUTING.md` at `70b4bf7`); `web/` moves from Node 20 to a supported LTS (D33, D34).
11. **Links:** the CasADi and Ipopt links below point to their projects (the working copy linked other pages).
12. **Part A in the build order:** "Part A" means all of PLAN.md Part A (A1 to A7). W6's Task 9 still waits for Task 7 (Part A2), as rule 5 of PLAN.md's "Rules between the parts" says.

Still open:

- How `web/` shows the World (a link or an embedded page): set at W8.
- The World enforces a tyre-set allocation per driver, while the Lab's candidate strategies assume a new set is available (D06: no set inventory in version one). A plan the World's race control cannot run must be reported, never silently changed; how is set at W3.
- The file paths of the car sheet, the compounds and the driver styles: set when W1 and W2 are written.
- `docs/WORLD_MODEL.md`: written from the fork's code; no milestone is named for it yet.

Settled since (25 November 2026):

- How `web/` shows the World: still set at W8; the front end stays React (D34).
- Tyre-set allocation: Track B's strategy search receives each driver's actual sets, and the World rejects an illegal plan (D23); D06 still governs Track A's baseline.
- File paths: the 2026 rules bundle is `config/rules/2026/` (D27); the car sheet, compounds and driver styles are placed at W1 and W2.
- `docs/WORLD_MODEL.md`: a gated deliverable of W1 and W2 (D29).
- Item 12: W6 no longer waits for archived Task 7, because the World is a single 2026 era until W9 (PLAN.md section 9).

## Sources

Project files read for this plan: LibreCorsa at `70b4bf7` (`references/librecorsa-mit/`: `README.md`, `docs/race-ai.md`, `docs/physics/README.md`, `src/lib/sim/`, `scripts/optimize-racing-line.ts`, `scripts/race-headless.ts`), `references/REFERENCES.md`, `docs/MATHEMATICAL_MODEL.md` sections 4, 5, 7 and 10, `docs/HLD.md`, `PLAN.md`, `docs/DECISIONS.md`, `docs/RESEARCH_REGISTRY.md` and investigation 03. Journal details below come from publisher and repository listings.

- Kelly and Sharp, [Time-optimal control of the race car: a numerical method to emulate the ideal driver](https://www.bohrium.com/paper-details/time-optimal-control-of-the-race-car-a-numerical-method-to-emulate-the-ideal-driver/811751932799483905-3912), Vehicle System Dynamics, 2010, DOI 10.1080/00423110903514236
- Perantoni and Limebeer, [Optimal control for a Formula One car with variable parameters](https://pure.uj.ac.za/en/publications/optimal-control-for-a-formula-one-car-with-variable-parameters/), Vehicle System Dynamics 52(5), 653–678, 2014
- Limebeer, Perantoni and Rao, [Optimal control of Formula One car energy recovery systems](https://ora.ox.ac.uk/objects/uuid:db0437cc-0b4f-495d-96d5-524ea4bfda5e), International Journal of Control 87(10), 2065–2080, 2014
- Massaro and Limebeer, [Minimum-lap-time optimization and simulation](https://research.unipd.it/bitstream/11577/3389257/5/2021%20-%20Minimum-lap-time%20optimization%20and%20simulation%20PP.pdf), Vehicle System Dynamics, 2021
- Veneri and Massaro, [A free-trajectory quasi-steady-state optimal-control method for minimum lap-time of race vehicles](https://www.research.unipd.it/handle/11577/3297111), 2019
- Lovato and Massaro, [A three-dimensional free-trajectory quasi-steady-state optimal-control method for minimum-lap-time of race vehicles](https://www.research.unipd.it/handle/11577/3375385), 2021
- van den Eshof, van Kampen and Salazar, [A Computationally Efficient Framework for Free-trajectory Minimum-lap-time Optimization of Racing Cars](https://arxiv.org/abs/2511.13522), arXiv 2511.13522
- Tremlett and Limebeer, [Optimal tyre usage for a Formula One car](https://ui.adsabs.harvard.edu/abs/2016VSD....54.1448T), Vehicle System Dynamics 54(10), 2016
- West and Limebeer, [Optimal tyre management for a high-performance race car](https://repository.up.ac.za/items/574ea0b5-6f6d-4b91-8859-a55942b1cf14), Vehicle System Dynamics 60(1), 2022
- [TUMFTM global_racetrajectory_optimization](https://github.com/TUMFTM/global_racetrajectory_optimization), LGPL-3.0: shortest path, minimum curvature, minimum time and minimum time with powertrain
- [CasADi](https://web.casadi.org/), LGPL-3.0; [Ipopt](https://github.com/coin-or/Ipopt), Eclipse Public License
