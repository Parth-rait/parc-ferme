# Parc Fermé — Simulated World Overview

**Purpose:** Explain the complete simulated racing world that Track B builds in W0 to W8 (root `PLAN.md`; D13 to D40). This is a system map, not a claim that the pinned source has already been audited or modified; the source-traced specification is [`WORLD_MODEL.md`](WORLD_MODEL.md).

## 1. What the World represents

The World is a coherent simulated 2026 F1-like championship environment. It contains a car, tyres, powertrain, track geometry, fictional drivers, race control and stochastic race conditions. Its outputs follow from the model's own initial conditions and equations.

The target is a physically defensible baseline, not a replica of a real team's confidential vehicle. The World can calculate acceleration, lateral/longitudinal/vertical acceleration and derived g-loads because those values arise from its own simulated motion. It does not label them as real-car telemetry.

## 2. System map

```mermaid
flowchart TB
  TRACK[Track geometry / surface / weather]
  DRIVER[Driver controller / reference line / style]
  POWER[ICE + MGU-K + battery + fuel]
  TYRE[Tyres: slip, load, heat, pressure, wear]
  SUSP[Suspension + chassis + load transfer]
  AERO[Aero: floor, wings, active modes, dirty air]
  BRAKE[Brakes + thermal state]
  DIFF[Differential / drivetrain]
  BODY[6-DOF vehicle body]
  RACE[Racecraft: traffic, contact, damage]
  CONTROL[Race control: flags, SC/VSC, pits, penalties]
  OUT[Race state / traces / g-g-v / results]
  TRACK --> BODY
  DRIVER --> POWER
  DRIVER --> TYRE
  POWER --> BODY
  TYRE <--> SUSP
  SUSP <--> BODY
  AERO --> BODY
  BRAKE --> BODY
  DIFF --> BODY
  BODY <--> RACE
  CONTROL --> DRIVER
  CONTROL --> RACE
  RACE --> OUT
  BODY --> OUT
  TYRE --> OUT
  POWER --> OUT
```

## 3. Vehicle physics subsystems

The pinned LibreCorsa commit is described by its own documentation and by [`SIMULATION_ARCHITECTURE.md`](SIMULATION_ARCHITECTURE.md) as a 500 Hz fixed-step, 6-DOF physics engine with 4 substeps at 2 kHz. Those are **source claims to verify against the exact pinned source** before `WORLD_MODEL.md` is marked complete.

| Subsystem | State / variables to document | Mathematical role | World ownership |
|---|---|---|---|
| Rigid body | position, velocity, orientation, angular velocity, mass and inertia | Newton–Euler equations in body/world frames; coupled translational and rotational dynamics | World only |
| Suspension | wheel travel, velocity, wishbone geometry, spring/damper, anti-roll, hardpoints | Kinematics, forces, camber/toe/roll stiffness and load transfer | World only |
| Tyres | slip angle, slip ratio, normal load, relaxation state, tread/carcass/gas temperature, pressure, wear | Nonlinear tyre force law, combined-slip friction envelope and thermal/wear evolution | World only |
| Aero | ride height, front/rear wing states, floor map, mode, yaw, dirty-air factor | Speed-squared aero forces/moments, ground-effect sensitivity and mode transitions | World only |
| Powertrain | engine speed/torque map, gear, ratios, drivetrain efficiency, MGU-K state | Torque/power delivery, constraints, gear shift and traction coupling | World only |
| Energy store | state of charge/usable energy, deployment, harvest, temperature if modelled | Energy balance and rule-limited deployment/harvest | World only; Lab optimises schedule |
| Fuel | fuel mass and fuel-energy flow | Decreasing total mass and fuel-flow legality | World only |
| Brakes | brake torque, bias, temperature, cooling | Wheel torque, thermal fade/cooling and braking limit | World only |
| Differential | wheel torque split, slip/locking behaviour | Traction distribution under corner exit | World only |
| Controller | reference line, target speed, steering, throttle, brake, reaction and tracking error | Closed-loop reference tracking and driver-style deviations | World only |
| Racecraft | relative position, overlap, gaps, corner ownership and damage | Passing, defending, following, contact and penalties | World only |

### 3.1 Full-physics equations

The actual equations must be read from the exact source files and documented with code locations. The general Newton–Euler structure is:

\[
\sum \mathbf F = m\,\mathbf a,\qquad
\sum \mathbf M = \mathbf I\,\dot{\boldsymbol\omega}
+\boldsymbol\omega\times(\mathbf I\boldsymbol\omega).
\]

These are the governing identities, not a substitute for the World implementation. The actual coordinate frame, integration scheme, force application points, rotating inertias, suspension kinematics, tyre lookup functions and all clamps must be source-audited.

### 3.2 Tyres

LibreCorsa's documentation describes a Pacejka-style slip curve, combined slip on a friction ellipse, load sensitivity, relaxation, inner/middle/outer tread temperatures, carcass/gas temperatures, pressure and wear. `WORLD_MODEL.md` must identify the exact Magic Formula variant or lookup tables, coefficient units, normalisation, thermal update law and integration order. No coefficients are to be guessed from this overview.

### 3.3 Aero

LibreCorsa's documentation describes ride-height-sensitive wings/floor, dirty-air effects and active straight/cornering modes. Document each map's independent variables, interpolation/extrapolation rules, forces/moments, transition lag and the controller state that selects the mode.

