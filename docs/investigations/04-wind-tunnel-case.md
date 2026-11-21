# 04: What the Inductiva wind-tunnel case computes, and whether it can inform this project

Investigation date: 2026-11-21. Machine-readable record: `04-wind-tunnel-case.json`. Parents: 01. No simulation was run and no account was created.

## A. Investigation identification

| Field | Value |
|---|---|
| Feature | `references/wind-tunnel`: OpenFOAM steady RANS case with a generic F1-shaped mesh |
| Objective | Establish what a run produces, how it maps onto C_D·A and C_L·A in `MATHEMATICAL_MODEL.md` section 4, the effect of its simplifications, whether any use is defensible, and where it could run |
| Target path | `references/wind-tunnel` |
| Document | `docs/MATHEMATICAL_MODEL.md` sections 4 and 9 |
| Parents | 01 |
| Status | completed (by reading; no run) |

## B. Conceptual understanding

A wind-tunnel computation solves for the steady air flow around a fixed shape and integrates surface pressure and shear into a force. Divided by dynamic pressure, the force gives drag and lift coefficients. The vehicle layer in this project never sees a car's shape: it sees mass-normalised effects (C_D·A/m, μ·C_L·A/m) through speed traces. The only quantity that both sides can talk about without the mass is the **lift-to-drag ratio** L/D = C_L·A / C_D·A. That ratio is the one point of contact, and C3 shows the telemetry side can estimate it too.

## C. Mathematical formulation

### C1. What a run outputs

`forceCoeffs` (`windtunnel/templates/system/forceCoeffs.jinja`) reports, every iteration:

```
C_D = F_x / (½ ρ U² A_ref),    C_L = F_z / (½ ρ U² A_ref)
```

| Symbol | Meaning in this case | Unit |
|---|---|---|
| U | `magUInf` = `wind_speed` (run.py default **10 m/s**, `run.py:13`) | m/s |
| A_ref | `area` = the model's frontal area projected on the inlet plane, computed by `pre_processing.compute_projected_area` | m² |
| ρ | `rhoInf 1` (kinematic, incompressible); cancels | — |
| F_z | force along `liftDir (0 0 1)`: positive is **up**, so downforce gives C_L < 0 | N per unit density |

### C2. Mapping to section 4

The mesh is **rescaled before running**: `normalize_mesh` fits it inside (10, 2, 1) m (`windtunnel.py:60-62` × the 20 × 10 × 8 m tunnel). For `f1_car.obj` (5.680 × 2.039 × 1.192 m, measured), the scale factor is s = min(10/5.68, 2/2.039, 1/1.192) = **0.839**, set by the height. The model is 4.77 m long.

```
C_D·A (full size) = C_D · A_ref,model / s²
C_L·A (full size) = −C_L · A_ref,model / s²       (downforce positive)
L/D = −C_L / C_D                                   (independent of A_ref and s)
```

Section 4 estimates C_D·A/m and μ·C_L·A/m. Without mass, only **L/D** connects. Measured on the mesh: full-scale frontal area 1.626 m² (rasterised y–z projection at 5 mm), 1.144 m² at model scale.

### C3. The same ratio from telemetry (derived)

From section 4.1 (straights) and 4.4 (cornering line a_y = c₀ + c₁·v²):

```
κ_D = (ρ/2)·C_D·A/m          (straights)
c₀  = μ·g                    (cornering intercept)
c₁  = μ·(ρ/2)·C_L·A/m        (cornering slope)
⇒  L/D_telemetry = (c₁ / κ_D) · (g / c₀)          dimensionless: (1/m)/(1/m) · (m/s²)/(m/s²) ✓
```

**So the vehicle layer predicts a value that a wind tunnel can contradict.** It is a falsification test of the reduced model (same μ multiplying mechanical and aero load), not a parameter source. Caveats:

