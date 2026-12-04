# Note for Parth: the A2b weekend-prior comparison on the HPC

Written 30 Nov 2026 by Neeti. This folder holds the scripts for running the A2b comparison
(`scripts/compare_weekend_prior.py`, rule in `docs/COMPARISON_RULE.md`) on the Plaksha HPC.

## What is running

- Array job **18498**: 4 tasks, each running 16 shard processes (64 shards, `--shard I/64`).
  Partition `rtx`, `general` QOS, no GPU requested, 16 CPUs and 96 G per task, 10 h limit.
- Aggregate job **18499**: runs after all four tasks succeed and writes the report and decision.
- It scores the three variants (`off`, `best_session`, `all_sessions`) at cuts 5, 10 and 15 on the
  top 10 drivers of each 2022 to 2024 race. 2025 is refused by the code and was never copied.
- Expected wall time about 5 h plus queueing. Nothing here changes the default: a person edits
  `weekend_prior` in `config/strategy.yaml` only if the rule is met.

## How to check progress (your own login, read-only)

You were given read access to Neeti's `outputs/` and `logs/` folders with an ACL.

```
squeue                                   # 18498_0..3 and 18499
ls /home/neeti.kurulkar.pg26/parc-ferme/outputs/weekend_prior/races | wc -l   # finished races, goal 68
tail -n 3 /home/neeti.kurulkar.pg26/parc-ferme/logs/shard_0.log               # any shard_0..63.log
ls /home/neeti.kurulkar.pg26/parc-ferme/outputs/weekend_prior/                # report.md and results.json appear at the end
```

Per-race files in `races/` hold either a scored result or an exclusion with its reason (no clean
table, no long runs). `sacct -j 18498` may not work for another user's job.

## Please do not

- Edit `scripts/compare_weekend_prior.py`, `scripts/weekend_prior_metrics.py` or
  `docs/COMPARISON_RULE.md` while the run is going or before the results are read. The resume
  fingerprint hashes them, and the aggregate step refuses shards run under a different version.
- Resubmit or cancel the jobs. Tell Neeti if something looks stuck.

## Known harmless things in the logs

- `warning: VIRTUAL_ENV=... does not match the project environment path ...` appears on every run.
- Races with no clean table in `data/clean` are recorded as excluded, not as failures.
  68 races are configured and 57 clean folders exist.

## Where the details are

`scripts/hpc/README.md` (setup and troubleshooting), `docs/COMPARISON_RULE.md` (rule and metric
definitions), D66 in `docs/DECISIONS.md` (the weekend prior).
