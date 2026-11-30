# The frozen comparison for the weekend prior (A2b)

Written on 30 November 2026 by Track A, before any variant has been run on any race (D48). It is
fixed here and is not edited after a result has been seen. A7's `docs/FREEZE.md` records the
SHA-256 of this file.

## The rule

This rule goes into `docs/COMPARISON_RULE.md` before any variant is run on a race. A7's `docs/FREEZE.md` records its SHA-256:

1. Three variants: `off`, `best_session` and `all_sessions`.
2. What-ifs at the cuts after laps 5, 10 and 15.
3. Scored on rest-of-stint lap-time error (signed and absolute) and stop-lap regret.
4. Run on the eligible races of 2022 to 2024 that have long runs. The switch becomes the default if it lowers the absolute rest-of-stint error at the early cuts without raising stop-lap regret; otherwise it stays off and the report says so. Results are reported per race and pooled, because coverage varies by race.
5. The chosen setting is run once on the 2025 holdout with everything else (A7).

(The text above is `PLAN_TRACK_A.md`, Task A2b, "The frozen comparison", copied unchanged.)

## Clarifications, `ASSUMED`, fixed before any run

Item 4 leaves two words open: "lowers" and "the early cuts". They are made exact here. Both are
chosen inputs with no source, and neither was chosen after seeing a result.

1. **Pooled decision rule.** A weekend-prior variant (`best_session` or `all_sessions`) becomes the
   default only if both hold:
   - its **pooled** mean absolute rest-of-stint lap-time error is lower than the `off` value, and
   - its **pooled** stop-lap regret does not exceed the `off` value by more than 0.1 points.

   The pooled figures are over every eligible race of 2022 to 2024 that has long runs and over all
   three cuts. The per-race table is shown beside them, so a reader can see how coverage varies,
   but the per-race rows do not decide. If both variants meet the rule, the one with the lower
   pooled absolute error is chosen. If neither does, the switch stays `off` and the report says so.
2. **"The early cuts" means all three cuts (5, 10 and 15)**, judged on the average across them,
   so that no single cut decides.

## What each score is

- **Rest-of-stint lap-time error.** The model's lap time for each lap from the cut to the end of
  the driver's current stint, against the lap time the driver actually ran, over the clean laps
  of the stint. Signed (model minus real, so a positive value is a model that is too slow) and
  absolute are both reported. This is the **only check against real data** in this comparison.
- **Stop-lap regret.** The expected-points regret of the recommended stop lap, scored by the
  simulator that made the recommendation. It is **circular**: it can say whether a variant
  changes the recommendation, not whether the change is right. Report it as such, and never as
  validation.

## Coverage and what is not used

- Monza 2024 has medium long runs only and no driver on two compounds, so a weekend prior there
  carries wear rates only and no compound offset. It stays in the pooled set and is marked in the
  per-race table.
- The data does not record the tyre allocation (C1 to C5) of a race, so compounds are grouped by
  their SOFT, MEDIUM and HARD label. A SOFT at one circuit is not the same compound as at another;
  this is a known limit.
- Qualifying is used for set usage only and never for pace. Sprint qualifying is treated as
  qualifying. Sprint pit data is not used. Practice pit-lane drive-throughs are a cross-check on
  the race's pit-lane time and never a prior.

## Where the harness lives

The harness is `ex_post`: it reads the real stints and lap times after the cut to score a variant.
It lives outside `src/parc/strategy` (under `scripts/` or `evals/`, as A7 places it). The only
`parc.strategy` module it may use to read real strategies is `parc.strategy.expost`, as
`CLAUDE.md` invariant 4 requires. `parc.strategy.weekend` reads weekend sessions only and never a
race row, so the variants differ only by the prior and never by what is known at the cut.

## Noise note on the regret tolerance

The 0.1-point tolerance on pooled stop-lap regret is below the Monte Carlo standard error of a single
what-if run (about 0.2 points at `n_runs=500`, D65). The harness therefore uses common random
numbers across the variants (the same seeds for `off`, `best_session` and `all_sessions`) and
`n_runs >= 1000`, and reports `mc_se` beside every regret figure, so a difference inside the noise is
not read as a result.
