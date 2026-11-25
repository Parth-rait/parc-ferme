# WORLD_MODEL.md — Source-Audited Physics Specification

<badge>INCOMPLETE — do not treat as a verified model description</badge>

**Target source:** LibreCorsa at exact commit `70b4bf7`, plus separately reviewed Parc Fermé extensions.  
**Status:** Template only. Complete after the actual `world/` tree is populated and inspected.

## 0. Source identity and evidence

- Repository URL:
- Full commit SHA:
- Git tree hash:
- Licence file SHA-256:
- Asset inventory and per-asset licence references:
- Node/npm versions used for verification:
- `npm ci` output artifact:
- `npm run verify` output artifact:
- `race:headless` command and baseline output:

**Rule:** do not promote this document to verified while any subsystem equation, unit, update order or important clamp is inferred from README prose rather than source code.

## 1. Global simulation conventions

- Coordinate system and handedness:
- World frame axes and signs:
- Vehicle/body frame axes and signs:
- Rotation representation and Euler order/quaternion convention:
- SI conversion points:
- Fixed timestep:
- Substep count and order:
- Integration method per state:
- Determinism / RNG implementation:
- Collision timestep and broad-phase:

## 2. Rigid-body model

- Source files and symbols:
- State vector:
- Translational equations:
- Rotational equations:
- Inertia tensor and parameter source:
- Force/moment application points:
- Integrator and constraints:
- Unit tests and known omissions:

## 3. Suspension and chassis

- Source files and symbols:
- Geometry/hardpoints:
- Kinematic solution:
- Spring/damper/anti-roll equations:
- Load transfer and roll/pitch coupling:
- Numerical clamps and singularity handling:
- Tests:

## 4. Tyre model

- Source files and symbols:
- Longitudinal slip definition and sign:
- Lateral slip angle definition and sign:
- Peak/combined-slip force equation or lookup table:
- Load sensitivity:
- Relaxation model:
- Tread zones and heat flow:
- Carcass/gas thermal and pressure model:
- Wear evolution:
- Force saturation and invalid-state handling:
- Tests and calibration/assumption status of coefficients:

## 5. Aero model

- Source files and symbols:
- Front/rear wing maps:
- Floor/ground-effect map:
- Ride-height and pitch/roll/yaw dependence:
- Active-aero mode state machine:
- Transition time/lag:
- Dirty-air model:
- Forces and moments:
- Tests and data provenance:

## 6. Powertrain and energy

- ICE torque/power map:
- RPM/gear model:
- Drivetrain losses:
- MGU-K map and max torque/power:
- Battery usable capacity / state convention:
- Deployment/harvest logic:
- Rule interfaces and hard limits:
- Fuel mass/flow integration:
- Tests:

## 7. Brakes and differential

- Brake torque and bias:
- Thermal model:
- Cooling model:
- Differential equations/locking behaviour:
- Tests:

## 8. Driver and racecraft

- Line representation:
- Pure pursuit / yaw-rate or other controller equations:
- Target speed logic:
- Braking-point learning:
- Reaction time and skill model:
- Errors and stochastic events:
- Following/overtaking/defending/corner ownership:
- Contact/damage/penalties/blue flags:
- Tests:

## 9. Integrator update order

Write the exact per-substep sequence as pseudocode. Include which values are read before/after each subsystem updates and any one-frame delays. This section is critical for diagnosing thermal, contact and energy conservation bugs.

## 10. Race control and race-weekend extensions

For every Parc Fermé-added module record source file, state machine, inputs, outputs, event timing, reset behaviour, failure modes and tests:

- grid / start;
- full field / 22 cars;
- fuel and mass;
- pits / pit lane / tyre changes;
- tyre inventory and sporting legality;
- SC / VSC / restart;
- event-specific rules;
- result calculation and race completion.

## 11. Export contract

- Exporter source files:
- Table-to-source mapping:
- Trace sampling frequency and anti-aliasing/resampling method:
- g-g-v extraction procedure and context keys:
- JSON Schema version:
- hashes recorded:
- validation test results:

## 12. Verification record

| Test | Command | Commit/config/seed | Expected | Observed | Status |
|---|---|---|---|---|---|
| Upstream verify | | | all pass | | NOT RUN |
| Same-seed replay | | | identical / tolerance | | NOT RUN |
| 22-car full race | | | all entrants represented | | NOT RUN |
| Energy conservation | | | residual within tolerance | | NOT RUN |
| ERS cap sweep | | | zero violations | | NOT RUN |
| Pit / tyre inventory | | | no illegal set use | | NOT RUN |
| SC/VSC transition | | | valid state transitions | | NOT RUN |
| Export contract | | | schema and hash validation | | NOT RUN |
