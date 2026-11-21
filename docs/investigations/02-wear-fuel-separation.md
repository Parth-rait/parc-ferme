# 02: How fast tyre wear and fuel separate, what a pre-stop recommendation can carry, and practice laps

Investigation date: 2026-11-21. Machine-readable record: `02-wear-fuel-separation.json`. Parent: 01.

Scripts run in the session scratchpad with `uv run --no-project --with numpy python -I` (`inv02.py`, `inv02b.py`). All parameter values in them are **illustrative inputs to test structure, not evidence about real cars**.

## A. Investigation identification

| Field | Value |
|---|---|
| Feature | Identifiability of the Task 8 lap-time model as a race unfolds; treatment of practice laps |
| Objective | Measure how quickly the fuel prior stops controlling the fitted wear rates as stops accumulate; find which parameter actually limits pre-stop pit advice; decide how practice laps can enter the fit without bias |
| Target path | `parc/f1/model/laptime.py` (Task 8, not built), `parc/f1/model/params.py` (Task 9) |
| Document | `docs/MATHEMATICAL_MODEL.md` sections 3.2, 3.5, 9 |
| Parents | 01 |
| Status | completed for the toy designs; nothing measured on real races |

## B. Conceptual understanding

Investigation 01 showed that inside one stint the data sees only k − f, because tyre age and laps remaining move in lock-step. The question left open was *how long* that lasts in a real field, and whether it matters for decisions. This investigation answers both and finds that the fuel split is a smaller problem than a second one 01 noted but did not size: **before anyone stops, the difference between compound offsets is not identified at all**, and the pit window depends on it directly.

Intuition: a stop is an experiment. At the stop, age jumps to zero while laps remaining carries on, so the jump in lap time reveals wear (k) separately from fuel (f). The first few stops in the field are enough for this. A stop also puts a driver on a second compound, which is the only way to tell "this compound is faster" from "this car is faster".

## C. Mathematical formulation

Model (as in 01 and `MATHEMATICAL_MODEL.md` 3.1): `t_i = b_d + o_c + k_c·a_i + f·r_i + ε_i`.

### C1. The prior as a Gaussian, and prior influence

The ridge in `PLAN.md` Task 8 is the posterior mode under independent Gaussian priors. Writing each prior as a standard deviation τ_j in physical units, the penalty on parameter j is λ_j = σ²/τ_j² (zero on driver bases). With Λ = diag(λ):

```
β̂ = (XᵀX + Λ)⁻¹ (Xᵀy + Λβ₀)
∂β̂/∂β₀ = H = (XᵀX + Λ)⁻¹ Λ          (prior-influence matrix, dimensionless)
Cov(β̂ | data) = σ² (XᵀX + Λ)⁻¹
```

H[j, j] = 1 means parameter j is the prior; 0 means the data alone. H[k_c, f] is how much the fitted wear rate moves when the *fuel* prior moves: the cross-talk 01 found.

### C2. Closed form before any stop

Before stops, the data fixes c_i = k_i − f for each of the n compounds in use and leaves one free direction (shift all k_i and f together). Minimising the prior penalty along that direction:

```
f̂ = [ Σ_i (k0_i − c_i)/τ_k² + f0/τ_f² ] / [ n/τ_k² + 1/τ_f² ]
∂k̂_i/∂f0 = ∂f̂/∂f0 = τ_k² / (n·τ_f² + τ_k²)
```

With n = 2 compounds and τ_k = τ_f this is 1/3. **Computed: 0.324 to 0.332** in check A (below), matching.

### C3. What a fuel-prior error does to decisions

Continuous one-stop approximation, linear wear, stint 1 on compound 1 of length s, stint 2 of length T − s, Δo = o₂ − o₁:

```
time(s) = o₁s + k₁s²/2 + o₂(T−s) + k₂(T−s)²/2 + const
s* = (k₂T + Δo) / (k₁ + k₂)
```