- In 2026, drag on straights (low-drag mode) is not the drag in corners. Use 2023 to 2025 only, and only straights with DRS closed. The `drs` field exists for those years (investigation 03).
- Grip falls with load (`MATHEMATICAL_MODEL.md` 4.4), which bends the cornering line and biases c₁. Investigation 05 found sampling biases c₁ too: −5 % in a toy.

### C4. Reynolds number

Re = U·L/ν, ν = 1.5 × 10⁻⁵ m²/s (`transportProperties`).

| Case | U (m/s) | L (m) | Re |
|---|---|---|---|
| Default run | 10 | 4.77 | 3.2 × 10⁶ |
| Static case as copied | 20 | — (motorbike, see D) | — |
| Racing, full size | 80 | 5.68 | 3.0 × 10⁷ |

A factor of about 9.5. With wall functions (`nutkWallFunction`) and one surface layer, the solution is not resolving the boundary layer that Re would change. At this mesh, discretisation error is expected to dominate any Re effect; that expectation is **unverified**.

## D. Data and evidence (observed by reading the files)

| Item | What the files say |
|---|---|
| Solver | `simpleFoam`, steady incompressible SIMPLE; `potentialFoam` initialisation (`windtunnel.py:142-151`) |
| Turbulence | RAS k-ω SST (`templates/constant/turbulenceProperties`) |
| Wall treatment | `nutkWallFunction`; `nSurfaceLayers 1` |
| Ground | `lowerWall` fixedValue = free-stream velocity: **moving ground** ✓ |
| Car | `noSlip`, a single wall: **wheels static**, no rotating-wall condition |
| Domain | 20 × 10 × 8 m; car centred, front 3.6 m from the inlet, about 11.6 m to the outlet; blockage 1.43 % (measured frontal area / section) |
| Mesh | background 20 × 8 × 8 cells (1.0 × 1.25 × 1.0 m); whole-domain box at level `resolution − 1`; surface at levels (`resolution`, `resolution + 1`); `maxGlobalCells 2,000,000` |
| Finest surface cell | ~6.2 cm at resolution 3 (default), ~3.1 cm at 4, ~1.6 cm at 5 (maximum allowed, `run.py:31`) |
| Iterations | `endTime = num_iterations`, default and minimum **50** (`run.py:17, 33`). **No `residualControl`**: nothing checks convergence |
| Reference values | A_ref, l_ref and U are filled from the scaled mesh in the templates (correct). **The static `assets/openfoam_input` case is different**: `magUInf 20`, `Aref 0.75`, `lRef 1.42`, `endTime 100`, and its `triSurface/motorBike.obj` is the **motorbike** (2.04 × 0.68 × 1.35 m, measured), not the F1 car |
| OpenFOAM flavour | openfoam.org headers "Version: 6"; templates use `turbulenceProperties` (pre-v8 naming), while the static case uses `momentumTransport` (v8+ naming) |
| Car mesh | 84,576 vertices, 102,081 faces; surface area 45.5 m² at full size (high for a car; it may contain internal faces, **unverified**); generic shape, not any team's car; resemblance to a 2026 car **not established** |

Two corrections to the summary you were given. First, the default run is at **10 m/s**, not 20 m/s; 20 m/s is the motorbike case. Second, **running `assets/openfoam_input` as copied on a cluster would simulate the motorbike**. To run the F1 car without Inductiva, the templates must be rendered with the rescaled `f1_car.obj`. That is plain Jinja plus the mesh preprocessing; the `inductiva` package itself is not needed for those two steps.

## E. Identifiability

| Quantity | Class | Reasoning |
|---|---|---|
| C_D, C_L of this generic mesh in this setup | calculable (by running) | with an unknown discretisation and convergence error until a study is done |
| L/D of this generic mesh | calculable, same caveat | ratio cancels A_ref and scale |
| C_D·A, C_L·A of any real car | **not identifiable** from this case | shape is generic; ride height, rake, wing settings, rotating wheels absent |
| Sensitivity of L/D to Re | weakly identifiable | would need runs at several U on a converged mesh |
| μ, mass, power | not addressed | outside aerodynamics |

