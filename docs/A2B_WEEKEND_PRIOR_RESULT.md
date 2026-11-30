# A2b result: weekend prior comparison

The frozen comparison of `docs/COMPARISON_RULE.md` (sha256 `d46bfd4c37e9d107d4db1db55d0049a1cf95d914c7aaebd5728d8a220b15104a`), run on the Plaksha HPC on 30 Nov 2026 (array job 18498, aggregate job 18499). 51 of 68 configured races scored, 1066 driver-cuts, top 10 by lap-1 order, cuts 5, 10 and 15, n_runs 1000, seed 42 (the same for every variant), 2022 to 2024 only. 2025 was never opened. Source: `outputs/weekend_prior/report.md` and `results.json`.

## 1. Simulator accuracy first

Rest-of-stint lap-time error, model minus real (positive means the model is too slow). Measured against real laps, `off` variant, 2022 to 2024 only. This is a comparison on the build seasons, not a validation; the 2025 holdout is A7.

| scope | driver-cuts | signed error (s) | abs error (s) |
|---|---|---|---|
| cut 5 | 390 | 4.467 | 5.465 (se 0.696) |
| cut 10 | 342 | -0.136 | 0.661 (se 0.030) |
| cut 15 | 334 | 0.012 | 0.706 (se 0.033) |
| pooled (mean of the three cuts) | 1066 | 1.448 | 2.278 (se 0.232) |

Cut 5 is poor, and a few races drive it. The five largest per-race absolute errors for `off` (over all three cuts) are 2024_lusail 18.854 s, 2024_mexico_city 18.603 s, 2022_interlagos 14.757 s, 2023_las_vegas 10.806 s and 2022_albert_park 7.224 s (the next is 2022_hungaroring, 3.296 s; most races are under 1.5 s).

Read from the raw per-race files (`outputs/weekend_prior/races/*.json`, `off` variant, cut 5 only): mean absolute error at cut 5 is 55.2 s for 2024_lusail, 54.4 s for 2024_mexico_city, 42.8 s for 2022_interlagos, 30.1 s for 2023_las_vegas and 20.8 s for 2022_albert_park (8.9 s for 2022_hungaroring). The cut-5 median is 0.60 s; 55 of the 390 cut-5 driver-cuts exceed 3 s and make up 89% of the cut-5 total. Errors of 20 to 55 s per lap are not model error of the usual size: the cause has not been investigated (candidates to check: neutralised or interrupted laps counted as clean, or races that eligibility should have refused as red-flagged, invariant 10). To be raised with Parth.

The decision below does not depend on this: at cuts 10 and 15, where these races are not a problem, both variants are also worse than `off` (0.78 and 0.81 s against 0.66 s at cut 10; 0.77 and 0.76 s against 0.71 s at cut 15).

## 2. Comparison

Pooled over the three cuts, the same 1066 driver-cuts for every variant. Regret is `MODELLED`: it is scored by our own simulators and is circular. It shows whether a variant changes the recommendation, not whether the change is right.

| variant | abs error (s), measured vs real | paired abs error minus off (s) | regret (pts), MODELLED | paired regret minus off (pts), MODELLED |
|---|---|---|---|---|
| off | 2.278 (se 0.232) | none | 0.794 | none |
| best_session | 2.537 (se 0.243) | +0.259 (se 0.037) | 0.397 | -0.398 (se 0.029) |
| all_sessions | 2.536 (se 0.245) | +0.258 (se 0.037) | 0.353 | -0.441 (se 0.032) |

The stop lap differs from `off` for 795 (best_session) and 891 (all_sessions) of 1066 driver-cuts.

## 3. Decision

The rule is not met. Absolute error is higher with the prior (+0.259 s and +0.258 s, se 0.037), so neither variant is strictly lower than `off`. `weekend_prior` stays `off`; this is the plan's fallback. A person changes the default in `config/strategy.yaml`; the script only writes the outcome.

Races where the prior made the lap-time error worse (abs error, `off` against the variant):
- 2024_barcelona: 1.038 s, best_session 4.322 s.
- 2022_hungaroring: 3.296 s, all_sessions 6.289 s.
- 2022_zandvoort: 0.499 s, best_session 1.663 s.
- 2024_mexico_city: 18.603 s, best_session 20.607 s.
- 2023_silverstone: 0.585 s, all_sessions 1.155 s.

## 4. Coverage and drops

- 17 races excluded: 15 with no clean table (refused at coverage, or not built), and 2 with no practice or sprint long run (2023_montreal, 2023_spa).
- Dropped driver-cuts, counted by reason, all races: `DriverNotRunning` 9, `TyreUnknownAtCut` 61, fewer than 3 clean green laps left in the stint 394.
- Timeouts: 0.
- The scored laps assume every lap after the cut is green (a stated assumption, not checked against real safety-car laps).

## 5. Reproduce

From `scripts/hpc/README.md` (setup in `scripts/hpc/setup_env.sh`, jobs in `shard_job.sbatch` and `aggregate_job.sbatch`):

```
python scripts/compare_weekend_prior.py --shard I/N --out-dir outputs/weekend_prior [--resume]
python scripts/compare_weekend_prior.py --aggregate --out-dir outputs/weekend_prior
```

Defaults: seed 42, n_runs 1000, cuts 5 10 15, `data/clean`. The raw outputs are in `outputs/weekend_prior` (gitignored). A7's `docs/FREEZE.md` must record the rule's SHA-256 above and the setting `weekend_prior: off`.
