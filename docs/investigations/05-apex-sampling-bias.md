# 05: Apex sampling bias at about 3.7 Hz

Investigation date: 2026-11-21. Machine-readable record: `05-apex-sampling-bias.json`. Parents: 01, 03.

Script `inv05.py` in the session scratchpad, run with `uv run --no-project --with numpy python -I`. The car values are **game priors** from `references/apex-f1/src/physics/vehicle.js:26-36` (mass 798 kg, C_L·A 4.60 m², C_D·A 1.30 m², about 620 kW), with μ = 1.6 chosen by hand. They are **illustrative, not evidence about real cars**. The sampling pattern is real: the 228 inter-sample gaps from one minute of OpenF1 car_data (investigation 03).

## A. Investigation identification

| Field | Value |
|---|---|
| Feature | Bias in minimum corner speed, and hence in grip and downforce estimates, from sampling speed at ~3.7 Hz with integer km/h |
| Objective | Size the bias, check the claims in `MATHEMATICAL_MODEL.md` 4.6, and find its effect on the cornering line of 4.4 |
| Target path | vehicle layer (proposed, `parc/f1/model/vehicle.py`) |
| Document | `docs/MATHEMATICAL_MODEL.md` 4.4, 4.6 |
| Parents | 01, 03 |
| Status | completed in a toy world; not measured on real high-rate traces |

## B. Conceptual understanding

The slowest point of a corner happens between samples. The lowest *recorded* speed is therefore never below the true minimum: always an overestimate. How large the overestimate is depends on how sharply speed turns around at the apex. A long constant-radius corner holds a near-constant speed, so any sample on it reads the minimum. A corner whose curvature peaks at a point produces a V-shaped speed trace, braking straight into accelerating, and a sample usually misses the bottom of the V.

## C. Mathematical formulation

Δt is the sampling interval (s), t the time from the true apex, v₀ the true minimum (m/s).

**Smooth minimum** (assumed in 4.6): v(t) ≈ v₀ + ½·v̈·t². With the nearest sample at offset u ~ U(−Δt/2, Δt/2):

```
bias = ½·v̈·u²,   E[bias] = v̈·Δt²/24,   max = v̈·Δt²/8
```

v̈ in m/s³, Δt² in s²: m/s ✓. This is second order in Δt.

**Cusp minimum** (new, derived): braking at deceleration a_b into the apex, then accelerating at a_a:

```
v(t) = v₀ + a_b·|t|  (t < 0),    v₀ + a_a·t  (t > 0)
```

The two samples around the apex are at u and u − Δt, with u ~ U(0, Δt). The recorded minimum is min(a_a·u, a_b·(Δt − u)), and the crossover is at u* = a_b·Δt/(a_a + a_b). Integrating:

```
E[bias] = (Δt/2) · a_a·a_b / (a_a + a_b)            m/s² · s = m/s ✓
max bias = Δt · a_a·a_b / (a_a + a_b)
```

This is **first order in Δt**, so it is much larger than the smooth case. Numerical check (200,000 draws, Δt = 0.27 s): (a_a, a_b) = (19.1, 25.3) gave 1.4698 against the formula's 1.4693; (10, 40) gave 1.0784 against 1.0800; (30, 30) gave 2.0251 against 2.0250. The cusp is an upper bound: a real apex is somewhere between the smooth and cusp shapes.

**Effect on lateral acceleration:** a_y = v²κ, so a relative speed error δ gives ≈ 2δ relative error in a_y.

**Effect on the cornering line** (4.4): a_y,i = c₀ + c₁·v_i², with c₀ = μg and c₁ = μ·(ρ/2)·C_L·A/m. Each corner is biased by a different relative amount, so the line is shifted *and* tilted. The direction of the tilt depends on how the bias varies with corner speed, not on a general rule.

**Flat-out corners** (new): a corner with 1/R ≤ μ·κ_L, where κ_L = (ρ/2)·C_L·A/m, has no grip-limited speed. The car takes it at the speed set by power and drag, and a_y < the limit. Including it in the line corrupts the fit even with perfect data. In the toy, adding R = 180 and 250 m (both flat out) turned μ = 1.6 into **μ̂ = 1.87 and κ̂_L = 0.00184 against 0.00353, with exact speeds.**

## D. Data and evidence

- **Real (03):** inter-sample gaps median 0.240 s, mean 0.262 s, 90th percentile 0.400 s, maximum 0.88 s; speed rounded to whole km/h (± 0.14 m/s).
- **Toy:** a quasi-steady-state solver (section 5 of the maths doc) on a 600 m straight, one corner, 600 m straight, at 0.1 m steps. Two corner shapes with the same turning angle: `arc` (constant radius R) and `apex` (curvature rising linearly to 1/R at the apex and back). Eight corners from R = 15 m to 250 m. 400 random sampling phases per corner, each using a random window of the real gaps, then rounding to whole km/h.
- **Missing:** a real high-rate trace to downsample. LibreCorsa headless (`references/librecorsa-mit/scripts/race-headless.ts`) could provide a richer ground truth; it was not run.

## E. Identifiability

