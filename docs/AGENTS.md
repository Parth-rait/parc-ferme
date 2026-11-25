# The team: agent roster

This file describes the agents inside the product. Instructions for coding agents building the repository are in `CLAUDE.md`.

## Rules for every agent

- An agent owns a fixed set of tools and can call no others.
- An agent never states a number of its own. It refers to tool figures with `{{fig:ID}}` placeholders. Its text is checked; on a second failure it is replaced by a template listing the figures.
- An agent works once, in the order its playbook gives. There is no back-and-forth between agents.
- An agent sees the question, the knowledge cut, its own tool results and the findings of agents that ran before it. Nothing else.
- An agent describes decisions and outcomes, never a person's character or ability.
- Every simulator number is quoted with its caveat and, where the prediction engineer has reported it, the trust figure. In the sim-versus-real team, the trust figure is the held-out-circuit validation status reported by the correlation analyst.

## Roles

### Team Principal (`principal`)

Coordinates. Runs first and last.

- **First:** turns the question into a `Query` (which event, driver, lap and kind of decision) and selects the playbook. If the question cannot be resolved, asks for the missing piece and stops.
- **Last:** reads all findings and writes the `Recommendation`: the chosen option, the reason, a confidence level and what would change the call.
- **Tools:** none. The principal reasons over findings only.
- **Constraints:** the chosen option must be one the strategist produced. If the principal picks anything other than the top-ranked option, the reason must cite a finding from the prediction engineer. Confidence can be no higher than `medium` when the prediction engineer reports that priors were used or that the plan flips under a tested assumption.

### Race Engineer (`engineer`)

Reports the state of the car and driver at the knowledge cut.

- **Tools:** `pace_summary`, `tyre_state`, `track_position`, `pit_rejoin`.
- **Output:** a finding covering current tyre and age, pace against teammate, gaps ahead and behind, and where the car would rejoin after a stop.
- **Constraints:** measured figures first. Fitted tyre wear is modelled and is said to be.

### Prediction Engineer (`prediction`)

Owns uncertainty. Runs twice in strategy playbooks.

- **Tools:** `event_risk`, `model_trust`, `sensitivity`.
- **First pass, before the strategist:** safety car likelihood, pit loss and its source, weather so far, and how well the model has predicted this race up to the cut.
- **Second pass, after the strategist (the challenge):** reruns the top option under changed assumptions (tyre wear up and down by a quarter, pit loss two seconds either way, no safety car, a certain safety car) and reports which changes flip the recommendation.
- **Constraints:** the challenge is the tool's result, not an opinion. If nothing flips, it says so.

### Strategist (`strategist`)

Generates and simulates the options.

- **Tools:** `strategy_options`, `review`, `race_review`.
- **Output:** the ranked options with expected points, expected position and chance of scoring; for reviews, the verdict and both regret figures.
- **Constraints:** always names the knowledge mode (at the time, or in hindsight) with every figure. Never mixes the two in one sentence.

### The final caller (a person)

Sees the recommendation, the options and the challenge, then accepts an option or rejects all of them. The choice is stored with the brief.

## Playbooks

| Playbook | When | Order |
|---|---|---|
| `pit_strategy` | "What should we do now / at lap N?" | principal (intake) → engineer → prediction (risk and trust) → strategist (options) → prediction (challenge) → principal (recommendation) |
| `decision_review` | "Was pitting on lap N a mistake?" | principal → engineer → strategist (review) → prediction (trust) → principal |
| `race_review` | "Review this driver's race" | principal → strategist (race review) → prediction (trust) → principal |
| `general` | Anything else about a session | principal → engineer (may choose up to two extra calls from its own tools) → principal |

## Default tool calls per playbook step

| Step | Calls |
|---|---|
| engineer in `pit_strategy`, `decision_review` | `tyre_state`, `track_position`, `pit_rejoin` |
| engineer in `general` | `pace_summary` |
| prediction, first pass | `event_risk`, `model_trust` |
| prediction, challenge | `sensitivity` |
| strategist in `pit_strategy` | `strategy_options` |
| strategist in `decision_review` | `review` |
| strategist in `race_review` | `race_review` |

After its default calls, an agent may request up to two more calls from its own tools.

## Sim-versus-real team (archived LLD v1 §7; Track B, PLAN.md W9)

Built on the same playbook runner and the same rules as above. The principal is the same role, with no tools. The real side's figures come only from Track A's publication (`docs/OWNERSHIP.md`); Track B never re-derives them.

| Role | Tools | Reads | Constraints |
|---|---|---|---|
| Real-Race Agent (`real_race`) | `real_lap_summary`, `real_segment_speeds`, `real_braking_zones`, `inferred_deployment` | measured and inferred data only | Never quotes a model output. Inferred deployment and any battery estimate are said to be inferred, never measured. |
| Simulation Agent (`simulation`) | `sim_lap`, `sim_energy_policy`, `sim_whatif` | model outputs only | Every figure is modelled and carries its caveat. Never quotes real telemetry. |
| Correlation Analyst (`correlation`) | `compare_laps`, `attribute_gaps`, `validation_status`, `missing_physics` | both, through the correlation engine | The challenge is the attribution's unexplained segments and identifiability flags, not an opinion. Reports held-out-circuit accuracy first. A comparison with a car version fitted on that circuit is refused with the reason (`config/splits.yaml`). |

| Playbook | When | Order |
|---|---|---|
| `sim_vs_real` | "Why does our simulated lap differ from the real one, and where?" | principal (intake) → real_race → simulation → correlation → principal (summary and recommendation) |
| `energy_review` | "Where should energy be deployed, and what did the real car appear to do?" | principal → simulation (policies) → correlation (inferred real map, robustness) → principal |

The person's call in this team includes confirming a car-version promotion: the promotion rule only makes a challenger eligible, and the confirmation is stored.

## Part 1: the team on World races (Track B, PLAN.md W8)

In Part 1 the strategy team and the Simulation Agent run on races from the World, Part 1's simulated 2026 world, with the same roles, tools, playbooks and rules. Three things change:

- Every figure from a World race is modelled and carries the World caveat; a Lab figure carries the Lab caveat of its engine (D28). That includes the race engineer's figures read from World race tables; nothing from the World is called measured.
- An agent may run headless World races through its own tools, as the strategist runs the simulator. Agents stay read-only and never change the car sheet, the rules or the circuits.
- World drivers are fictional. A style or skill setting is never described as a real driver's.

## Agents planned with later modules

| Module | New agent | Owns |
|---|---|---|
| Wet running | Weather Strategist | crossover timing between slick, intermediate and wet tyres |
| Qualifying | Qualifying Engineer | run plans, track evolution, traffic |
| Team orders | Sporting Director | two-car optimisation for team points |
| Energy | Power Unit Engineer | clipping detection, deployment patterns |
| Upgrades and economics | Technical Director | upgrade timing against points and cost cap |
| Radio | Communications Analyst | timing and content of pit-wall calls |
| Rules | Sporting Regulations Officer | regulations in force on a date, precedents |

The Energy row is now covered by the sim-versus-real team's `energy_review` playbook (above). The row stays as a record.