### 3.4 G-force

Report acceleration in an explicit frame:

- inertial/world-frame acceleration;
- body-frame acceleration;
- specific force (accelerometer-like proper acceleration), if implemented.

These are not interchangeable. The sign convention, gravity removal/addition, filtering and sample timing must be documented. `lateral_g = a_lateral/g0` only after defining the lateral axis and whether the field is inertial acceleration or specific force. Store raw SI acceleration in the primary trace.

## 4. 2026 power unit and rules

The World implements the powertrain's physical state while a single dated configuration supplies its regulatory constraints. The Lab may choose a candidate energy schedule but does not become the powertrain authority.

Core state transitions:

- ICE power/torque constrained by engine speed and fuel-energy flow;
- MGU-K deployment constrained by machine maximum, torque, speed/mode curve and sector rule;
- harvesting constrained by machine and event rule;
- battery energy updated by deployment/harvest and bounded by the usable window;
- fuel mass decreased according to configured fuel energy flow and lower heating value;
- total vehicle mass updated from dry mass, nominal tyre mass and remaining fuel.

The current mathematical reference records the ERS-K curves, the 4 MJ store window, 8.5/7 MJ recharge cases and fuel flow restrictions. The exact event applicability and qualifying/low-grip exceptions must be verified against the dated regulation before production use. The 70 kg initial fuel figure is an illustrative target, not a universal regulation.

## 5. Tyre compounds and strategy inventory

The model contains five dry compound parameter sets, C1–C5, ordered by configured grip/wear/temperature behaviour. Each event nominates three compounds as hard/medium/soft. The values are modelled World parameters, not proprietary Pirelli compound data.

Each driver has a finite inventory of actual tyre sets. Every set has:

- unique set ID and compound;
- prior use / starting age;
- wear state and thermal state;
- allocated/available/fitted/retired status;
- run/lap history and provenance.

The Lab strategy search consumes this inventory. It cannot plan a fresh set unless one is available. World race control validates the plan; illegal plans are rejected rather than repaired.

## 6. Tracks and environment

A track pack defines the circuit geometry and environment:

- centreline and boundaries/widths;
- elevation, banking, kerbs and runoff, with evidence status per field;
- pit lane and pit entry/exit;
- sectors, speed traps and simulation-specific zones;
- surface and grip profile;
- weather, wind and temperature scenarios;
- coordinate system, lap direction and length.

Track generation starts from a permitted, pinned geometry source. The first benchmark set (D16) is RISE Motordrome (bring-up), Monza, Silverstone, Spa-Francorchamps, Catalunya and Red Bull Ring. Monaco remains out until permitted geometry and asset provenance is available. Generated layout length must be within 1% of official length and the AI must complete a clean lap.

## 7. Drivers and ideal control

The World contains fictional driver entities. A driver profile has:

- skill/tracking noise;
- reaction delay;
- braking-point variation;
- risk tolerance and racecraft preference;
- error/incident propensity;
- tyre/energy management style.

A style changes a mathematical objective or constraint, not an arbitrary lap-time offset. The ideal driver is an optimal-control solution, not an AI skill rating.

The Lab's three control layers are:

1. Free-trajectory quasi-steady optimal control on the World g-g-v envelope (2D first, 3D with elevation).
2. Multi-lap thermal/tyre/energy optimal control using reduced state transitions fitted from World experiments. The transient tyre state equations remain in World.
3. Full transient optimal control only if a measured tracking/consistency test proves the QSS reference insufficient.

The World follows the Lab's reference line/speed/energy schedule. Tracking error is measured; a local optimiser success code is not the final acceptance criterion.

## 8. Race weekend and race control

The World must include a complete dry-race weekend:

- 22-car grid / 11 teams;
- qualifying-derived or configured grid;
- full race distance and evolving fuel mass;
- pit entry, speed limit, stationary tyre change, exit and rejoin;
- finite tyre allocation and event-specific tyre rules;
- green/yellow/VSC/SC state machine and restart;
- traffic, overtaking, defending, blue flags, contact, damage and penalties;
- stochastic incidents and driver errors with explicit seed streams.

Red flags, wet race physics and unsupported special cases return `UNSUPPORTED` until explicitly implemented and tested. Do not claim version-one support for them merely because the data schema contains a `red` state.

## 9. Exported state and Lab feedback

World-to-Lab exports:

- lap, sector, pit, status, interval, grid and weather tables;
- high-rate time-series traces and separately versioned downsampled traces;
- per-track/car/tyre-state g-g-v envelope;
- controlled perturbation results for seconds-per-MJ, seconds per setup change and wear/temperature response;
- full run manifest with world/config hashes, seed and origin.

Lab-to-World inputs:

- ideal reference line and speed profile;
- energy schedule;
- legal pit/compound plan;
- optional style/control constraints.

Every incoming plan is revalidated by World. The World export is the evidence against which Lab predictions are checked.

## 10. What this overview does not claim

- It does not claim the pinned commit has been run; that is W0.
- It does not claim that every equation above is the exact upstream implementation.
- It does not claim a 22-car race, pit stop, SC/VSC or 2026 rule correction has already passed.
- It does not claim the model's G-force, tyre degradation or lap times match a real team's telemetry.
- It does not treat public lap-time plausibility as physical validation.