## F. Predictive interpretation

A converged run predicts the forces on *that* shape, in *that* tunnel, with static wheels. Each simplification moves the answer in a direction that cannot be bounded without further runs. Static wheels alter wheel-wake drag and lift, a single mesh state has no ride-height sensitivity (which matters for ground-effect floors), and 50 unchecked iterations may stop on a transient. **Defensible use: at most an order-of-magnitude sanity band on L/D for a generic open-wheel shape**, used as one side of the C3 falsification test. It is never a parameter in the simulator. As the case stands, without a convergence study, it supports **nothing quantitative**.

## G. Validation and falsifiability (if it is ever run)

1. **Iteration convergence:** C_D and C_L over the last 20 % of iterations vary by less than 1 %. If not, the run is not reported.
2. **Grid convergence:** resolutions 3, 4 and 5. Report Richardson extrapolation, or the spread, as the error band; if 4 to 5 changes L/D by more than the band claimed, the band is wrong.
3. **Sanity:** the motorbike case (as copied) against the published OpenFOAM motorBike tutorial coefficients. This checks the toolchain before the car is run. Those reference values were not looked up here.
4. **Falsification of the vehicle layer (C3):** if L/D from 2023 to 2025 telemetry falls outside the converged wind-tunnel band *by more than both error bands*, one of the two models is wrong. The report must say which assumption is suspected (load sensitivity, sampling, static wheels).

## H. Relationship to the project

- Out of scope for version one: `SPEC.md` excludes aerodynamic simulation. The roadmap "Lap and aero simulation" module (`PLAN.md:1394`) is where it would belong.
- Upstream: investigation 05 (sampling bias of c₁), investigation 03 (`drs` for clean straights).
- Downstream: only the C3 consistency check.
- Licence: the repo has no licence file (`references/REFERENCES.md`), so the mesh is for reading and running only. Uploading it to a cloud service is a form of sharing it with a third party, which a person should decide on.

## I. Findings

- **Established (read):** solver, turbulence model, wall treatment, moving ground, static wheels, domain, mesh levels, 50-iteration default with no convergence check, 10 m/s default, rescaling to s = 0.839, the static case being the motorbike.
- **Measured (computed on the mesh):** car size 5.68 × 2.04 × 1.19 m; frontal area 1.626 m² full size; blockage 1.43 %; surface cells ~8 k / 33 k / 131 k at resolutions 3 / 4 / 5 (area ÷ finest cell face).
- **Derived:** the mapping in C2; L/D_telemetry = (c₁/κ_D)(g/c₀); Re factor about 9.5.
- **Not established:** any coefficient value; convergence; how closely the shape resembles a 2026 car.

## J. Implementation implications, and where to run it

**Recommendation: do not run it now.** It cannot inform version one. Its only use, the C3 cross-check, needs the vehicle layer, which is a roadmap module. Revisit when L/D from telemetry exists.

If it is run later:

| Option | Account | What leaves the machine | Cost | Rough time (unverified) |
|---|---|---|---|---|
| Inductiva cloud | yes, plus API key | the mesh and case (licence question above) | pricing not found | queue plus minutes per run |
| OpenFOAM on the Plaksha cluster | no | nothing | none | minutes for resolution 3; up to hours for resolution 5 at the 2 M-cell cap with hundreds of iterations |
| This 8 GB Mac (Docker OpenFOAM) | no | nothing | none | resolution 3 plausible; resolution 5 at ~2 M cells is tight on memory and slow |

**Cluster preferred**, as you suggested. It needs an openfoam.org build that accepts the templates' `turbulenceProperties` (v6 or v7 naming), or a small edit for v8+. It also needs the templates rendered with the F1 mesh, not the copied motorbike case. Time figures are order-of-magnitude guesses, not measurements.
