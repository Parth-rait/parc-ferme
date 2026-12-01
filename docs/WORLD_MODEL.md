# WORLD_MODEL.md — Source-Audited Physics Specification

<badge>INCOMPLETE — status PARTIAL: audited paths are source-traced; anything marked UNVERIFIED is not a verified model description</badge>

Written in W1 (tasks W1-c and W1-j) from the pinned snapshot (`world/UPSTREAM.json`: LibreCorsa `70b4bf7`) and the W1 results: the tyre thermal investigation, the measured g-g-v envelope, the energy ledger conventions and their reconciliation on real exports, the three clocks, and what the exporter can read. Accepted by the owner on 2026-11-26 with status PARTIAL.

**Status: PARTIAL, much further than the template.** Sections are source-traced where stated. Anything not read line by line, or not confirmed by a run, is marked `UNVERIFIED`. The model is large (about 38 000 lines under `src/lib/sim`; `VehiclePhysics.ts` alone is 3 956 lines), so this text audits the paths that decide a race lap (tyre force, tyre heat and wear, map aero, powertrain and ERS, timing, the AI driver, race control) and lists the rest. Measurements that come from scratch probes (outside the repository) are labelled "scratch probe" with their command; measurements a repository test or fixture reproduces cite that test.

Citation form: `path:line`, relative to `world/`. Short names used below:

| Short | File |
|---|---|
| VP | `src/lib/sim/f12026-car/VehiclePhysics.ts` |
| CS | `src/lib/sim/f12026-car/F12026CarSim.ts` |
| CFG | `src/lib/sim/f12026-car/F12026CarConfig.ts` (the `f12026-car` data) |
| LC | `src/lib/sim/f12026-car/Lc26Config.ts` + `Lc26Tune.ts` (the `lc26` data) |
| LD | `src/lib/sim/lc26-data.ts` |
| AO | `src/lib/sim/ai-opponents.ts` |
| RS | `src/lib/sim/race-session.ts` |

## Differences between the authors' description and the code (read these first)

| PLAN.md §1 / package.json says | The code does | Evidence |
|---|---|---|
| "6-degree-of-freedom car at 500 Hz" | Three clocks (table in section 1) and a per-frame telemetry copy. Field loop 1/120 s. Controllers, aids, gear logic, DRS logic, tyre heat, wear, brake heat, pressure and the output telemetry at 500 Hz (`FIXED_DT = 0.002`). The force loop (suspension, tyre force, drivetrain solve, ERS decision and store update, aero, integration) at 2 kHz (`SUBSTEPS = 4`, h = 0.5 ms). Telemetry copied once per 1/120 s frame. So the ERS store is updated at 2 kHz, not 500 Hz. | VP:906-907, 2190-2228, 2703; CS:563-565, 1631-1636, 1729-1730; `scripts/parc/race-canonical.ts:188-192` |
| "thermal tyres (slip, load, tread and carcass temperature, pressure, wear)" | Heat is a 3-band (inner/middle/outer) x 2-node (surface, core) network per tyre. Pressure is not a state: it is recomputed each 500 Hz step from core temperature by the constant-volume ideal-gas law from the cold pressure; there is no leak, no pressure dynamics. | VP:3637-3800 (esp. 3798); `src/lib/sim/tyre-pressure.ts:9-11` |
| Tyre force "model" | The F1 compounds use the brush family (`curve: 'brush'`), not the magic-formula family the config type also carries. | CFG:1590 (`curve: 'brush'`); VP:2530-2537 |
| Compounds with wear | The F1 compounds define no `wear` curve, so wear uses the generic formula, not a compound-specific wear-out distance. | CFG:1563-1676 (no `wear` key); LC (no `wear` key); VP:3726-3732 |
| One car | Two car profiles run on the same engine with different ERS numbers: `f12026-car` (CFG) and `lc26` (LC, LD). `race-headless` and `race-canonical` default to `lc26`; the Python adapter allowlists only `f12026-car`. | `scripts/race-headless.ts:51`; `scripts/parc/race-canonical.ts:109`; `src/parc/world/adapter.py:24` (W0-d map) |
| g-g-v data | The AI's committed `GGV_TABLES` is 1-D in speed, assumes a friction ellipse for combined demand, and its `f12026-car` row differs from a same-code re-measure by up to 16 percent (drive) and 5 percent (lateral); see section 11 and `tests/world/fixtures/ggv/ggv_vs_builtin.json`. | `src/lib/sim/ai/ggv.ts:27-35`; `src/lib/sim/ai/speed-plan.ts:37-45`; `tests/world/fixtures/ggv/ggv_vs_builtin.json` |
| "Tyres settle near 100 C" (verify suite comment) | A config comment, not a test assertion, and about the carcass. The reported tyre temperature is `0.6 surface + 0.4 core`; the tread surface runs about 70 C. See section 4. | `F12026CarConfig.ts:1623-1625`; `F12026CarSim.ts:2580`; `scripts/verify-tyre-thermal.ts:146-148` |
| "500 Hz" | Three clocks: 2 kHz force loop, 500 Hz controllers and thermal, 120 Hz field. See section 1. | `VehiclePhysics.ts:906-907`; `F12026CarSim.ts:563-565` |
| "playable", pits | `track_data.json` has a `pitLane` (entry s 5086, exit s 346, 121-point centreline) for the RISE short layout, but no simulation code reads it. | `public/tracks/rwanda_official_short/track_data.json`; only `scripts/verify-rwanda-official.ts:130,305` reads it |

---

## 0. Source identity and evidence

