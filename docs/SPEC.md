# Parc Fermé: design

A mini F1 strategy team made of AI agents, built around a race simulator, with a person making the final call.

Since `docs/HLD.md` (2026-11-23) this strategy team is the race layer of a wider sim-versus-real system: a lap simulator and an energy lab compared with real telemetry. Those layers are specified in `docs/HLD.md` and `docs/LLD.md`; this file covers the race layer.

Since `docs/SIMULATION_ARCHITECTURE.md` (2026-11-25, `docs/DECISIONS.md` D13), the race layer is first fitted and graded on races from the World, a simulated 2026 world forked from LibreCorsa. There the counterfactual race can be run, so regret is exact. Every figure from the World is modelled, never measured. Real races follow in Part 2 (Track B's W9, over Track A's publication), and the World is the 3D view (D19). Track A's own replay, what-if and auditor product is specified in `PLAN_TRACK_A.md`, not here.

## Intent

A race team has to make strategy decisions with incomplete information: one stop or two, pit now or stay out, react to a safety car or not. Afterwards it has to work out which of its decisions were wrong and which were sound but unlucky. Parc Fermé does both. You ask it a question in plain language. A team of agents (team principal, race engineer, strategist, prediction engineer) works the problem with tools, shows its reasoning with charts and a 3D view of the track, and recommends an option. A person accepts or rejects it.

Why a simulator sits at the centre: every strategy question is a choice between alternatives, and the only way to compare alternatives that did not happen is to replay the race with a different choice. Without that, "this was a mistake" is an opinion.

## Who it is for

Strategy and race engineers at a team, and in particular smaller teams without a strategy department. Demonstrated on public Formula 1 timing data.

## What version one does

1. **Recommends a pit and tyre strategy** for a driver at any point in a dry race, using only what was known at that lap. It ranks the options by expected points and shows the spread of outcomes.
2. **Reviews past decisions.** For every pit stop, and every safety car a driver did not pit under, it compares what the team did with the alternatives, twice: with what was knowable at the time, and with hindsight. That gives four verdicts:

   | | Fine in hindsight | Costly in hindsight |
   |---|---|---|
   | **Sound at the time** | good call | unlucky |
   | **Poor at the time** | lucky | mistake |

   When the uncertainty in the model's parameters leaves either judgement undecided, the verdict is a fifth: **too close to call** (`docs/DECISIONS.md` D07).

3. **Says how far to trust itself.** Every answer carries how well the simulator reproduced past races and how well it predicted this race so far, and which assumptions would flip the recommendation.
4. **Works as a team.** The team principal takes the question and coordinates. The race engineer reports the state of the car and tyres. The prediction engineer reports risks and model trust, then stress-tests the plan. The strategist generates and simulates options. Each agent owns its own tools and works in a fixed order.
5. **Labels every number** as measured, inferred or modelled. The agents never produce a number themselves; a check rejects any answer containing one that did not come from a tool.
6. **Presents it visually.** A chat panel, the team's working shown step by step, strategy timelines, outcome distributions, a verdict chart, and a 3D track with every car placed where it was at the moment of the decision.
7. **Leaves the call to a person.** The recommendation is a proposal. The person's choice is recorded next to it.

## Approaches considered

- **A. Deep on one decision type (chosen).** Build the simulator and get dry-race pit and tyre decisions right, proven by replaying real races. Other topics become modules on the same simulator.
- **B. Wide and shallow.** Every topic present, answered from simple statistics. Rejected: with no way to replay an alternative, claims about mistakes cannot be tested.
- **C. Front end first.** A polished 3D site over data lookup. Rejected: least substance behind the most surface.

A was chosen because the simulator is what makes the agents more than role-play, and everything else plugs into it.

## Goals

- A lap-level race simulator whose accuracy is measured and reported, never assumed.
- Decision reviews that separate bad decisions from bad luck.
- No information from after the decision point ever reaches a recommendation. This is tested.
- Honest handling of rule eras: settings are tuned on 2023 and 2024, checked on 2025, and tested on 2026, the first year of new regulations.

## Non-goals for version one

Wet and mixed races, qualifying, sprint races, team orders, upgrade timing, energy management, radio, economics, rules and precedents, aerodynamic simulation. Each is a planned module; see the roadmap in `docs/archive/PLAN-2026-11-25.md`.

Lap simulation and energy deployment are no longer non-goals of the project: they are built as later phases (`docs/HLD.md` §8), outside the race layer's version one. Qualifying laps are used there as data; qualifying strategy stays a non-goal.

## Anti-goals

- Presenting a modelled number as a fact.
- Judging a decision using information the team could not have had.
- Tuning anything on the test year.
- Characterising a driver or engineer. The system describes decisions and outcomes.
- Deciding for the team.

## Limits to state openly

- Public data has no tyre temperatures, fuel loads, damage or setup. The simulator's tyre and fuel behaviour is fitted from lap times.
- Recommendations are scored by the same simulator that produced them. The defence is the simulator's measured accuracy on real races and agreement with decisions that are widely recognised as right or wrong.
- Each driver's available tyre sets are not public. New-set availability is assumed.
- OpenF1 data starts in 2023, so only one rule-era boundary (2025 to 2026) can be tested.
- Red-flagged and wet races are reported as unsupported in version one.
- Battery state is not public. For 2026 cars it is estimated: deployment inferred from telemetry, state of charge modelled. Neither is measured.

## Data

OpenF1 for sessions, laps, stints, pit stops, positions, intervals, race control, weather and car location, plus car data and per-driver location for Race and Qualifying (opt-in, one year at a time), fetched once into a frozen, hashed snapshot. TUMFTM track lines and TracingInsights 2026 come from pinned copies a person clones once. In Part 1, races and traces also come from the World, labelled modelled and never pooled with OpenF1 data. The running system does not use the network for data.

## What the builder decides

Private helper names, internal data structures, chart styling within the layout described in PLAN.md (W8) and the archived Tasks 19 and 20, and anything the plan marks as a default.
