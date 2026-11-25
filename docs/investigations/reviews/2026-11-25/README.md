# Review of 25 November 2026 (third pass)

The third-pass revision of `docs/MATHEMATICAL_MODEL.md` was applied on 25 November. `third-pass.diff` in this folder is the exact change to the model, and reverses with `patch -R`. The research registry was updated to match. No product document (PLAN.md, CLAUDE.md, SPEC.md, AGENTS.md, HLD.md, LLD.md) was changed: model section 11 lists where they now differ, for a person to decide.

Four inputs were checked claim by claim:

- the third external review (of `RESEARCH_REGISTRY.md` and the model);
- the fourth external review (of the proposed revision);
- Mechanical Engineering Review Part 1 rev. 2, with its script;
- the errors in the model found by the review of 24 November.

Regulations were read in FIA Section C Issue 21 (19 October 2026), and data fields in the OpenF1 documentation (read 25 November 2026). Every new number comes from the scripts in `scripts/`, with outputs in `results/`.

The identities P1 to P32 are computer-checked: SymPy symbolic algebra, and the Z3 solver for inequalities, under the assumptions stated with each. They show the algebra follows from those assumptions. They do not show the physical assumptions, the code or the numbers are right.

## 1. Fourth external review

| Claim | Verdict | Evidence | Section |
|---|---|---|---|
| A. `tyre_age_at_start` is in laps completed, not green-lap equivalents | Held | OpenF1 docs. Stints also carry no tyre-set identifier, so earlier use cannot be read directly | 3.1 |
| A. Restrict calibration to new sets as an option | Rejected on evidence | c10 S4: RMSE 0.0080 against 0.0028. Dropping used sets removes one stint of many cars, and with it the stop that separates wear from fuel | 3.1 |
| B. The friction ellipse factor e belongs in the traction limit's denominator too | Held | P28 | 4.1 |
| B. Load transfer should come from the net acceleration, giving a_x ≤ μe(A − Dh/ℓ)/(1 − μeh/ℓ) − D | Did not hold | P27, a full pitch-moment balance: the gain is [(F_x − F_rr)·h + F_D·(h_D − h)]/ℓ. With drag at the centre-of-gravity height this is the tyre force, not m·a_net: at a steady top speed it gives F_D·h/ℓ, while the proposed formula gives zero | 4.1 |
| B. Braking transfer should use the total deceleration | Did not hold | P27 with F_x = −m·b: it is the tyre braking force plus rolling resistance (P32) | 4.5 |
| B. State straight-line braking, or carry per-axle ellipse factors | Held | P32 | 4.5 |
| C. σ² is a Student-t scale, not the variance | Held | P29: Var = ν/(ν − 2)·σ² | 3.1 |
| C. The Gaussian √(1 − ρ²) first-row scaling is not exact with t innovations | Held | P30 (for ν > 4; t_4's kurtosis is infinite, but the scaling is still Gaussian-only). Conditional likelihood adopted; it costs about 2 % RMSE in c10 | 3.1 |
| D. C4.6 wording too broad | Held | Issue 21: 5 kg in a TTCS with a declared heat hazard; 2 kg in any LTCS or TTCS without one, at a competition where a hazard was declared for any session | 4.1, 10 |
| E. The 1.49 multiplier is not general | Held | P31; c8: R runs 1.22 to 1.73 over the prior ranges | 4.4 |
| F. C4.1 does not set m_ref | Held | Wording fixed | 4.1, 4.10 |
| Smaller 1. The rounding rule is not documented; the mean result holds only in c9 | Held | OpenF1 docs state the unit only. c9 now runs both rounding and truncation | 4.6 |
| Smaller 2. Section 9.2 should separate sampling bias from quantisation | Held | Wording fixed | 9.2 |
| Smaller 3. The robust likelihood does not handle structured pace management | Held | Added, and listed as open | 3.1, 8 |
| Smaller 4. Report uncertainty on the c10 RMSEs | Held | Bootstrap intervals and paired comparisons: the three robust estimators are not distinguishable | 3.1 |
| Describe P1 to P26 as computer-checked, not a formal proof | Held | Wording fixed | revision paragraph |

Found while checking B: the axle car (c8) also took longitudinal transfer from the net acceleration. Fixed to use the tyre force. Its numbers changed:

- lateral load transfer: 0.75 s becomes 0.80 s;
- longitudinal transfer, traction gain: 0.26 s becomes 0.23 s;
- longitudinal transfer, braking cost: 0.16 s becomes 0.06 s, so the net 0.10 s becomes 0.18 s;
- fixed brake balance: 0.09 s becomes 0.07 s.

The third pass also said "the better-fitting fit was the wrong one". That came from using the equal-load factor. With the per-wheel ratio and the true priors the consistent fit is the closest (RMS 0.13). Across 81 prior combinations, though, the best-fitting one is still not the true one (+3.8 % against +2.4 %), so the priors cannot come from the fit.

## 2. Third external review

| Claim | Verdict | Evidence | Section |
|---|---|---|---|
| "The recorded minimum always overstates the true one" is too strong | Held | P24; c9 | 4.6 |
| AR(1) with Student-t is underspecified | Held | Likelihoods and estimators written out; P20, P29, P30; c10 | 3.1 |
| A residual-based clean-lap cut can select on the model | Held, and measured | c10 S2: 7.9 % of late-stint medium laps dropped against 4.9 % of the rest | 3.1 |
| The vehicle layer has no reference mass | Held | P23; c8 E3: a per-kg point mass gives no fuel effect at all | 4.1 |
| C4.1 is cited to Issue 17 | Held; the value is the same in Issue 21 | Issue 21 | 4.1 |
| C5.2.5, the partial-load fuel-flow limit, is missing | Held; text read in Issue 21 | P25 | 10 |
| Part 1 rev. 2 identified C5.2.5 | Did not hold; the fourth review withdrew it | Part 1 rev. 2 does not mention C5.2.5 | — |
| Cappello and Hoegh's journal version exists and its DOI resolves | Held | Journal of Sports Analytics, DOI 10.1177/22150218261446170, online 27 April 2026 (ACM and ResearchGate listings) | 3.1 |
| The journal version evaluates 19 race sessions against an AR(1) benchmark | Not verified | The publisher page refused automated access. arXiv v1 uses rolling-origin folds within one race against an ARIMA(2,1,2) baseline | not relied on |
| Registry items: verification states, licences, missing sources, pinning, the PLAN.md interface rule | Not addressed | Out of scope by request: only the maths changes | — |

## 3. Mechanical review Part 1 rev. 2

Absorbed:

- Per-kg parameter drift over a race, which applies to P/m too (P12, P23).
- The holdout conflict when refitting per circuit.
- Low fuel burn on SC and VSC laps.
- App. C1, C4.5.2, C4.6 and C4.7.
- A start-fuel error is an offset, not a slope (P14).

Not adopted:

- Power-law load sensitivity, and fitting its exponent: the exponent and κ_L correlate at −0.98, and the Magic Formula is linear in load.
- The S10 noise-floor argument for elevation: a 5 s windowed fit has about 0.0013 g of noise.
- The averaged racing line as a "corrected method".

## 4. Errors in the model from the 24 November review

| # | Error | Status |
|---|---|---|
| 1 | Traction limit without longitudinal load transfer | Fixed from a pitch-moment balance (P27, P28). Axle car: traction gain 0.23 s, braking cost 0.06 s, net 0.18 s |
| 2 | Load sensitivity reintroduces mass | Fixed (4.1, 4.4) |
| 3 | Tyre loads assumed equal | Fixed with the per-wheel multiplier (P31). κ_L band −6 to +8 % over the priors, against −14 % with a per-tyre prior and −36 % with constant μ |
| 4 | μ refitted on graded circuits | Fixed (4.10, 7) |
| 5 | No mass drift for race laps | Fixed (4.1) |
| 6 | SC laps counted as full laps | Fixed (3.1, 3.2, 3.4); bias −18 to −23 % in a toy |
| 7 | Prais–Winsten prior weight ambiguous | Fixed (3.1), including the Student-t scale |
| 8 | Heun table overstated its precision | Fixed: re-run on step-independent geometry; Heun at 1 m within 0.003 s |
| 9 | Fuel figures | Fixed (3.2) |
| 10 | C4.1 issue; whole-car ellipse on the rear axle | Issue fixed; per-axle ellipse in the axle car (4.12) and in the fixed-balance braking limit (P32) |

## 5. Checks

| Script | What it does | Run time |
|---|---|---|
| `scripts/proofs.py` | 58 computer checks of P1 to P34 (SymPy, Z3); P33 and P34 were added when the model was frozen | seconds |
| `scripts/c7_solver.py --fine` | Euler and Heun convergence on step-independent geometry | about 10 s |
| `scripts/c8_vehicle.py` | The axle car: cornering-line bias (E1), lap-time effects (E2), fuel sensitivity (E3), per-wheel multiplier over the priors (E4) | about 90 s |
| `scripts/c8b_lt_split.py` | Longitudinal load transfer split into traction and braking | about 45 s |
| `scripts/c8c_band.py` | κ_L band when the multiplier's priors do not match the world | seconds |
| `scripts/c9_apex_quant.py` | Apex minimum with irregular sampling, under rounding and under truncation | seconds |
| `scripts/c10_race.py 200` | Six estimators on 200 synthetic races per scenario: traffic, an unmodelled cliff, a safety car, used sets. Bootstrap intervals and paired comparisons | about 4 min |
| `scripts/numeric_checks.py --fine` | Kept from the comparison of the model with Part 1 rev. 2 (24 November): smoothing-loss split, apex scatter, power-law identifiability, windowed-fit noise. Its section A is superseded by c7 | about 10 s |

Each script writes its output to `results/`: proofs.py to `proofs_output.txt`, the others to a `.json` of the same name. `scripts/moment_check.py` is the stand-alone pitch-moment derivation behind P27; it prints only. Run from the repository root:

```
uv run --no-project --with numpy --with scipy --with sympy --with z3-solver==4.13.4.0 python -I docs/investigations/reviews/2026-11-25/scripts/<script>.py
```

Re-run on 25 November on a second machine (Linux arm64): the proofs, c7, c8, c8b, c8c, c9 and c10 (200 races per scenario) matched. Only numeric_checks' superseded section A moved, in its last digit.

`c8b_lt_split.py` and `c8c_band.py` import `c8_vehicle.py`, which imports `c7_solver.py`, so keep the scripts together.

## 6. Not verified

- The Nominal Tyre Mass value and teams' operating mass.
- The SC and VSC weights ω and φ, and the earlier-session conversion γ: the values in c10 are assumptions.
- OpenF1's speed quantisation rule.
- Every axle-car parameter, including the drag-centre height h_D, assumed equal to h.
- The journal version's evaluation of Cappello and Hoegh.
- Formal Lean proofs: the toolchain download was blocked.
- Every result here is on toy circuits and synthetic races. None is validated on real data.