Units: (s/lap·laps + s)/(s/lap) = laps ✓. If the fuel prior is off by δ before stops, both wear rates are off by δ (C2, when unseparated):

```
∂s*/∂δ = (T − 2s*) / (k₁ + k₂)          (derived)
∂s*/∂Δo = 1 / (k₁ + k₂)
cost of stopping Δs laps from s*: (k₁ + k₂)·Δs²/2   seconds
```

So a uniform wear error barely moves a stop near half distance, but an offset error moves it by 1/(k₁ + k₂) laps per second of error: about 12.5 laps per second at k₁ + k₂ = 0.08 s/lap.

The number of stops is where a uniform wear error bites. For n stops in equal stints, total wear cost is k·T²/(2(n+1)), so between two strategies with stint lengths {L} and {L'}:

```
Δ(time₁ − time₂) = (δ/2)·(Σ L² − Σ L'²)
```

And minimising k·T²/(2(n+1)) + n·L_pit over n gives the stop-count law

```
n* + 1 = T·√( k / (2·L_pit) )                         (derived)
```

Dimensional check: a stint's wear cost Σ k·a = k·L²/2 is (s per lap of age) × (laps of age) × (number of laps) = s, so (n+1)² = k·T²/(2·L_pit) is s/s, dimensionless ✓. The number of stops grows with √k, with T, and with 1/√L_pit. Under a safety car, L_pit falls by the factor 0.55 (default, 3.3), so the optimum rises by 1/√0.55 = 1.35: the reason safety cars trigger stops.

### C4. Single `strength` across mixed units (derived, from `PLAN.md` Task 8 `Priors.strength`)

The plan uses one `strength` λ for every tyre and fuel coefficient. That fixes the same numeric prior sd σ/√λ for o_c (s), k_c (s/lap), q_c (s/lap²) and f (s/lap). A prior sd of 0.03 is tight for k_c but, for q_c over a 25-lap stint, allows q·a² up to 0.03 × 625 ≈ 19 s: effectively no prior. Because q_c and k_c are nearly collinear over short stints (01, E), q_c is then free to absorb wear that belongs to k_c. **Recommendation:** priors as standard deviations per parameter in physical units.

### C5. Practice laps

In a practice long run, fuel burns as in the race, so lap time changes by k − f per lap, as in a race stint. Its fuel load at the start is unknown (data rule: no fuel data). Writing the practice stint's unknown starting fuel as r₀ laps:

```
t = b_d + δ_session + o_c + k·a + f·(r₀ − j)
  = [b_d + δ_session + f·r₀] + o_c + (k − f)·j       (j laps into the run, a = j + age at start)
```

The bracket is one unknown intercept per practice stint. Treating the run as race laps with r = T − session lap (option i) forces that bracket to equal b_d + f·(T − lap), which is false; the mismatch is pushed into f, k and b_d. Giving each practice stint its own intercept (option ii) is exact and adds information about k − f only, never about f alone or about o_c.

## D. Data and evidence

- Observed (this session, OpenF1 small requests, see investigation 03): stints carry `tyre_age_at_start` and compound; `pit.lap_number` is the in-lap; `laps.is_pit_out_lap` marks the out-lap. So a, r, the in-lap and the out-lap are directly calculable as the plan assumes.
- Not observed: fuel load, practice fuel programmes, track evolution. Track rubbering-in that is linear in lap number is exactly collinear with f·r (r = T − lap), so **the fitted f is fuel effect minus track evolution, never fuel alone**. This is harmless for comparing strategies (both terms are the same for every strategy) but it matters for the k/f split, because it is the combined value that the prior on f should describe.
- Assumed for the checks: one-stop races, starts split half M and half H, stop laps uniform in a window, Gaussian noise σ = 0.15 s (as in the planned synthetic fixture, `PLAN.md` Task 5) or 0.30 s.

## E. Identifiability

| Quantity | Before any stop | After a few stops (3 of 20 in check A) |
|---|---|---|
| k_c − f, compounds in use | estimable | estimable |
| k_c and f separately | **prior-controlled**: ∂k̂/∂f₀ = τ_k²/(nτ_f² + τ_k²) ≈ 1/3 | estimable: ∂k̂/∂f₀ = 0.02 (σ 0.15) to 0.07 (σ 0.30) |
| o_H − o_M | **unidentified**: prior share 1.000, sd = √2 × prior sd | estimable: prior share 0.009, sd 0.066 s |
| k_c for a compound nobody has run | prior | prior until someone runs it |
| f (fuel minus track evolution) | prior-controlled | estimable, but only as the combination |
| Practice stint intercept | per stint; uninformative about f or o_c | — |

Coupling (pre-stop): the null space is spanned by (Δk_M, Δk_H, Δf) = (1, 1, 1) and by (Δo_M, Δo_H, Δb_d) = (1, 0, −1 for M starters) and (0, 1, −1 for H starters).

## F. Predictive interpretation

- Within the current stint, predictions do not depend on the split (only k − f enters). The split matters only for laps after a hypothetical stop, which is exactly what pit advice evaluates.
- **Pre-stop pit timing is limited by the compound offset, not the fuel split.** In check E, one prior sd of 0.5 s on each offset gives sd(o_H − o_M) = 0.71 s, which is ±8.8 laps of pit window at k₁ + k₂ = 0.08 s/lap. By contrast a 0.02 s/lap fuel-prior error moved the window by at most 0.9 laps and cost at most 0.05 s (check C).
- **Pre-stop stop-count advice is limited by the fuel split.** A 0.01 to 0.02 s/lap uniform wear error moved the one-stop versus two-stop gap by 2.7 to 5.4 s over 57 laps (check D), a sizeable fraction of a 22 s pit loss.
- Both limits vanish quickly: by the third stop in a 20-car field the prior shares fall below 0.03 (σ 0.15) or 0.08 (σ 0.30).

## G. Validation and falsifiability

Computations run (exact results):

| # | Setup | Result |
|---|---|---|
| A | 20 drivers, 57 laps, one stop each in laps 14 to 34 (seed 0), σ 0.15, prior sd: offsets 0.5 s, wear 0.03, fuel 0.03 | ∂k̂_M/∂f₀: cut 8 to 15 (0 stops) 0.324 to 0.332; cut 18 (3 stops) 0.021; cut 21 (5) 0.007; cut 25 (6) 0.003; cut 30 (14) 0.001. sd(k̂_M): 0.0185 → 0.0049 → 0.0031 → 0.0016 → 0.0008 s/lap at full distance. Rank 22 before stops, 24 after, of 25 used columns |
| A2 | as A, σ 0.30 | ∂k̂_M/∂f₀: 0.329 (0 stops), 0.070 (3), 0.025 (5), 0.012 (6), 0.003 (14) |
| B | Syn GP 1-like: 6 drivers, 30 laps, one stop each in laps 10 to 20, σ 0.15, full race, three seeds | sd(f̂) 0.0016 to 0.0017; sd(k̂_M) 0.0038 to 0.0042; prior pull on k_M 0.003 (τ 0.03) or 0.000 (τ 1.0) |
| C | one-stop window, T 57, Δo 0.6 s | k = (0.05, 0.03): shift ≤ 0.4 laps for δ = ±0.02; k = (0.08, 0.05): shift −0.9 to +0.5 laps, cost ≤ 0.05 s |
| D | stop-count gap, equal stints | T 57: 2.71 s (δ 0.01), 5.42 s (δ 0.02); T 70: 4.08, 8.17 s; T 44: 1.61, 3.23 s |
| E | o_H − o_M, half the field on each start compound | cut 12 and 15: sd 0.707 s, prior share 1.000; cut 18: 0.066 s, 0.009; cut 21: 0.042 s, 0.003; cut 30: 0.024 s, 0.001 |
| F | noise-free; fuel prior wrong by −0.03 s/lap; FP2 runs of 12 laps on M, true starting fuel 25 laps, practice 1.0 s slower | cut 57 race only: all biases 0.0000. Option (i) pooled with r = T − session lap: bias k_M −0.0076, k_M − f −0.0064, base +0.131 s, **even at full distance**. Option (ii) own intercept per practice stint: all biases 0.0000. At cut 15, (ii) equals race-only (f bias −0.0101 = −0.03 × 1/3, as C2 predicts); (i) worsens it to −0.0155 |

**On the planned Task 8 test** (`test_fit_recovers_known_parameters`, tolerance 0.01 on k_M and f): check B gives sd(k̂_M) ≈ 0.004, so the tolerance is about 2.4 sd. It should pass for a well-spread stop pattern, but a fixture where all six drivers stop on the same lap would be close to the edge. The generator should assert a spread of stop laps.

Failure conditions, each written to become an automated test:

1. On a synthetic race at a cut before any stop, the fit reports k_c and f as prior-dominated **and** o_c differences as unidentified, whatever the clean-lap count.
2. After three or more stops on varied laps, the reported prior influence ∂k̂/∂f₀ is below 0.1 (σ ≤ 0.3).
3. Moving the fuel prior by ±0.02 before stops leaves the recommended stop *lap* within 1 lap of itself but the recommended stop *count* is flagged as prior-sensitive whenever the one- and two-stop values differ by less than (0.01/2)(ΣL² − ΣL'²).
4. Adding practice stints with their own intercepts to a noise-free race changes no fitted race parameter by more than 1e-6.
5. Pooling practice with r = T − session lap biases a noise-free fit (a test that the *wrong* option is detectable, so nobody reintroduces it).

## H. Relationship to the project

- Upstream: Task 6 gold `laps` (a, r, in-lap and out-lap flags), Task 4 cut.
- Downstream: Task 9 `build_params` (fits race plus practice), Task 10 engine, Task 12 recommendations and the "not distinguishable" rule, Task 17 briefs (what confidence is stated).
- Duplication risk: none; this refines Task 8, it does not add a model.
- Notes for the product, for a person to decide. This investigation changes nothing in the product (`docs/MATHS_DATA_PIPELINE.md`):
  1. `LapModel.priors_dominant` should be computed from prior influence (diagonal of H, plus H[k_c, f]), not from `min_clean_laps`. A natural threshold: flag when influence > 0.5.
  2. Add an identified/unidentified flag for compound offset *differences*.
  3. `Priors.strength` → per-parameter prior sds in physical units.
  4. `build_params` should give each practice stint its own intercept (option ii), or exclude practice. Never option (i).

## I. Findings

- **Derived:** C2 closed form for prior cross-talk before stops; C3 window, stop-count and safety-car results; C4 mixed-unit penalty problem; C5 practice decomposition; fitted f is fuel minus linear track evolution.
- **Checked (toy):** separation arrives with the first three stops in a 20-car field; pre-stop offset differences are entirely prior; option (i) for practice biases even full-race fits, option (ii) does not.
- **Estimated (toy values only):** offset error dominates pre-stop window error by about an order of magnitude; fuel-split error matters for stop count, 2.7 to 8.2 s per 0.01 to 0.02 s/lap over 44 to 70 laps.
- **Hypotheses:** real races, with more noise, traffic and non-linear wear, will need more stops than three for the same separation; practice runs on a driver's *second* race compound could identify that compound's k − f before the stop.
- **Unknown:** real values of σ, k, f and the spread of real stop laps; how much wear is non-linear.
- **Not established:** anything about real races.

## J. Implementation implications (recommendation, not permission)

**For the maths system:** its lap-time decomposition (R3 in `docs/MATHS_DATA_PIPELINE.md`) reports, for every fit:
- the prior influence on each k_c;
- whether each offset difference is identified;
- the C3 sensitivity of stop count.

Practice stints get their own intercepts. Analysis A4 repeats checks A and E on real 2023–2024 races.

**For the product:** the notes in H are information for a person. Whether any of it enters the product is their decision.