- Repository URL: `https://github.com/KhazP/librecorsa` (`world/UPSTREAM.json`).
- Full commit SHA: `70b4bf7fb42e410c91782687f49af1bb3ae0161b`; tree `4b4fb30a6fa977159ebadaa29649ae8870bd1d42`; commit date 2026-11-15T15:15:30+03:00 (`world/UPSTREAM.json`).
- Licence file SHA-256: `9cd9d2689f1e611318bb0aa0e1715cf4236aada0a1c047b81c1ec3e54228289f` (MIT at the pinned SHA; the next commit relicenses to AGPL-3.0 and must never be taken) (`world/UPSTREAM.json`).
- Asset inventory: `world/ASSETS.md`, `world/MANIFEST.sha256` (not audited here).
- Node used for probes: v22.23.3. `three` pinned 0.187.0 (`world/package.json`).
- `npm run verify` (`world/scripts/run-verify.mjs`: every `scripts/verify-*.ts` except the slow `verify-driver-laps.ts`): recorded in `.parc/gates/W0.json` (gate W0, 2026-11-26, "PASSED with owner-accepted exceptions"): 89 suites run individually, 87 pass, including `verify-tyre-thermal` (449.7 s) and `verify-setup-sheet` (2 493 s), both re-run without a time limit after a 300 s harness timeout. `verify-bank-layers.ts` and `verify-car-sounds.ts` fail because the car sound pack is excluded by licence (D41); the owner chose to leave that for now. A fresh run on the current tree is UNVERIFIED.
- `race:headless` baseline: the Parc Fermé runner `scripts/parc/race-canonical.ts` replaces it (it repeats `race-headless.ts`'s glue; `scripts/parc/verify-race-canonical.ts` fails if the glue drifts). Seed 1, 1 lap, 2 cars, `rwanda_official_short`, `f12026-car`, damage off: race hash `sha256:dcad55fe00f2b64216a5a1773ec77a11659a43218f5773c57b5319bb435c3d1f`, reproduced by the exporter (`verify-race-export.ts`) and by `tests/world/test_export_engine.py::test_real_world_export_end_to_end`.
- Scratch probes (not in the repository) are cited as "scratch probe" with their command; the tyre ones are in the W1-g report directory, the energy ones are `tests/world/test_energy_reconcile.py` plus its real-export run.

---

## 1. Global simulation conventions

**Frames and axes.** Right-handed three.js world: +y up, the car's forward is +z, so +x is to the car's left (`scripts/lib/flat-track.ts:18-19` "Right-hand side of a car heading +Z is -X"; VP:2670 comment "body +X is inboard on the right"). Steering input is positive to the right and is converted to a negative rotation about +y: `cmdSteerRad = -steer * maxSteerRad` (VP:1810, 2295, 2377). Adapter-level telemetry uses yaw rate positive right and lateral velocity positive left (`scripts/lib/handling-tests.ts:55-57`). Track lateral offset is positive right (`src/lib/sim/simulator-car.ts:97`).

**Wheel order.** Physics `wheels[]` = LF, RF, LR, RR (VP:281, 1287). The adapter's own per-wheel array is in a different order, FR, FL, RR, RL, through `VF_ORDER = [1, 0, 3, 2]` (CS:603-604, 2318, 2348). The order of the telemetry tyre arrays (`tireTempsC`, `tireWearPct`) is documented as FL, FR, RL, RR in `src/types/f1.ts:400-401` but the `quad` helper that fills them was not read: UNVERIFIED (as in the W0-d map). A consumer must not assume one order across physics, adapter and telemetry.

**Rotation.** three.js quaternion, integrated with the first-order form q += 0.5 * (omega, 0) q, then normalised, once per 0.5 ms sub-step (VP:2752-2757). Angular velocity is stored in world axes and moved to body axes for the Euler equations (VP:2730-2750).

**Units.** SI inside the engine: m, s, kg, N, Nm, W, J, rad, rad/s. Exceptions that matter to the Lab: tyre and brake temperatures in deg C; tyre pressure in psi (gauge, `pressurePsi`, `coldPressurePsi`, VP:3798); speed axes of the ERS maps in km/h (`deployVsSpeed`, CFG:1146-1167); rpm for engine curves; energy in J (`ersEnergyJ`, `lapDeployJ`, `lapHarvestJ`, VP:973-975), power telemetry in kW (`mgukPowerKw`, CS:2552); lap times in ms in `AiFieldReport` (race-session `lastLapMs`, W0-d map section 3); fuel in kg; wear 0..1 in state, integer percent in telemetry. Ambient 27 deg C is a constant (CS:573); track temperature is `baseTrackTempC` plus a per-sector delta (`src/lib/sim/track-evolution.ts`, UNVERIFIED value).

**Timestep and the three clocks.** The field loop DT = 1/120 s (`scripts/race-headless.ts:61`, `scripts/parc/race-canonical.ts:137`). `F12026CarSim.step(dt)` accumulates dt, capped at 0.25 s, and runs whole 2 ms control ticks, carrying the remainder (CS:1631-1636). Each tick is one `VehiclePhysics.step(0.002)`, which has its own accumulator capped at 0.1 s and runs `outerStep` per 2 ms (VP:1801-1823). So one 1/120 s frame is 4 or 5 outer steps (4.17 on average). Three clocks matter, and what each updates is fixed by the code:

| Clock | Rate | Step | What runs on it | Source |
|---|---|---|---|---|
| Force loop | 2 kHz | h = 0.5 ms (`SUBSTEPS = 4` per outer step) | suspension, tyre force and slip relaxation, drivetrain solve, MGU-K decision and store update, map aero, wall contact, integration of body, wheels and hubs | VP:906-907, 2190-2228, 2272-2762, 3421-3439 |
| Controllers and thermal | 500 Hz | 2 ms (`FIXED_DT`) | the autopilot (reads the previous tick), traction control and ABS, gear logic, DRS and Straight Mode logic, the per-lap energy reset test (`updateDrs`), turbo boost, tyre heat, wear, pressure, brake disc heat, output telemetry fields | VP:2136-2139, 2190-2220 (`updateThermal` at 3637), CS:563-565 |
| Field | 120 Hz | 1/120 s | race clock and lap counting, car-to-car contact, traffic planning, race control, the exporter's samples; `telemetry` is copied once per frame | AO:1113-1172; CS:1612-1731; `scripts/parc/race-canonical.ts:188-192` |

`verify-fixed-tick.ts` holds that the result does not depend on how frames are cut; `verify-step-convergence.ts` holds that 1, 2 and 4 kHz force loops agree within a per cent or two (its own header). Consequence for every reader: a quantity that changes at 2 kHz (store energy, tyre force) is seen at most once per 1/120 s (about 16 sub-steps apart) with no anti-alias filter; a 500 Hz quantity (tyre temperature) is a sample of its latest 2 ms step. Nothing at 500 Hz or 2 kHz is recorded anywhere in the pinned code except the steering torque sub-frame buffer (`ffbSubframeSamples`, VP:2222-2229).

**Integration method per state.**
- Body position and linear velocity: semi-implicit (symplectic) Euler on the 0.5 ms sub-step: velocity from this sub-step's force, then position from the new velocity (VP:2720-2725).
- Angular velocity: explicit Euler on omega-dot = I^-1 (tau - omega x (I omega + h_wheels)), I diagonal in the body frame, with the wheels' spin angular momentum h included (VP:2729-2750).
- Wheel spin, engine speed, clutch, differential, brakes: an 8-iteration sequential-impulse solve (`SOLVER_ITERATIONS = 8`, VP:162, 3339-3380), with compliant half-shafts as soft constraints (VP:3249-3300).
- Hub vertical motion: explicit Euler on the unsprung mass (VP:2688-2690, `hubVy`, `hubY`).
- Tyre carcass slip: implicit (backward Euler) relaxation, `slip_{k+1} = (slip_k + h * v_slip / L) / (1 + h * |vx| / L)` (VP:2447-2448).
- Tyre heat, wear, brake disc heat: explicit Euler at 2 ms (VP:3637-3820).
- Aero force lag, turbo boost, throttle-plate (air path) lag: first-order filters (VP:3592-3595, 2211-2216, 3012-3016).

**Determinism and RNG.** One seed feeds the field generator, a per-car generator `seed ^ hashString(code)`, the damage generator and the grid generator `seed ^ 0x9e3779b9` (AO:1012-1062, 1092-1110; W0-d map section 1). The physics itself draws no random numbers; `Math.random` is read only by three.js UUID generation (`scripts/parc/determinism-audit.json`). Probe 6 repeated one ramp twice and got identical values to six decimals, and `scripts/parc/verify-race-canonical.ts` checks race hashes.

**Collision timestep and broad-phase.** Wall contact is resolved inside each 0.5 ms sub-step by `applyWallContacts` (VP:2761, 2853). Car-to-car contact is resolved once per field frame (1/120 s) in `AiOpponentField.resolveContacts` (AO:1163, 1877). The broad-phase of the pairwise contacts is UNVERIFIED (the W0-d map notes slot packing `lower x 256 + higher`).

**Clamps (global).** Pedals 0..1 (CS:1617-1618); non-finite dt returns (CS:1613); a blown-up state (speed over 200 m/s or spin over 40 rad/s) is put back stopped (VP:189-190; CS `recoverIfLost`); slip ratio and tan(slip angle) each clamped to [-5, 5] (VP:2449-2450); settle and ground probe constants (VP:171-200).

**Tests:** `verify-fixed-tick.ts`, `verify-step-convergence.ts` (1, 2 and 4 kHz force loop must agree within a per cent or two, its own header), `verify-f12026-car.ts`, `verify-settle-memo.ts`.

---

## 2. Rigid-body model

- **Source:** `VehiclePhysics` class, VP:905; `substep` VP:2272-2762; `applyInverseInertia`, `applyImpulseAt` VP:2765-2790.
- **State:** position `position` (m, world), `quaternion`, linear `velocity` (m/s world), `angularVelocity` (rad/s world), per-wheel `omega`, `hubY`, `hubVy`, `compression`, plus `engineOmega`, `fuelKg`, `totalMassKg`, `sprungMassKg` (VP:959-962, 906-980).
- **Translational equations:** sum of tyre contact forces (applied at the contact patch), link/suspension force at each hardpoint, aero forces at the axles, drag at the centre, plate contact, wall contact; gravity acts on the sprung mass only: `dv_xz = F_xz / m_total * h`, `dv_y = F_y / m_sprung * h` (VP:2720-2722). The unsprung masses (29 kg front, 33 kg rear per corner, CFG:1753-1754) are separate hub states.
- **Rotational equations:** as section 1. The fuel's weight acts at the tank (`fuelTank`), adding a moment about the centre of gravity (VP:2714-2719). Inertia scales with total mass: `I = I_dry * (m_total / m_dry)` (VP:1899-1906).
- **Inertia:** an equivalent uniform box, pitch `f1Box(0.63, 3.608)`, roll `f1Box(0.88, 0.63)`, yaw `f1Box(0.88, 3.608)` with `f1Box(a,b) = M/12 (a^2 + b^2)` and M = 769 kg (CFG:1735, 1737, 1751). `f12026-car`: mass 769 kg with driver and no fuel, front weight fraction 0.455, wheelbase 3.382 m, track 1.56 / 1.461 m, CG height 0.27 m (CFG:1744-1749). `lc26`: 768 kg (LD:396, LC:534-560). Fuel is on top: 35 kg default for both profiles on the field path (see section 6).
- **Force/moment points:** tyre force at the contact point `_p`, suspension at `hardpointWorld`, aero at the axle points (`addForceAt`, VP:2238-2247).
- **Constraints:** step-climb for kerbs, plank skid contact, wall impulses with restitution 0.2 and friction 0.5 (VP:252-279).
- **Tests:** `verify-f12026-car.ts` (static, straight, braking, cornering, plank, walls), `verify-wall-contact.ts`, `verify-step-convergence.ts`.
- **Known omissions / UNVERIFIED:** the inertia is a box fit, not a measured tensor (CFG:1750 comment); the `lc26` tuned inertia and mass split were not read.

---

## 3. Suspension and chassis

- **Source:** suspension block VP:2322-2361; kinematics `solveAxleKinematics3D` in `src/lib/sim/suspension-kinematics.ts` (721 lines, UNVERIFIED beyond its use at VP:2288-2310); data `F12026_SUSPENSIONS` CFG:1313-1393.
- **Geometry:** double wishbone, pull-rod, hardpoint tables per axle (CFG:1313-1380), solved in 3-D each sub-step with steering rack (`frontKin`, `rearKin`, VP:2288-2310).
- **Spring and damper equations (as implemented).** Per corner force on the body, positive up: `F = springForce(preload + x) + bumpstop(x) + droopstop(x) + damper(v)`. `springForce` is a main rate in series with an optional helper that goes coil-bound (VP:611-620); bump stop `F = k_b (x - range) + k_p (x - range)^2` past its range, plus a hard stop; droop stop `-(1e6 * excess + 3000 * rebound speed)` (VP:2326-2331, 194-195). Dampers are two-stage with a knee at 0.05 m/s (`damperForce`, VP:633-636, 2332; CFG:1360-1375). Anti-roll: `F_arb = k_arb (x_L - x_R)` plus roll damper, added to left and subtracted from right (VP:2336-2340). Heave spring, packer and heave damper in parallel on each axle (VP:2341-2351). A pitch damper acts on the pitch velocity (VP:2352-2354).
- **Parameters, `f12026-car` (CFG):** wheel rate 160 000 N/m front, 140 000 rear (CFG:1317, 1342); heave rate 250 000 / 120 000 N/m (CFG:1319, 1343); ARB 120 000 / 45 000 N/m (CFG:1323, 1347); static camber -3.6 / -1.4 deg (CFG:1315, 1340); bump-stop range 31 / 53 mm (CFG:1320, 1344); damper slow bump 5 000 / 7 000 N s/m (CFG:1363, 1370). `lc26` replaces these with its own tune (`Lc26Tune.ts`, header comment lines 1-60, UNVERIFIED in detail).
- **Load transfer and roll/pitch coupling:** not written as a separate model; it emerges from the link forces, the roll-centre geometry and the tyre forces transmitted "across at the contact patch... and up/down as the links' jacking force" (VP:2658-2688 comment and code).
- **Clamps:** `LOW_SPEED_DAMPING = 0.3`, `LOW_SPEED_FADE_MS = 4` (VP:197-198); tyre vertical load `fz = max(0, k_v * delta - c_v * v_n)` (VP:2388-2392); wheel `rollingRadius >= 0.2` (VP:2395).
- **Tests:** `verify-f12026-car.ts` sections 4 to 5 (suspension, heave gating, kerbs), `verify-step-convergence.ts`, `verify-lc26-tuned.ts`.

---

## 4. Tyre model

**State per wheel** (`WheelState`, VP:355-471): `slipRatio`, `tanSlipAngle` (relaxed), `fz` (N), `bandTempsC[3]` (tread surface), `bandCoreTempsC[3]`, `surfaceTempC`, `coreTempC`, `pressurePsi`, `coldPressurePsi`, `wear` (0..1), `circumferentialWear[16]`, `flatSpotSeverity`, `grainLevel`, `blisterLevel`, `dirtyLevel`, `omega`, `rotationRad`, `twistRad`.

**Slip definitions and sign.** `vsx = omega * R_roll - vx` (so slip ratio is positive under drive, negative under braking, because `brakeMod` is applied when `slipRatio < 0`, VP:2514); `tan(alpha) = relaxed(vy / |vx|)`; both are filtered by the carcass relaxation (VP:2427-2450). Relaxation length data `L_x = L_y = 0.1025 m` front, `0.1044 m` rear (CFG:1611-1612, 1670-1671), but for a brush tyre (every F1 compound) the length actually used is `brushRelaxationLength`: twice the relaxation length at small slip, shorter as it slides, scaled by `dynamicBristleRelaxationScale` (VP:2434-2437; `brush-tyre.ts:133-141`).

**Force equation as implemented (brush family).** For wheel i with load F_z:
1. Peak friction per axis `mu_y = D_y(F_z) * B * K_camber * K_speed`, `mu_x = D_x(F_z) * K_brake * B * K_camber,x * K_speed`, where `D_y, D_x` are the compound's tabulated load curves (`dyCurve`, `dxCurve`; about 1.9 at 3 kN falling toward 1.5 at 10 kN for C3 front, CFG:1683-1688), `K_brake = 1 + brakeDxMod` (0.05) while braking, `K_speed` the sliding-speed grip loss (0.1795 percent per m/s front; `speedSensitivity`, CFG:1596), and the base grip `B = thermal * viscoelastic * pressure * degradation * surface grip * track evolution * wet * damage` (VP:2494-2503).
2. `thermal` is the contact-pressure-weighted mean of the compound's temperature curve over the three bands, each evaluated at `T_core + 0.25 (T_surf - T_core)` for a brush tyre (VP:2467-2474, 847). `pressure = max(0.5, 1 / (1 + 0.0025 |psi - psi_opt|))`, optimum 25 psi front, 24 psi rear (VP:795-799; CFG:1639, 1643, 1675). `degradation = wear_grip * tread_grip * (1 - 0.18 dirt) * (1 - 0.05 flatspot)`; `tread_grip = 1 / (1 + 0.2 blister)` for a brush tyre; `wear_grip = 1 - 0.06 w - 0.5 max(0, w - 0.5)^2` for the generic wear (VP:2480-2483; `src/lib/sim/ac-tyre.ts:191-193, 270-273`).
3. Peak slip angle `tan(alpha_pk) = brushPeakSlipTan(F_z, B, p/p_opt) * (1 + grain)`, from `friction_limit_angle = 6.137 deg` front, `5.411 deg` rear, growing 6.9 percent per F_z0 of load and 10 percent with softer pressure (CFG:1591-1596; `brush-tyre.ts:78-86`; VP:2530).
4. Combined slip: normalised slips combine as `(|sx|^p + |sy|^p)^(1/p)` with `p = 2.2` (`combinedExponent`, CFG:1594) and each axis reads the brush curve `F(s) = 1 - (1 - s)^3` for `s <= 1`, then a decay toward the sliding level (`brush-tyre.ts:7-20, 88-130`). The forces are `Fx = mu_x F_z f_x`, `Fy = -mu_y F_z f_y` (VP:2536-2538). Low-speed damping is added below 4 m/s and the result is clamped to the friction ellipse (VP:2566-2580, UNVERIFIED line range).
5. Camber thrust enters as a slip-angle shift `sin(camber) * camberGain * min(1, |vx|/3)` (VP:2533; `camberGain = 0.136` front, `0.159` rear, CFG:1648, 1674).
6. Self-aligning moment `Mz = -Fy * trail0 * (1 - s)`, `trail0 = patch half-length / 3`; patch twist (parking torque) adds a second moment (VP:2591-2613).

**Load sensitivity.** Through the tabulated `dy(F_z)`, `dx(F_z)` curves (the "above 4 kN the lateral mu falls 0.57x as steeply" edit is an estimate, CFG:1678-1681) and the peak-slip-angle growth with load. `F_z0 = 3460 N`, `lsExpY = 0.72`, `lsExpX = 0.756` are used only when no table is present (CFG:1583-1585; VP:738-745).

**Thermal model (explicit Euler at 2 ms, VP:3637-3800).** Per band b (shares `s_b` of the load, from camber and lateral force: `bias = clamp(-camberIn * 3.8 + (F_y / max(500, F_z)) * 0.22, -0.75, 0.75)`, `s_I = max(0.08, (1 - bias) 0.33)`, `s_M = 0.34`, `s_O = max(0.08, (1 + bias) 0.33)`, then normalised):
`C_s dT_s/dt = eta_slip * P_slip * 3 s_b - k_sc (T_s - T_c) - (a_0 + a_1 v)(T_s - T_amb) - G_road * 3 s_b (T_s - T_track)`
`C_c dT_c/dt = P_roll * 3 s_b + k_sc (T_s - T_c) - (b_0 + b_1 v)(T_c - T_amb)`
with `P_slip = |Fx * vslip_x| + |Fy * vy|`, `P_roll = hysteresis * F_z * |vx|`, `eta_slip = 0.35`, `hysteresis = 0.0107`, `C_s = 1500`, `C_c = 9500` J/K per tyre, `k_sc = 40` W/K, surface cooling `[5, 0.6]`, core cooling `[8, 0.2]`, `G_road = 30` W/K (VP:200; CFG:1626-1632). Neighbouring bands then exchange heat through the tread (2 W/K) and carcass (10 W/K) (VP:202-203, 3703-3718). Surface and core temperatures for the grip curve are contact-weighted band means (VP:3719-3720). Initial state: every node at `coldRefC = 80 deg C` ("blankets"), pressure at the cold set pressure (`setTyreBlanketState`, VP:1866-1885; CFG:1645). Pressure is then `p_gauge = (p_cold + p_atm) (T_core + 273.15) / (80 + 273.15) - p_atm` (VP:3798; `tyre-pressure.ts:9-11`).

**Wear evolution (generic path used by every F1 compound).** `dw = (P_slip * 1.4e-8 + F_z |vx| * 2.5e-10) * dt * tyreWearScale`, `tyreWearScale = 1` in `FULL_REALISM` (VP:3726-3732; `src/lib/sim/sim-realism.ts:25`). Wear saturates at 1. A flat-spot grid of 16 sectors adds locked-wheel wear (VP:3733-3756). Graining: for `T_core < grainBelow`, `surf - core > 10 K` and `P_slip > 6000 W` the grain grows; healing in the compound's window; blisters grow above `blisterAbove` at `0.0035 * (T_core - blisterAbove)` per second (VP:3763-3790). Grain and blister thresholds come from each compound's `optimalTempC` (`tyreGrainThresholdsC`, VP:789-793). Wear in laps is not a state; there is no tyre age.

**Compounds on the field path.** Three slick slots map soft = C3 curves, medium = C2, hard = C1, with temperature curves peaking at 105 / 110 / 115 deg C and windows `[95,115]`, `[100,120]`, `[105,125]` (CFG:1721-1729). Two rain compounds are derived from the medium (CFG:1730-1731). Setting `tireCompound` resets wear and temperatures to the blanket state (CS:1270-1284; VP:1430-1434, 1861-1877).

**Force saturation / invalid state:** `fz` clamped at 0 (no tension); `slipRatio`, `tanSlipAngle` to +-5; `tyreStateFinite()` and `stateIsSane()` guard non-finite states (VP:1752-1800).

**Tests:** `scripts/verify-tyre-model.ts` (brush curve shape, load, pressure, combined slip), `scripts/verify-tyre-thermal.ts` (stints over Rwanda: carcass within 5 C of the window and pressure within 1.5 psi of the optimum at lap 4; no graining or blistering), `scripts/verify-tyre-pressure.ts` (gauge and absolute), `scripts/verify-realism-upgrades.ts` (16-sector grid, grain, blister, dirt), `scripts/verify-lc26-tuned.ts`. No repository test asserts the tread surface temperature or the grip temperature.

**What the tyres do over a stint (W1-g investigation; scratch probe `probe.ts`, `f12026-car`, soft, `rwanda_official_short`, seed 1, damage off, golden-hour environment; exact commands in the W1-g report).** Initial state: every node 80 C (`coldRefC`, VP:1865-1876; CFG:1645), cold pressure 22.4 / 21.4 psi (front / rear, set so that a 105 C core reaches the optimum: `defaultColdPressurePsi`, VP:849-857). Lap-mean temperatures in a 5-lap race run (field loop, 2 cars):

| lap | core FL | core RL | surface FL | surface RL | `thermalGrip` FL | psi FL | wear % FL / RL (end of lap) |
|---|---|---|---|---|---|---|---|
| 1 | 84 | 84 | 70 | 70 | 0.980 | 22.9 | 1.19 / 1.60 |
| 3 | 94 | 93 | 71 | 70 | 0.990 | 23.9 | 3.56 / 4.64 |
| 5 | 98 | 96 | 72 | 71 | 0.990 | 24.3 | 5.90 / 7.67 |

A 15-lap run settles at core 96-100 C front, 94-98 C rear after 8 or more laps, surface 70-73 C, front pressure 24.5 psi, wear linear at 1.16 % (front) and 1.5 % (rear) per lap. Causes, all in the code:
- **The reported temperature is a blend.** `telemetry.tireTempsC = round(0.6 * surface + 0.4 * core)` (CS:2580) and the band channels are rounded surface bands (CS:2582-2586), so the HUD and the export's `tyre_temp_c_*` read 77-83 C while the core is 84-98 C. The blend is not the carcass temperature the working window refers to.
- **The surface is held low by the road.** The surface node (1 500 J/K) is tied to the core by 40 W/K, to the track by `ROAD_CONDUCTANCE = 30` W/K (VP:200, 3695) and to the air by `5 + 0.6 v` W/K, and gets only 35 percent of the slip power. A zero-heating balance of those three links is about 57 C (back-of-envelope, UNVERIFIED as an exact solution); slip heating lifts it to the observed 66-73 C. Within a lap the surface swings about 6 C between straights (about 68) and corners (about 73) while the core moves about 1 C.
- **Grip barely reads temperature.** The grip temperature is `core + 0.25 * (surface - core)` for a brush tyre (VP:2465-2475, `GRIP_TEMP_SURFACE_SHARE`, VP:847), about 89-92 C here, and the soft compound's curve is 0.984 of peak at 80 C and 0.957 at 60 C (CFG:1722). The measured temperature-grip factor is 0.98-1.00 throughout the stint.
- **All compounds heat alike.** One set of thermal parameters serves every compound (CFG:1620-1634); medium (window 100-120 C) and hard (105-125 C) give the same core and surface curves within 1 C and lap times within 0.1 s. The comment at CFG:1623-1625 ("all four settle near 100 C") describes the carcass after about 8 laps; the cited suite (`scripts/verify-tyre-thermal.ts:146-148`) asserts only that the lap-4 mean core is within 5 C of the 95-115 C window, i.e. at least 90 C, and passes (its own output: core 95 / 94 / 92 / 92 C at lap 4, 24.0 / 23.9 / 22.7 / 22.7 psi, run during W1).
- **Environment.** Headless and the playable game use the same defaults: clear weather, golden hour, frozen clock, weather seed 1, ambient 27 C, track 41 C, realism "full" (`src/lib/settings/player-settings.ts:469-470`; `src/lib/sim/weather.ts:118-123, 207-208`; `F12026CarSim.ts:573`; `VehiclePhysics.ts:1159-1160`). The track environment changes the core by at most 1 C against a bare car (scratch probe C against D). A browser run, the `lc26` classic engine (`src/lib/cars/lc26-engine.ts`) and other circuits are UNVERIFIED.
- **Wear.** The generic formula (section above) gives the rates above and a grip cost of `0.06 w` below 50 percent wear, about 1 percent after 17 percent wear.
- **Setting a compound.** `sim.tireCompound` on the field's template car is not inherited by the AI cars, which start on soft (scratch probe); setting it on each field car after `startRace` works. The cause is UNVERIFIED.

**Open (owner):** whether a tread surface of about 70 C with a core of 85-100 C is the intended behaviour for a 2026 slick, since the parameters are tagged `[est]`; the comment at CFG:1623-1625 is not corrected here.

**Calibration status:** the compound coefficients are the mod's reference values ("[ref_tyres.ini]") with several edits tagged `[est]`, `[derived]`; the thermal heat capacities and conductances are explicitly "ours [est]" (CFG:1623-1625). They are not measured F1 data. The export carries the unrounded surface and core temperatures, the tyre wear fraction and the pressure (channels `tyre_surface_temp_c_*`, `tyre_core_temp_c_*`, `tyre_wear_unrounded_fraction_*`, `tyre_pressure_pa_*` in `contracts/jsonschema/v1`; section 11), so the Lab never needs the rounded blend.

**UNVERIFIED:** the wet and flash-temperature terms (`wetGripFactor`, `evaluateFlashTempAndWlfGrip`), the `lc26` tyre curves built by `tyreCompounds(tyreOf, ...)` in LC (not read), the magic-formula path (unused by F1 compounds).

---

## 5. Aero model

- **Source:** `applyMapAero` VP:3536-3610 (used because `config.aero.rhMap` is set, VP:2705-2706; CFG:1436); legacy wing path `applyAero` VP:3443-3534 (not used by `f12026-car`); wake `src/lib/sim/aero-wake.ts:64-150`; active-aero and drag lag in the map block CFG:1436-1560.
- **Ride height.** Front and rear ride heights are the heights of two pickup points (`frontPickupY = -0.243`, `rearPickupY = -0.219` m from the CG) above the mean ground height under the axle's two wheels (VP:3540-3546; CFG:1440-1441). Targets at rest: 27 mm front, 51 mm rear (CFG:1531-1532 comments).
- **Forces (as implemented).** Dynamic pressure `q = 0.5 rho v_F^2`, `v_F` the forward air speed relative to the air (wind included, VP:3551-3553). Total downforce coefficient-area `ClA = 5.70 m^2 * rh_table_cl(front_rh, rear_rh) * roll_cl(roll) * yaw_cl(yaw)`; drag `CdA = 1.216 m^2 * rh_table_cd * roll_cd * yaw_cd`; front share `balance = clamp(rh_table_balance + roll_bal + yaw_bal, 0, 1)` (about 0.445 front at 250 km/h) (VP:3560-3580; CFG:1436-1530). Front `= q (ClA * bal + dClA_front * open)`, rear `= q (ClA (1 - bal) + dClA_rear * open)`, `CdA += dCdA * open`, plus the two wings' angle-of-attack offsets split by position (VP:3578-3590). The ride-height tables are 9 x 8 grids over rear `[-0.05..0.07]` m and front `[-0.05..0.03]` m (CFG:1439-1440).
- **Active modes.** `open` is `drsBlend` in 0..1, which moves at `dt / drsTransitionS` toward 1 when the flaps are requested, in a zone, armed, dry, not braking and not lifted, else back to 0 (VP:2176-2188). Straight Mode (`X_MODE`) deltas: `dClA_front = -0.25`, `dClA_rear = -0.35`, `dCdA = -0.28` m^2 (CFG:1529). The default mode is `Z_MODE` (probe 7: `activeAeroMode = Z_MODE` at 70 m/s). In the 2026 rules object (`straight-mode-2026`) the flaps open on every straight of the circuit and in every DRS zone, with no gap rule (`src/lib/sim/overtaking-rules.ts:1-11`).
- **Transition lag.** First-order filters on the three forces, time constants front 0.045 s, rear 0.03 s, drag 0.03 s (CFG:1525-1527; VP:3592-3595). They are applied per sub-step as `min(1, h / tau)`.
- **Dirty air and slipstream.** `evaluateAeroWakeDeficit` (called by the track environment each frame, `src/lib/sim/track-environment.ts:239`): for each car 2.2 to 130 m ahead and speed above 10 m/s, a Gaussian lateral weight with half-width `1.05 + 0.026 ds`, a near-wake build-up `min(1, (ds - 1.5)/4.5)`, exponential far decay `exp(-(ds - 8)/46)` for drag and `exp(-(ds - 8)/56)` for downforce, a speed scale `min(1.15, (v - 10)/50)`. Deficits add in quadrature: drag `0.22`, front downforce `0.28`, rear downforce `0.16` per unit intensity, capped at 26, 32 and 20 percent (`aero-wake.ts:92-135`). So drag multiplier falls to 0.74 at worst, front downforce to 0.68, rear to 0.80 (the file header says 0.78, 0.72, 0.84; the caps in the code are the 0.26, 0.32, 0.20 above). The wake is applied as `front *= wake.frontDownforceMultiplier`, `rear *= wake.rearDownforceMultiplier`, drag times `wake.dragMultiplier` (VP:3588-3591). The emitters' state is last frame's (the environment updates before the field, `scripts/parc/race-canonical.ts:189`).
- **Ground effect / plank.** Included in the ride-height tables; plank contact via `applyPlankContact` (VP:3612-3636).
- **Tests:** `verify-f12026-car.ts` section 6 (DRS and ERS modes), `verify-overtaking-rules.ts`, `verify-realism-upgrades.ts` (wake), `verify-weather.ts`. Probe 7: at 70 m/s in `Z_MODE` the car carries 16.4 kN of downforce and 3.4 kN of drag.
- **Provenance:** "the mod's Current Concept aero map" scaled x1.10 on `ClA` "a 2026 car's level [est]" (CFG:1437); the balance table is shifted -1.5 points [est] (CFG:1466-1469, comment above the table). Not CFD or tunnel data.
- **UNVERIFIED:** the legacy wing path equations (unused here), the `lc26` aero (`aeroData(...)` in LC), the exact `Lut` extrapolation at table ends.

---

## 6. Powertrain and energy

All rows below are for the `f12026-car` data unless the lc26 value is named.

**ICE.** 1.6 L V6 turbo, no MGU-H (CFG:1065 comment). Wheel-torque table (`REF_WHEEL_TORQUE`, 46.7 Nm at idle to 170 Nm at 9570 rpm) times `(1 + boost(rpm))` over driveline efficiency 0.93 gives the crank power curve, about 389 kW at 9570 rpm (CFG:1015-1067). Torque at the crank `T_ice = (plate * spark * P(rpm) * mapScale * airShare * 1000 / omega_e) * boostShare - (1 - plate) * coast(rpm) * mode.coastScale * engineBraking` (VP:3034-3036). `plate` is the throttle plate after the pedal map and an air-path lag `tau = (rise 0.03 s | fall 0.02 s) + 60/rpm` (VP:3012-3016; CFG:1082). Turbo boost: `maxBoost 1.12` at 3700 rpm with gamma 1.5, spool-up 0.25 s at 10 000 rpm, spool-down 1.5 s (CFG:1044-1058); boost state advances at 500 Hz (VP:2205-2216) and `boostShare = min(1, (1 + boost) / (1 + steadyBoost(rpm) * plate))` (VP:3030-3032). Engine-map scales `[1.0, 0.985, 0.96, 0.925, 0.87]` (VP:2990). Redline 13 050 rpm; limiter cut 20 ms (VP:2988; CFG:1250, 1089). `lc26`: the combustion engine "cut to the 2026 fuel-energy limit: 421 kW at the crank, 400 at the wheels" (`src/lib/sim/f12026-car/Lc26Tune.ts:177` comment); not otherwise audited.

**Gearbox and driveline.** 8 forward gears, overall ratios 16.4 to 4.76, redline 13 050, auto up/down at 11 700 / 9 360 rpm (CFG:1237-1252); shift torque fraction 0.85 for 10 ms; managed up-shift drive cut 20 ms; clutch capacity 900 Nm. Driveline efficiency 0.93: the crank torque reaches the wheels as `tCrank * (1 - (1 - eta) * clutchEngage)` when positive, 1:1 on the overrun (VP:3233). `lc26`: 0.95 (LD:688-689).

**MGU-K decision (per 0.5 ms sub-step, VP:3090-3181).** With `soc = E / 4 MJ`, `mode = performanceModes[currentMode]`, and the clutch coupled (`engage > 0.9`, gear > 0), the requested crank-side power `pK` (W, + deploy, - harvest) is, in priority order:
1. brake pedal over 0.05: `pK = -maxHarvestW * mode.brakeHarvestScale * min(1, 3 * brake)` (350 kW at most);
2. lift harvest in every gear (lc26 only, `liftHarvestEveryGear`): `-90 kW * mode.liftScale * (1 - throttle/liftThrottle)`; on `f12026-car` lift harvest only in top gear below throttle 0.15: `-90 kW * liftScale`;
3. top-gear full-throttle clip harvest `-mode.topGearClipHarvestW` (modes BAL 60 kW, CHR 120 kW); part-throttle harvest `-mode.partThrottleHarvestW` (BAL 20 kW, CHR 80 kW);
4. otherwise, if throttle > 0.05, `soc > mode.socFloor` and `lapDeployJ < deployPerLapJ + extraDeployJ`: `pK = ERS_MAX_DEPLOY * mode.deployFraction * deployVsSpeed_mode(v_kmh) * deployVsGear(gear) * throttle`.
Then: wet clip on harvest; harvest forced to 0 when `soc >= 1` or `lapHarvestJ >= harvestPerLapJ` (VP:3135). The torque is `tK = min(pK / omega_e, mguk_deploy_torque(rpm))` for deploy, `tK = -min(|pK| / omega_e, harvest_torque(rpm))` for harvest, with the brake-by-wire rear-axle cap on the pedal; `tK` is zeroed during the limiter cut; a torque-fill term lets the MGU-K make up the turbo-lag deficit when deploy is allowed (VP:3148-3170). If the engine has an `outputPowerCap`, the sum `tIce + tK` is clamped at the wheel (VP:3173-3181; present in the config type, not set in `f12026-car` or `lc26` per probe 8). The MGU-K torque tables: `f12026-car` 495 Nm at the crank to 6 000 rpm then about 346.5 kW (CFG:1109-1123); `lc26` 654 Nm to 6 000 rpm, 241 Nm at 15 500 rpm (LD:592-596).

**Store update (VP:3421-3439), per sub-step of length h = 0.5 ms, after the wheel/engine solve has already used `tK`:**
- Mechanical power `pMech = tK * omega_e` (after the solve).
- Deploy (`pMech > 0`): `want = pMech / eta_d * h`; allowance `room = min(deployPerLap + extraDeploy - lapDeployJ, E)`; if `want > room`, scale `pMech` and the telemetry torque by `room / want` (the wheels already received the unscaled torque for this sub-step, so the overshoot is at most one sub-step, 175 J at 350 kW); `e = pMech / eta_d * h`; `E = max(0, E - e)`; `lapDeployJ += e`.
- Harvest (`pMech < 0`): `e = |pMech| * eta_h * h`; `E = min(4 MJ, E + e)`; `lapHarvestJ += e` (counted after the efficiency, "on the store's side", VP:3437 comment). The `min(4 MJ, ...)` clamp is applied to E but not to `lapHarvestJ`, so at a full store the per-lap harvest counter can count energy that was clipped (the harvest gate at VP:3135 stops it at `soc >= 1` on the next decision, so the leak is one sub-step).
So `E_{k+1} = E_k - P_dep h / 0.95 + P_har h * 0.92` (`f12026-car`; 0.90 for harvest on `lc26`) with `P` the shaft-side power. This differs from LLD 7.3, which has no efficiencies (see docs/LLD.md section 5.5).

**Parameters (`f12026-car`).** Usable store window 4 MJ (`ERS_MAX_CHARGE`, CFG:1126); `E` starts at 4 MJ at race start (CS:1558) and is also set to 4 MJ at the unprepared `reset` (VP:1407). MGU-K ceiling 350 kW for deploy and harvest (CFG:1105, 1124-1125). Per-lap store-side caps: deploy 9 MJ, harvest 8.5 MJ (CFG:1128-1129; comment "MAX_KJ_PER_LAP 9000 [ref_ers.ini]; 8.5 MJ harvest a lap [spec]"). Efficiencies 0.95 deploy, 0.92 harvest (CFG:1130-1131). Overtake Mode adds 0.5 MJ to the deploy allowance for the lap after it is earned (`OVERTAKE_EXTRA_DEPLOY_J = 500 000`, `src/lib/sim/overtaking-rules.ts:25`; applied each tick `v.extraDeployJ`, CS:1662).

**Modes.** `PSH` (override, used while Overtake is active), `RAC` (default, `userErsMode`, CS:807), `BAL`, `LIC`, `CHR`; set by `setLiveTuner({ ersMode })` (CS:1340-1345). The AI uses `PSH` in the circuit's DRS zones when it has earned Overtake, else `RAC` (CS:1655-1661). Speed taper tables are the per-mode `deployVsSpeed` tables in CFG. `socFloor`: PSH 0, RAC 0.2, BAL 0.4, LIC 0.2, CHR 0 (CFG:1171-1230; LC:192-199), so in RAC the store never falls below 0.8 MJ (W1-c scratch probe 4 minimum 0.79995 MJ in both cars).

**Per-lap counters.** `resetLapEnergy()` sets `lapDeployJ = lapHarvestJ = 0`. It is called (a) at every race start by `resetToStartGrid` (CS:1559), and (b) from `updateDrs`, once per 2 ms outer step, when the track progress of the car's centre drops from above 0.9 to below 0.1 (VP:2139). So the energy lap is "line to line by the car's centre-of-gravity projection onto the centreline", the same line the timing uses (CS:2383-2437 uses `this.s`, a lap position from the same `projectWorldToTrack`, CS:986-990).

**Ledger conventions pinned by the fixture (W1-f, `contracts/fixtures/conventions_v0_1.json`, car profile `f12026-car` only).** Read in TypeScript by `world/scripts/parc/verify-conventions.ts` (32 checks, which also compares the fixture with the World's own efficiencies, store window, caps and the track pack) and in Python by `tests/lab/test_conventions_fixture.py` (10 tests; the replay is `src/parc/lab/ledger.py`). The expected values were derived by exact rational arithmetic outside both implementations.
- The store is stepped on the **store side**: deploy removes `P dt / 0.95`, harvest adds `P dt * 0.92` (VP:3421-3439).
- **The harvest counter includes spill.** `lapHarvestJ` adds the full amount offered even when the store clamps at 4 MJ; the part that did not fit is spilled. Conservation therefore reads `E_final - E_initial = (sum of harvest counters - sum spilled) - sum of deploy counters`, to 1e-6 J in the fixture. A counters-only balance holds only without clamping. Deploy never spills: the room term keeps the withdrawn amount within the store.
- **The deploy cap is applied inside the ledger block** (power scaled so the counter reaches the allowance exactly, or the store empties); **the harvest cap is decided before the step** (VP:3135), so a counter can read above 8.5 MJ by the amount of one decision.
- **Counters reset at the timing line, the store never does.** The reset fires when the car's centre passes the line (progress above 0.9 to below 0.1, tested each 2 ms, VP:2139) and at the race start (CS:1559). Because the grid is 6 m behind the line, the **first** reset happens about 1.45 s after lights out, before the race clock's lap 1 is over; lap 1 ends at the second physical crossing.

**Reconciliation on real exports (W1-i; `src/parc/world/energy_reconcile.py`, `config/world/energy_reconcile.yaml`, `tests/world/test_energy_reconcile.py`).** The export's store energy and per-lap and session counters (MJ) were checked per driver on two real 2-lap 12-car exports through `WorldExportEngine` (seed 1, `rwanda_official_short`, `f12026-car`), at 120 Hz (291 319 trace rows) and at 10 Hz (24 269 rows): zero findings in both. Residuals: per step at most 1.6e-14 MJ (float roundoff), per counter-lap at most 1.3e-13 MJ, per race at most 7.9e-4 MJ. The per-race residual is entirely the **unobservable part of one field step at a line crossing**: the exporter accumulates session counters once per field update and takes a fall of the lap counter as the reset, so the part of that step before the reset is lost (crossing residuals 2e-16 to 7.9e-4 MJ against a bound of 2.7e-3 to 3.1e-3 MJ from the peak sampled power times 1/120 s). Maximum lap counters in these races: deploy 4.82-5.79 MJ (allowance 9 MJ), harvest 2.61-2.98 MJ (allowance 8.5 MJ). The manifest efficiencies agree with the sampled-power integral to about 1 percent (informational). **Not exercised by a real run:** a spill, and either allowance cap; those paths are covered only by the synthetic tests and the fixture.

**Fuel and mass.** Fuel burn per 2 ms control tick while throttle > 0.01: `dm = q0 * mapFlowMult * throttle * 0.002` kg with `q0 = 0.0278 kg/s` default (CS:1711-1716, 262-268), `mapFlowMult = [1.04, 1.0, 0.96, 0.90, 0.85]` by engine map; there is no rpm or energy-flow dependence on `f12026-car` and `lc26` (`LC26_CHASSIS.fuelFlowKgS = 0.0194` exists, LD:402, but is read only by the older `F1Physics2026` and the HUD: `src/lib/f1-physics-2026.ts:1994`, `src/components/hud/mfd-data.ts:218`). Start fuel 35 kg on the field path for both profiles (`FUEL_LOAD['f12026-car'].defaultKg = 35`, `src/lib/sim/car-setup.ts:149`; the `lc26` profile uses the `f12026-car` setup row, CS:1185-1195; W1-c scratch probe 4: `fuel 35, mass 804` / `803`). `LC26_CHASSIS.fuelKg = 40` (LD:398) is not used on this path. Tank 110 kg. Mass is `m_dry + fuel` (`setFuelMass`, VP:1899-1906), the fuel moment and inertia follow. The empty-tank ignition cut is not applied to a field AI car unless `aiSelfRecovery` is on (`ignitionCut: fuelKg > 0 || !fuelUse || (aiAutopilot && !aiSelfRecovery) ? cmd : 0`, CS:1687), so a field car that runs dry keeps driving, lighter by nothing (fuel clamps at 0). Probe 4 (one car, 2 laps, `f12026-car`): 35.00 kg to 30.95 kg, about 1.9 kg per 5.34 km lap, so the 35 kg start lasts about 17 laps.

**UNVERIFIED:** the `deployVsSpeed` interpolation beyond the last knot (probe 8 shows it holds the last value: 150 kW above 340 km/h in `f12026-car` PSH); the exact wet-clip and `liftHarvestEveryGear` torque limit equations (VP:3125-3160 partly read); the `lc26` throttle-curve usage (`M.*.throttle` curves in LD are folded into a constant gain by `deployVsSpeed` in LC:164-170, not applied as a curve).

---

## 7. Brakes and differential

- **Brake torque.** `T_brake,i = pedal * wheelScale_i * 5200 Nm * (bias or 1 - bias) * discMuFactor(T) + handbrake + F_z * rollingResistance * R_roll`; for the driven rear wheels the pedal demand is first reduced by the drivetrain's braking share (`driveBrake`, VP:3189-3206). Static front bias 0.55, EBB step 0.005 (CFG:1292-1294); dynamic migration `+2 percent` forward from half pedal (`computeDynamicBrakeMigration`, VP:3141-3142; CFG:1295; `brake-physics.ts`). `lc26`: its own `LC26_BRAKES`.
- **Thermal model.** Two-node disc (surface, core) per wheel, vane convection and Stefan-Boltzmann radiation, pad friction efficiency from a double-sigmoid or the car's own curve; pad glazing under sustained overheating (`src/lib/sim/brake-physics.ts:1-30`; stepped each 2 ms at VP:3800-3816). Coefficients UNVERIFIED.
- **Differential.** Ramp LSD, `lock = preload + |T_in| * coeff * faces * cot(ramp)` with preload 15 Nm, power/coast ramp 45 deg, three-phase electronic maps (entry/mid/exit) blended by pedal and steer; high-speed switch at 250 km/h (CFG:1268-1290; VP:3249-3301). Half-shaft stiffness 13 000 Nm/rad, damping 33 N m s/rad (CFG:1281). `lc26`: preload 45 Nm, power 0.2, coast 0.1 (LD:`diffPowerLock`).
- **Tests:** `verify-powertrain.ts`, `verify-f12026-car.ts` (braking section), `verify-cool-down.ts`. UNVERIFIED: pad curve values, duct scaling.

---

## 8. Driver and racecraft

- **Line representation.** A `TrackSamplePoint` array (5 m spacing, 1 068 samples for the 5 340 m short layout) carries `racingLinePos`; the AI follows either a drive plan (`AiDrivePlan`: lateral offsets on a 2 m grid plus a speed profile, built by `makeDrivePlan`, `src/lib/sim/ai/drive-plan.ts`) or the sample's own racing line offset (`aiLineOffsetM`). Plans are rebuilt when the car's planning grip changes (AO:872-906, grip quantised to 0.005 at AO:894).
- **Controller equations (the autopilot, CS:1895-2050).** Path curvature `kappa` from the plan or by pure pursuit, `kappa = 2 sin(alpha) / max(5, d_look)` with look-ahead `max(10, 0.55 v / steerGain)`, plus a line-error PD term capped by `AP_LINE_MAX_MS2`. Steer angle `delta = atan(L kappa) + understeer + 0.8 beta + kYawP * kYaw * (v kappa - yaw rate) + I`, clamped to the front peak slip angle (`peak = tan^-1(peak) * sqrt(max(0.2, 1.15^2 - sx_f^2))`), integral term in +-0.05 rad. Rate-limited to a 900 deg/s rim speed on a plan (`autopilotSteer`, CS:2052-2055).
- **Target speed.** On a plan: the plan speed times `clamp(table[k]/base, 0.8, 1.05)` ratio (W0-d map table in section 1); otherwise a braking envelope over 300 m using the car's own deceleration. Pedal = PI on speed error plus plan feed-forward, throttle squeezed at most 2.5 per second (12 from rest below 20 m/s), then the car's own traction control and per-wheel ABS (CS:2000-2050).
- **Speed plan.** `planSpeeds` (`src/lib/sim/ai/speed-plan.ts:47-`) does a backward pass (braking into each point) and a forward pass over the lap using `CarLimits` (the 1-D g-g-v table at 97 percent, `gripScale = 0.97`, `ggv.ts:113-160`) and a friction-ellipse share `(1 - r^2)^(1/2)` for the longitudinal capacity left when cornering (`speed-plan.ts:36-45`).
- **The built-in table against a re-measure.** `GGV_TABLES['f12026-car']` (`ggv.ts:27-28`, header "measured 2026-11-07, warm tyres, half fuel, default setup") read at run time against what the W1 harness measured at the same knots on the same code differs by +2.1 to -5.4 percent in lateral limit, +6.2 to +0.5 percent in braking and +8.2 to -16.1 percent in straight-line drive (`tests/world/fixtures/ggv/ggv_vs_builtin.json`, table in section 11). The contexts differ (the harness: 35 kg fuel, tyre nodes written to 105 C), so the gap is a context difference plus any code drift; they cannot be separated here: UNVERIFIED. The AI plans against the built-in row.
- **Skill and reaction.** Per-car pace fraction (0.947 to 0.975 for the five named drivers, `AO:92-98`), aggression, consistency; `aiControlTraits(skill, rng)` gives reaction time and catch slip; `launchReactionS` delays the launch (`AO:241, 1056, 1156`); the lights sequence is five reds 1 s apart plus a random 0.2 to 3 s hold (`AO:1085, 1114-1124`). Skill is 70 in the canonical runner. The numeric laws are in `ai-tuning.ts` and `ai-car-control.ts` (UNVERIFIED).
- **Braking-point learning.** `AiSectionLearner` (`ai-learning.ts`); forced off by `race-canonical.ts` (W0-d map).
- **Errors and stochastic events.** Seeded per-car corner errors, mistakes, spins and recoveries (`stats.mistakes`, `spins`, `AO:250-262`); damage and retirements (`car-damage.ts`); details UNVERIFIED.
- **Following, overtaking, defending, corner ownership.** `ai-racecraft.ts` (`overlapNow`, `ownsCorner`, `passFeasible`), traffic planning `planTraffic` (AO:1324-1690). UNVERIFIED in detail. Dirty air enters as `dirtyAirPenalty` and the aero wake (section 5).
- **Contact/damage/penalties/blue flags.** `resolveContacts` (AO:1991-2010); `RaceIncidents` judges contacts and issues 5 s time penalties (10 s if the victim retires), served at the flag by adding to time (`race-incidents.ts:72-73`, applied at 196-201 per the W0-d map); `blueLift` is computed in `planTraffic` and not audited (W0-d map).
- **Tests:** `verify-race-craft.ts`, `verify-race-contact.ts`, `verify-ai-tuning.ts`, `verify-race-session.ts`, `verify-driver-laps.ts` (slow, excluded from `npm run verify`, `scripts/run-verify.mjs:9`).

---

## 9. Integrator update order

One field frame (1/120 s), `scripts/parc/race-canonical.ts:188-192`, `AO:1113-1172`:

```
env.update(DT, field.sims())          // weather, track evolution, aero wake states (from LAST frame's positions)
field.update(DT):
  if phase == 'lights': advance lights; return          // no physics stepping during the lights
  raceTimeS += DT                                        // 0 at lights out
  updateYellows()                                         // hazard list from stopped/slow/spinning cars
  planTraffic(DT)                                         // writes aiPaceScale, aiSpeedCapMs, aiLineBiasM, plan refresh
  for each AI car:
      AiCarControl.update -> autopilot or raw inputs
      sim.step(DT, inputs)                                // CS:1612
  resolveContacts(); recoverStuckCars()
  for each car: observeDamage; observe; trackDistance (LapClock.update, lap crossings); syncPeer
  raceControl.update(); countPasses()
```

`F12026CarSim.step(dt)` (CS:1612-1731):

```
accumulate dt (cap 0.25 s) -> n control ticks of 2 ms
choose ERS mode: PSH if override/boost/AI Overtake and overtake available and E > 0, else userErsMode;  set extraDeployJ
for each tick:
    command = autopilot(2 ms) or driver command          // reads the PREVIOUS tick's state
    v.step(2 ms, command):  -> outerStep:
        updateDrs(): projects position -> trackProgress; resetLapEnergy() on wrap; DRS/straight-mode eligibility and drsBlend
        pending shifts, autoShiftFor(throttle, brake)
        for k in 0..3:  substep(h = 0.5 ms):
            kinematics + ground contact; 3-D suspension kinematics; spring/damper/ARB/heave forces
            per tyre: slip relaxation, grip factors from the PREVIOUS 2 ms thermal/wear state, force, rack torque, hub integration
            solveDrivetrain(): ICE, clutch, MGU-K decision, brakes, diff/impulses (8 iterations), then the ERS store update
            aero (map) force, plank contact
            gravity, integrate velocity, position, angular velocity, quaternion
            wall contacts
        shift timers; turbo boost
        updateThermal(2 ms): tyre heat, wear, grain/blister, pressure, brake disc heat    // uses the LAST sub-step's forces
        updateOutputs(2 ms)
    updateBrakes(2 ms); accelerations from the velocity change of this tick; fuel burn for this tick
sim time += ticks * 2 ms;  overtake.observe(progress before, after)
recoverIfLost; syncPose; updateTiming(steppedS)           // sector and line crossings at FRAME granularity
updateTelemetry                                          // once per frame
```

What the exporter sees of this sequence: its sampler runs after `field.update(DT)` returns, so it reads the state at the end of a 1/120 s frame, after the last 0.5 ms sub-step of the last 2 ms tick, and the telemetry copy of that frame (`updateTelemetry`, once per frame). One-frame (one tick) delays to remember: tyre grip uses the thermal and wear state of the previous 2 ms step; the autopilot reads the previous tick's state; the ERS store decision happens after the tyre forces of the same sub-step but the wheels already received the unscaled MGU-K torque (section 6); aero wake comes from the previous frame; lap crossing for timing is detected once per frame, for the energy counters once per 2 ms tick; telemetry is a frame behind the last tick only in rounding.

---

## 10. Race control and race-weekend extensions

**Present in the pinned World (no Parc Fermé module exists yet).** The World itself is unmodified (`UPSTREAM.json` records no modifications; `world/MANIFEST.sha256` lists the inherited files). Parc Fermé's additions in W1 are new files only under `world/scripts/parc/`: the canonical runner and its verifiers (`race-canonical.ts`, `verify-race-canonical.ts`, `determinism-probe.ts`, `verify-uuid-independence.ts`), the replay exporter (`race-export.ts`, `verify-race-export.ts`), the g-g-v exporter (`ggv-export.ts`, `verify-ggv-export.ts`) and the conventions check (`verify-conventions.ts`). The race-weekend module, rules and strategy hook are W2 and W3 work and do not exist yet.

- **Grid / start.** `startRace(standing)` puts each car at its `spawnGrid` slot (`s` behind the line: slot 1 at 5334 m, 6 m behind the line on a 5 340 m lap; slot 2 at 5326 m, 14 m behind; W1-c scratch probe 4 and `track_data.json`), with a 4 MJ store, 35 kg fuel, blanket tyres at 80 deg C, `simTimeMs = 0` (CS:1556-1568; AO:1012-1086). Lights: five reds at 1 s intervals then a 0.2 to 3 s hold (AO:1085, 1114-1124). A car is held on the brake until its drawn reaction time (`aiSpeedCapMs = 0`, AO:1156). Grid order by pace (the runner's `--grid pace`).
- **Full field.** 1 to 12 cars at the script level; named roster of 11 (AO:92-113).
- **Fuel and mass.** Section 6. No refuel; no pit.
- **Pits / tyre changes.** None. `sim.tireCompound = x` is an instant swap that resets wear and heat (CS:1262-1284). `track_data.json` has pit geometry, unused by the simulation.
- **Tyre inventory and legality.** None.
- **SC / VSC / restart / red flag.** None ("There is no safety car in the sim", `src/lib/sim/overtaking-rules.ts:13`). Race-control states that exist: the field `phase` (`lights`, `racing`, `finished`, AO:1114-1124, 2052) and an `OvertakingRaceControl.racing` boolean (AO:2219-2222); a per-frame list of yellow zones from hazards (a car retired, in an incident, slower than `max(8 m/s, 0.35 road speed)`, or at a large heading error; zone from 40 m after to `YELLOW_BEFORE_M` before the incident, `ai-racecraft.ts:77-79, 112-118`; AO:1835-1864) which makes an AI car lift to 0.93 of pace (AO:1669), not reported to any headless output (W0-d map section 3). Time penalties and retirement messages (`race-incidents.ts`).
- **Event-specific rules.** Overtaking aids by season (`straight-mode-2026`): the 1 s detection gap earns Overtake Mode (override and 0.5 MJ extra deploy) for the following lap, not on the first lap until the leader passes the detection point (`overtaking-rules.ts:1-13, 54-57`).
- **Result calculation.** `LapClock` (RS:256-316) and `classify` / `raceOrder`; times exclude penalties in `finishTimeS`, include them in classification (W0-d map section 3).
- **Failure modes.** A retired car never crosses the line, so a race with a retirement may run to the time limit `30 + 180 * laps` s (W0-d map section 1, UNVERIFIED by a run).
- **Tests:** `verify-race-session.ts`, `verify-overtaking-rules.ts`, `verify-race-control.ts`, `verify-race-craft.ts`, `scripts/parc/verify-race-canonical.ts`.

---

## 11. Export contract

**Exporter source files.** `world/scripts/parc/race-export.ts` (replay export; one deterministic headless race, same arguments as `race-canonical.ts` plus `--out-dir`, `--trace-hz`, `--trace-format`), `world/scripts/parc/ggv-export.ts` (capability export, protocol `config/world/ggv_protocol.yaml`), run by the Python adapter's allowlisted commands (`src/parc/world/adapter.py`, `src/parc/world/export_engine.py`) and converted to Parquet by `src/parc/world/export_parquet.py`. JSON Schema v1 (contract version 1.0): `contracts/jsonschema/v1/` (`INDEX.json`, `manifest`, `laps_row`, `intervals_row`, `grid_row`, `pits_row`, `race_control_row`, `weather_row`, `trace_row`, `resource_channel`, `ggv_capability`); Python validation `src/parc/world/contracts.py`, `export_checks.py`. Manifest `conventions_version` is `0.1`; every export is `MODELLED`, origin `world`.

**What the exporter reads, and how.** After each `field.update(DT)` it only reads: `sim.telemetry` (`CarTelemetry`, `src/types/f1.ts:332-480`), getters and public fields of the car (`sim.sMeters`, `sim.worldPosition`, `sim.worldQuaternion`, `sim.ersEnergyJ`, `sim.tireCompound`, `sim.vehicle.wheels[i]` for the unrounded tyre fields and `sim.vehicle.lapDeployJ` / `lapHarvestJ`; `vehicle` is public, CS:708), `field.timeS`, and by bracket access the field's private `cars` (race clock, stats, damage) and `yellowS`. It calls no method that changes state: the race it computes hashes identically to `race-canonical`'s (`sha256:dcad55fe...` for seed 1; `world/scripts/parc/verify-race-export.ts`, `tests/world/test_export_engine.py`).

**What it can and cannot read.**

| Can | Cannot (and why) |
|---|---|
| Per-frame (120 Hz) samples of everything in `telemetry`, the pose, the energy store and counters, and the unrounded wheel state; any slower rate that is a divisor of 120 (`--trace-hz`) | The 500 Hz controller and thermal history and the 2 kHz force-loop history: nothing stores it, so a 120 Hz trace is an alias-free-by-nothing sample of it (no filter); the energy counters are summed once per field update, so across a line crossing the session counters miss at most one step (section 6) |
| Lap times (integer ms), lap positions and the race log from `AiFieldReport` | Sector times for lap 1 and a per-lap history of fuel, tyre or energy (the exporter samples them at the crossing); incident events with time and place (`field.incidents` is cleared each frame, AO:1127) |
| Hazard (yellow) transitions, sampled from `yellowS` and marked `sampled_internal_state` | A race-control state, safety car, VSC, red flag (none exists), pit lane, stops, tyre sets or tyre age (none exists); the retirement time (not in the report) |
| Weather as configured, plus the environment read at lights out | An observed weather series (the clock is frozen, clear) |
| The built-in and measured g-g-v knots (below) | A 2-D g-g-v table: drive and brake authority against lateral demand are `unavailable_in_world` |

The `availability` map in every manifest declares each table and column `available`, `unavailable_in_world` or `not_yet_exported` with a reason; unavailable columns are null, never zero. Telemetry quantisation to remember: tyre temperature (blend) and wear percent are integers, band temperatures integers, pressure one decimal, fuel two decimals (CS:2571-2591); the unrounded surface, core, wear and pressure channels are separate columns. The `lc26` car sim has no store-side counters (only the F12026 sim exposes them, `race-export.ts` `ERS_NO_COUNTERS`).

**Distances, laps and the conventions.** The conventions the exports carry are in the World-Lab conventions text (docs/LLD.md section 5.5): centreline distance, lap 1 a standing start of L + 6 m, race-level lap times at 1/120 s resolution, the lap of pit entry for a stop, the store-side ledger with spill.

**g-g-v extraction (protocol `ggv-flat-pad-v1`, `config/world/ggv_protocol.yaml`, approved by the owner on 2026-11-26).** Method: per speed knot, a golden-section search over a fixed normalised steer for the largest steady lateral acceleration the car holds (a PI throttle holds the speed) on the pinned `F12026CarSim`, on a flat level pad of 40 000 x 3 000 m, no wind (as `scripts/ai/measure-ggv.ts:30`). Steady means two consecutive 1 s means of lateral acceleration within 0.01 m/s^2 and speed within 1.5 m/s; a spin (body slip over 0.35 rad) never counts. Straight-line drive and brake are measured at zero lateral demand from the same steady speed (brake is the mean deceleration over 0.35 s starting 0.15 s after the pedal, ABS on). Context key (`context_hash sha256:d8edd060...`): `f12026-car`, soft compound, setup `garage-default` with 35 kg fuel (mass 804 kg), `Z_MODE`, ERS `RAC` with a 4 MJ store, driver aids `pro` (lateral) and `semi_pro` (straight), clean air, dry, track 41 C, air 27 C; **the tyre nodes are written to 105 C at the start as a TEST INITIAL CONDITION, never a race condition**, new tyres. Dimensionality `per_speed_pure`: the combined demand is the planner's friction ellipse, exponent 2, declared `ASSUMED` (`src/lib/sim/ai/speed-plan.ts:37-45`), not measured; the closed-loop combined points are raw diagnostics in the sidecar `tests/world/fixtures/ggv/ggv_sidecar.json`. Deterministic: the same inputs give byte-identical output. Sensitivity to tyre temperature, fuel and compound is not carried (a W1 draft estimate of 2 to 4 percent per key is UNVERIFIED).

Measured envelope (`tests/world/fixtures/ggv/ggv_capability.json`; m/s^2) against the built-in `GGV_TABLES['f12026-car']` row (`ggv.ts:28`, sha256 `a187ab22...`; `tests/world/fixtures/ggv/ggv_vs_builtin.json`):

| speed m/s | lateral measured | built-in | diff % | brake measured | built-in | diff % | drive measured | built-in | diff % |
|---|---|---|---|---|---|---|---|---|---|
| 15 | 18.20 | 17.82 | +2.1 | 20.87 | 19.64 | +6.2 | 13.29 | 12.28 | +8.2 |
| 25 | 20.86 | 20.61 | +1.2 | 22.89 | 21.94 | +4.3 | 12.69 | 13.02 | -2.5 |
| 35 | 23.85 | 23.64 | +0.9 | 25.33 | 24.52 | +3.3 | 10.59 | 12.05 | -12.1 |
| 45 | 28.14 | 28.23 | -0.3 | 29.32 | 28.02 | +4.6 | 8.56 | 9.90 | -13.5 |
| 55 | 33.29 | 33.82 | -1.5 | 33.61 | 32.17 | +4.5 | 6.68 | 7.47 | -10.5 |
| 65 | 39.05 | 40.22 | -2.9 | 36.00 | 35.83 | +0.5 | 4.52 | 4.96 | -9.0 |
| 75 | 44.81 | 47.39 | -5.4 | 37.65 | 37.45 | +0.5 | 2.51 | 2.99 | -16.1 |
| 85 | none (no steady point) | 52.53 | n/a | 38.34 | 38.58 | -0.6 | -0.11 | 0.15 | n/a |

At 85 m/s the car cannot hold the knot speed at its lateral limit, so the lateral value is null and the drive is about zero (the car's top speed is about 88 m/s). Reading: the built-in row over-states straight-line drive at 35 to 75 m/s by 9 to 16 percent and under-states braking by 3 to 6 percent at low speed against this harness; the contexts differ (see section 8), so "stale" is not established, only "different from a re-measure in this context". Tests: `world/scripts/parc/verify-ggv-export.ts`, `tests/world/test_ggv_export.py` (the slow end-to-end part needs `PARC_RUN_SLOW_WORLD=1`).

---

## 12. Verification record

Each row is something that can be run today. "Observed" is what was seen in W1; a row without a fresh observation says so.

**By subsystem**

| Subsystem | Test files and commands (from `world/` unless stated) | Observed in W1 |
|---|---|---|
| All inherited suites | `npm run verify` (`scripts/run-verify.mjs`: every `scripts/verify-*.ts` except the slow `verify-driver-laps.ts`); record in `.parc/gates/W0.json` | 89 suites run individually: 87 pass (`verify-tyre-thermal` 449.7 s and `verify-setup-sheet` 2 493 s re-run without a time limit); `verify-bank-layers.ts` and `verify-car-sounds.ts` fail on the licence-excluded sound pack (D41, owner: leave for now); fresh run on the current tree UNVERIFIED |
| Time stepping, convergence | `node --import tsx scripts/verify-fixed-tick.ts`, `verify-step-convergence.ts`, `verify-settle-memo.ts` | passed in the W0 gate run (`.parc/gates/W0.json`) |
| Rigid body, suspension, walls | `scripts/verify-f12026-car.ts` (static, straight, braking, cornering, plank, walls, 1 lap), `verify-wall-contact.ts`, `verify-lc26-tuned.ts` | passed in the W0 gate run (`.parc/gates/W0.json`) |
| Tyres | `scripts/verify-tyre-model.ts`, `verify-tyre-thermal.ts`, `verify-tyre-pressure.ts`, `verify-realism-upgrades.ts` | `verify-tyre-thermal.ts` run on its own in W1: all checks passed (F1: core 95 / 94 / 92 / 92 C, pressures 24.0 / 23.9 / 22.7 / 22.7 psi over lap 4). It does not assert tread surface temperature or grip temperature |
| Aero, weather | `scripts/verify-f12026-car.ts` (DRS and ERS modes), `verify-overtaking-rules.ts`, `verify-weather.ts`, `verify-realism-upgrades.ts` (wake) | passed in the W0 gate run (`.parc/gates/W0.json`) |
| Powertrain, brakes, differential | `scripts/verify-powertrain.ts`, `verify-gearbox.ts`, `verify-cool-down.ts`, `verify-f12026-car.ts:115-120, 243-248, 268-270, 536-554` | passed in the W0 gate run (`.parc/gates/W0.json`); no suite asserts the harvest cap or energy conservation |
| Energy ledger convention | `node --import tsx scripts/parc/verify-conventions.ts`; `uv run pytest tests/lab/test_conventions_fixture.py` (fixture `contracts/fixtures/conventions_v0_1.json`) | TS: 32 checks passed; Python: 10 passed |
| Energy on real exports | `uv run pytest tests/world/test_energy_reconcile.py` (12 tests, one real 1-lap export); the 2-lap 12-car runs at 120 and 10 Hz are scratch runs of `parc.world.energy_reconcile` over `WorldExportEngine` output | tests: 12 passed; scratch runs: zero findings, residuals in section 6 |
| Driver, racecraft, race control | `scripts/verify-race-craft.ts`, `verify-race-contact.ts`, `verify-ai-tuning.ts`, `verify-race-session.ts`, `verify-race-control.ts`, `verify-overtaking-rules.ts`; slow `verify-driver-laps.ts` | passed in the W0 gate run (`.parc/gates/W0.json`) (slow suite not part of it) |
| Determinism and the canonical race | `node --import tsx scripts/parc/verify-race-canonical.ts` (two runs byte-identical, another seed differs, no clock or path in the file, glue still matches `race-headless.ts`), `scripts/parc/verify-uuid-independence.ts`, `scripts/parc/determinism-audit.json` | `verify-race-canonical`: all checks passed (69.2 s) |
| Replay export | `node --import tsx scripts/parc/verify-race-export.ts`; `uv run pytest tests/world/test_export_engine.py tests/world/test_export_parquet.py tests/world/test_export_checks.py tests/world/test_contracts.py` | 212 checks passed, none failed (run in W1-j on the current tree). Python world and runs tests: 699 passed, 1 skipped (the slow g-g-v run) |
| g-g-v export | `node --import tsx scripts/parc/verify-ggv-export.ts`; `uv run pytest tests/world/test_ggv_export.py` (slow part: `PARC_RUN_SLOW_WORLD=1`) | `verify-ggv-export`: all checks passed |
| Allowlist and safety | `uv run pytest tests/world/test_adapter.py tests/world/test_safety.py tests/world/test_world_notices.py` | passed (part of the 699) |

**Template rows**

| Test | Command | Commit/config/seed | Expected | Observed | Status |
|---|---|---|---|---|---|
| Upstream verify | `cd world && npm run verify` | 70b4bf7, unmodified | all pass | `.parc/gates/W0.json`: 87 of 89 suites pass; the 2 failures are the licence-excluded sound pack (D41), owner-accepted | PARTIAL (accepted exceptions); not re-run on the current tree |
| Same-seed replay | `scripts/parc/verify-race-canonical.ts`, `verify-race-export.ts` | 70b4bf7, seed 1 and 2 | identical bytes | identical; seed 1 `sha256:dcad55fe...`, seed 2 `sha256:bb75c5d6...`; the export's race.json equals the canonical race.json at 120, 30 and 10 Hz | PASS |
| 22-car full race | none | | all entrants | the World runs 1 to 12 cars (named roster 11, `ai-opponents.ts:92-113`); a real 12-car 2-lap export ran at 120 and 10 Hz | NOT POSSIBLE AT PIN |
| Energy conservation | `verify-conventions.ts`, `test_conventions_fixture.py`, `test_energy_reconcile.py` | f12026-car, seed 1 | residual within 1e-6 J (fixture), 1e-9 MJ per step (exports) | fixture closes exactly; real exports 1.6e-14 MJ per step, 7.9e-4 MJ per race from the unobservable crossing step | PASS (with the crossing allowance) |
| ERS cap sweep | `scripts/verify-f12026-car.ts:243-248` | | zero violations | the deploy cap is tested for one lap; the fixture exercises both caps' arithmetic; no real run reached either cap (max 5.79 MJ deploy, 2.98 MJ harvest in 2 laps) | PARTIAL |
| Pit / tyre inventory | none | | | no such feature | NOT POSSIBLE AT PIN |
| SC/VSC transition | none | | | no such feature | NOT POSSIBLE AT PIN |
| Export contract | the replay and g-g-v rows above | | schema and hash validation | built and checked; `race.json` hash recorded in the manifest | PASS |