| Quantity | Class | Reasoning |
|---|---|---|
| Recorded minimum speed | directly observed | min of samples |
| True minimum speed | inferable under assumptions | needs an apex-shape model; bias depends on a_a, a_b and the shape |
| Size of the bias for a given corner | estimable | from the braking and acceleration slopes measured either side of the apex (the cusp formula), as an upper bound |
| Corner is grip-limited | calculable | throttle below 100 or braking present near the apex; flat out otherwise |

## F. Predictive interpretation: results

| Shape | R (m) | True v_min (m/s) | Mean bias (m/s) | 95th pct (m/s) | a_y bias |
|---|---|---|---|---|---|
| arc | 15 | 16.04 | +0.07 | +0.07 | +0.9 % |
| arc | 40 | 28.48 | +0.13 | +0.13 | +0.9 % |
| arc | 90 | 53.61 | +0.00 | +0.00 | +0.0 % |
| apex | 15 | 16.05 | +0.25 | +0.62 | +3.1 % |
| apex | 25 | 21.39 | +0.36 | +0.84 | +3.4 % |
| apex | 40 | 28.49 | +0.60 | +1.51 | +4.3 % |
| apex | 60 | 37.76 | +0.81 | +1.96 | +4.4 % |
| apex | 90 | 53.63 | +0.99 | +2.21 | +3.7 % |
| apex | 130 | 87.69 | +0.12 | +0.37 | +0.3 % |

On arcs, the "bias" is just rounding to whole km/h. For the apex at R = 60 m, the cusp bound with a_b ≈ 25.3 and a_a ≈ 19.1 m/s² is 1.4 m/s; the toy gave 0.81, inside the bound.

**Cornering line on the six grip-limited corners (R 15 to 130 m), 200 bootstrap draws of the sampled minima:**

| Shape | Speeds | μ̂ (true 1.6) | κ̂_L (true 0.00353 1/m) |
|---|---|---|---|
| arc | exact | 1.600 | 0.00353 |
| arc | sampled | 1.608 (+0.5 %) | 0.00351 (−0.6 %) |
| apex | exact | 1.601 | 0.00353 |
| apex | sampled | **1.669 (+4.3 %, sd 0.023)** | **0.00334 (−5.3 %, sd 0.00006)** |

In this toy, sampling **overstates grip and understates downforce**. The bias is several times the bootstrap spread, so it is systematic, not noise.

## G. Validation and falsifiability

Disagreements with the existing document, as the protocol requires:

1. `MATHEMATICAL_MODEL.md` 4.6 says the bias "is largest in fast corners". **Not in this toy.** The largest bias was in medium corners (R 40 to 90 m). At R = 130 m, the curvature changes over a long distance, so the speed trace is flat and the bias small. 4.6 assumed a smooth minimum, and the worst cases are cusps.
2. 4.6 says the bias "inflates the downforce slope". **In this toy it deflated it (−5.3 %).** The sign depends on how corner sharpness varies with speed across the circuit, so it cannot be stated in general.
3. 4.6 does not mention flat-out corners. They must be excluded, and that matters more than sampling: +17 % on μ with exact data.

Failure conditions, as tests:

1. Cusp formula: simulated mean of min(a_a·u, a_b·(Δt − u)) matches (Δt/2)·a_a·a_b/(a_a + a_b) within 0.5 %.
2. Recorded minimum ≥ true minimum − 0.14 m/s (rounding) in every synthetic draw.
3. A cornering-line fit including a corner with 1/R ≤ μκ_L is rejected by the estimator.
4. On a synthetic circuit with planted (μ, κ_L), the estimator either corrects the bias or reports intervals that contain the truth at the nominal rate. Reporting a ±0.02 interval around μ̂ = 1.669 when μ = 1.6 is a failure.
5. Downsampling a LibreCorsa high-rate trace to the real OpenF1 gap pattern reproduces the bias direction found here, or this investigation's conclusion is revised.

## H. Relationship to the project

The vehicle layer (research track) only. It also feeds the wind-tunnel cross-check (04, C3), whose telemetry L/D uses c₁/c₀ = κ_L/g: with this toy's biases, L/D would be understated by the same 5.3 % as κ_L. Nothing in version one depends on it.

## I. Findings

- **Derived:** cusp-apex bias E = (Δt/2)·a_a·a_b/(a_a + a_b), first order in Δt; smooth-apex mean v̈Δt²/24; flat-out exclusion condition 1/R ≤ μκ_L.
- **Checked (toy):** cusp formula numerically; arc bias negligible; apex bias 0.25 to 0.99 m/s mean, up to 2.2 m/s at the 95th percentile, 3 to 4.4 % in a_y; cornering line μ +4.3 %, κ_L −5.3 %.
- **Hypotheses:** real corners lie between arc and apex shapes; medium-speed corners carry the largest bias; the sign of the slope bias varies by circuit.
- **Not established:** any of this on real cars or real traces.

## J. Implementation implications (recommendation)

If the vehicle layer is built:

- Fit corner speeds with a model of the speed trace around the apex: braking and acceleration branches meeting at a minimum, fitted to all samples near the apex. Do not take the minimum sample.
- Or correct each corner by the cusp bound, carried as an asymmetric uncertainty.
- Exclude flat-out corners by throttle and brake.
- Validate on downsampled high-rate traces from LibreCorsa (failure condition 5) before any real number is reported.
