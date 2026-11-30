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
   three cuts, as the unweighted mean of the three per-cut means (see (c)). The per-race table is shown beside them, so a reader can see how coverage varies,
   but the per-race rows do not decide. If both variants meet the rule, the one with the lower
   pooled absolute error is chosen. If neither does, the switch stays `off` and the report says so.
2. **"The early cuts" means all three cuts (5, 10 and 15)**, judged on the average across them,
   so that no single cut decides. The average is the unweighted mean of the three per-cut means
   (each cut's mean is over its own included driver-cuts), so a cut with many driver-cuts does not
   outweigh one with few.

## What each score is

- **Rest-of-stint lap-time error.** The model's lap time for each lap from the cut to the end of
  the driver's current stint, against the lap time the driver actually ran, over the clean laps
  of the stint. Signed (model minus real, so a positive value is a model that is too slow) and
  absolute are both reported. This is the **only check against real data** in this comparison.
- **Stop-lap regret.** The expected-points regret of the recommended stop lap, scored by the
  simulators (the exact definition, cross-scored by all three, is in (b)). It is **circular**: it can say whether a variant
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

## Metric definitions

Written on 30 November 2026 by Track A, **before any variant has been run on any race**. The
harness (`scripts/compare_weekend_prior.py`, with its pure metric functions in
`scripts/weekend_prior_metrics.py`) was built and tested on synthetic data only. These definitions
make the words of the rule exact; they change no threshold and no decision rule above. Like the
rule, they are not edited after a result has been seen. Every constant below is `ASSUMED` (a chosen
input with no source) and lives in `scripts/weekend_prior_metrics.py`, not in `config/`.

**Drivers.** Each race is restricted to its **top 10 drivers by lap-1 order**, fixed before any
real run and the same for every variant and every cut (the parameter `max_drivers=10`; a smoke run
may lower it, a real run may not). An interim ruling of 5 (for a local run) was dropped on 30 Nov,
also before any real run, when the run moved to the Plaksha HPC cluster; no result had been seen.
The run is sharded (`--shard I/N`) and aggregated (`--aggregate`). The clean tables hold no starting
grid, so the start order is the **lap-1 order**: ascending lap-1 end time among the `laps` rows
visible at the first cut (`Cut(race_id, 5)`), a tie going to the driver code; a driver with no timed
lap 1 is not ranked. It uses nothing but lap-1 rows, so it is `ex_ante` and what happens after the
cut cannot change it. A driver of the subset who then drops (not in the fit at the cut, retired,
fewer than 3 clean laps, no what-if) is **counted as a drop by reason and not replaced**.

Notation: a **driver-cut** is one driver of that subset at one cut `c` of one race, `c` in {5, 10, 15}. The three
variants are scored on **the same driver-cuts** (paired), so a driver-cut is kept only when it is
available under all three.

### (a) Rest-of-stint lap-time error

The only check against real data in this comparison.

- **Predicted lap times (`ex_ante`, per variant).** The model is fitted at the cut with the
  variant's switch (`parc.strategy.fitting.fit_at_cut`, the same fit the backend uses; the variant
  is set on a copy of the config object, never in `config/strategy.yaml`). For the driver's
  current compound `c*`, with `a0` the tyre age and `r0` the fuel-equivalent laps remaining of the
  lap after the cut (read from `fitting.build_sim_spec`, so the age and fuel conventions are the
  simulator's), the model's lap time on the `j`-th lap after the cut (`j = 0, 1, ...`) is
  `b_d + o_c* + k_c* (a0 + j) + f (r0 - j)`. Every lap after the cut is taken as green and on the
  current set (no stop, no safety car, no traffic, no noise): the model cannot know the future, and
  the real laps scored are green and clean, so the comparison is like for like.
- **Real lap times (`ex_post`).** The driver's laps from `c + 1` to the end of the current stint,
  read through the store at the final cut `Cut(race_id, total_laps)` (the only hindsight read the
  lap-time score needs) and the driver's real stops through `parc.strategy.expost.actual_strategy`.
  The end of the stint is the in-lap of the driver's first real stop after the cut, or the driver's
  last lap when there is none. A lap is scored only if it is **clean** by `parc.features.is_clean_lap`
  (green flag, dry compound, no rain, not an in-lap, out-lap or lap 1, gap ahead above the
  `fit.gap_threshold_s` of `config/strategy.yaml`) and has a lap time.
- **Error per lap** is model minus real, so a positive value is a model that is too slow. For a
  driver-cut, the **signed error** is the mean of the lap errors and the **absolute error** is the
  mean of their absolute values, so every driver-cut counts once whatever the stint length.
- **Included drivers.** A driver-cut is included when (i) the backend can fit and run it under all
  three variants (the fit and `fitting.build_sim_spec` succeed, which excludes a car that has
  retired and a car whose last visible lap is an in-lap, whose tyre is hidden by the time cut; and
  the what-ifs of (b) return `status="ok"`), and (ii) it has at least **3** scored laps in the
  remainder of its stint. Every other driver-cut is dropped, and the harness counts the drops by
  reason in its report.

### (b) Stop-lap regret

The expected-points cost of a variant's recommended next stop, in points. It is **scored by our own
simulator and is circular**: it says whether a variant changes the recommendation as the
simulators judge it, not whether the change is right. It is never validation and is always reported
after (a).

- **Recommendation.** For each variant `v`, the what-if with no stop given (`alt_pit_lap=None`,
  `alt_compound=None`, `alt_stops=None`; the protocol's `run_what_if`) picks the best legal plan of
  any number of further stops by that variant's own simulator. Its **recommended stop** is the first
  stop of that plan (lap, compound) with its number of further stops `K`; for a plan with no
  further stop it is "no stop" (`K = 0`).
- **Scoring by every simulator.** For each variant `m` (including `v` itself), `best_m` is the
  expected points of that variant's own best plan (the `alt_exp_pts` of its unconstrained what-if).
  `pts_m(v)` is the expected points, on `m`'s simulator and `m`'s common random numbers, of the best
  plan that makes `v`'s recommended stop with `K` further stops (the `alt_exp_pts` of
  `run_what_if(alt_pit_lap, alt_compound, alt_stops=K)` on `m`'s backend; the later stops are
  re-optimised by `m`). When `v`'s recommendation is `m`'s own, `pts_m(v) = best_m`.
- **Regret of `v` at a driver-cut** is the mean over the variants `m` of `max(best_m - pts_m(v), 0)`.
  It is symmetric: no variant is the yardstick, and `off` is scored exactly as the other two.
  **Confirmed by Neeti on 30 November 2026** (before any run). The literal reading, "scored by the
  simulator that made the recommendation", would always give 0, because a simulator's own best plan
  has no regret against itself; the cross-scoring is what makes the figure able to differ between
  variants.
  Every call uses the same `seed` and `n_runs`, so within one simulator the plans are compared on the
  same draws, and `n_runs` is at least 1000.
- **`mc_se` beside every regret.** The Monte Carlo standard error of a regret is carried as the root
  of the sum of squares of the `mc_se` of the what-ifs that scored the recommendation (0 where
  `pts_m(v) = best_m`), divided by the number of variants. It is a conservative proxy (the what-if's
  `mc_se` is that of the difference to the best plan of another stop count, not of the difference
  to `best_m`; `WhatIfResult.mc_se` is alt minus a different-stop-count baseline), and Neeti
  confirmed it as such. For one cut it is the root of the sum of squares over that cut's driver-cuts,
  divided by their number; the pooled value combines the per-cut values the same way as the pooled
  mean (the root of their sum of squares, divided by the number of cuts). Separately it carries the **spread** standard error, the standard
  deviation of the driver-cut regrets divided by the root of their number.

### (c) Per race and pooled

- **Pooled = the unweighted mean of the three per-cut means.** Each cut's mean is over the included
  driver-cuts of that cut, across every race, each equally weighted (not a mean of race means and not
  a mean of per-lap errors); the three cut means (5, 10 and 15) are then averaged with equal weight,
  so no single cut can decide whatever its number of driver-cuts (a cut with no driver-cut at all is
  left out of the average). The per-race table uses the same weighting within one race, and a
  per-cut table of the cut means is shown too; neither decides. The pooled `mc_se` and spread
  standard errors are the root of the sum of squares of the three per-cut values over 3.
- Reported per variant: the number of driver-cuts, the pooled signed and absolute error (s), the
  pooled regret (points) with its two standard errors. Beside them, for each weekend-prior variant,
  its paired difference to `off` over the same driver-cuts (absolute error and regret, with the
  standard error of the paired difference, weighted by cut as above), and the number of driver-cuts at which its
  recommended stop differs from `off`'s. The paired differences are context and do not decide.
- Races: every race of 2022 to 2024 in `config/races` with a clean table whose eligibility is `ok`
  and that has at least one practice or sprint long run (`parc.features.long_runs` with
  `weekend_params.long_runs`). Any other is listed as **excluded, with its reason** (no clean table,
  refused with its code, no long run). Nothing from 2025 is read: the harness refuses any race id
  of a year above 2024 (D48), and discovers races from the 2022 to 2024 configuration only.

### (d) The decision rule, exactly

With `P_v` the pooled mean absolute rest-of-stint error of variant `v` and `R_v` its pooled
stop-lap regret, over the same driver-cuts, a variant `v` of `best_session` and `all_sessions`
**meets the rule** if and only if both

1. `P_v < P_off` (strictly lower), and
2. `R_v - R_off <= 0.1` points (a difference of exactly 0.1 meets it; one above it does not).

(The difference in 2 is rounded to 9 decimal places before it is compared, so that a difference of
exactly 0.1 is not lost to float rounding.)

If both variants meet the rule, the one with the lower `P_v` becomes the default (a tie goes to
`best_session`, which uses fewer sessions). If neither does, `weekend_prior` stays `off`, and the
report says so. A run with no included driver-cut, or a smoke run (`n_runs` below 1000, built only
to test the harness), cannot change the default. The harness writes its decision to its report; it
does not edit `config/strategy.yaml`, and a person changes the default.

### Drops, timeouts and known limits

- **Drops are symmetric.** A driver-cut is scored under all three variants or under none: if any
  variant fails to fit, to build its simulator input or to run a what-if, the driver-cut is dropped
  for every variant, and the drop reason names the variant that failed. Drops are counted per
  driver-cut (a failed fit or a cut at the flag drops the whole driver subset at that cut), by
  reason, and the report gives the per-reason counts.
- **Timeouts.** A what-if that exceeds the enumeration budget (`enumeration.budget_s`) is a drop
  with its own reason, `what_if_timeout`, counted separately in the report. Timeouts depend on
  wall-clock time and machine load, so an exact reproduction of the drops is not guaranteed; they
  fall on all variants alike, and the per-reason counts are reported so a reader can see how many
  there were.
- **A real run is exactly the rule's run.** Every configured race of 2022 to 2024 in calendar order,
  seed 42 (the config seed), `n_runs >= 1000`, the default `data/clean`; anything else is a smoke
  run, which is marked and cannot decide. The per-race resume files are reused only when the rule's
  SHA-256, the harness code version (a hash of the two script files) and the clean folder all match.
- **Known limit.** The predicted lap times assume every lap after the cut is green and on the current
  set; a safety car or traffic in the real stint is scored against that prediction, not modelled.
