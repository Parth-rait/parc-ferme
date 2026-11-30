# Running the weekend-prior comparison on the cluster (plakshahpc, Slurm)

`scripts/compare_weekend_prior.py` runs as sharded Slurm array jobs. Each shard scores
the races whose index in the configured list is `I mod N`, writes one file per race to
`outputs/weekend_prior/races/`, and then one aggregate job writes `results.json` and
`report.md`.

Harness interface used here (the harness is still being finalised; check `--help` in step d):

- `python scripts/compare_weekend_prior.py --shard I/N --out-dir DIR [--resume]`
- `python scripts/compare_weekend_prior.py --aggregate --out-dir DIR`
- `--smoke` with `--races`, `--cuts`, `--max-drivers`, `--n-runs` for the small test only.
- Real runs use the defaults: seed 42, n_runs 1000, cuts 5 10 15, `data/clean` in the repo root.

Rules this setup keeps: nothing computes on the login node; outputs stay in `/home`; 2025 data
is never copied (it is the sealed holdout and the harness refuses it); no sudo.

Placeholders used below: `neeti.kurulkar.pg26@10.1.45.201` is the login. Run the Windows
commands in **Git Bash** (Start menu, "Git Bash"), not PowerShell.

---

## (a) Copy the repo working tree to the cluster

This copies the current branch including uncommitted changes, excluding `.git`, `.venv`,
`data/`, `outputs/`, `__pycache__`, `node_modules`, `world/`, `ui/` and `web/`.

Git Bash (no extra install needed):

```bash
cd /c/Users/NEETI/Desktop/parc-ferme
ITEMS=$(ls -A | grep -vxE '\.git|\.venv|data|outputs|world|ui|web')
tar -czf - --exclude=__pycache__ --exclude=node_modules $ITEMS \
  | ssh neeti.kurulkar.pg26@10.1.45.201 'mkdir -p ~/parc-ferme && tar -xzf - -C ~/parc-ferme'
```

Or, if WSL with rsync is installed (re-run it to update after edits):

```bash
rsync -av \
  --exclude=/.git/ --exclude=/.venv/ --exclude=/data/ --exclude=/outputs/ \
  --exclude=__pycache__/ --exclude=node_modules/ --exclude=/world/ --exclude=/ui/ --exclude=/web/ \
  /mnt/c/Users/NEETI/Desktop/parc-ferme/ neeti.kurulkar.pg26@10.1.45.201:parc-ferme/
```

## (b) Copy the 2022 to 2024 clean data only

The `202[234]_*` pattern matches 2022, 2023 and 2024 folders only; `2025_*` is not matched.

```bash
cd /c/Users/NEETI/Desktop/parc-ferme
tar -czf - data/clean/202[234]_* \
  | ssh neeti.kurulkar.pg26@10.1.45.201 'tar -xzf - -C ~/parc-ferme'
```

Check on the cluster that no 2025 folder arrived (must print `0`):

```bash
ssh neeti.kurulkar.pg26@10.1.45.201 'ls ~/parc-ferme/data/clean | grep -c "^2025_"'
```

What the harness reads, checked against the code: `data/clean/<race_id>/` (via
`parc.data.store.RaceStore`), `config/races/2022.yaml` to `2024.yaml` (the race list; the 2025
file is ignored), `config/strategy.yaml`, `docs/COMPARISON_RULE.md` (hashed into the output), and
the `src/` tree. All of these come with step (a) or (b). Nothing else under `data/` or `config/`
is read.

## (c) Set up the Python environment (login node, short, no compute)

```bash
ssh neeti.kurulkar.pg26@10.1.45.201
cd ~/parc-ferme && bash scripts/hpc/setup_env.sh
```

It prints the Python, uv and package versions and `parc imported from ...`. Re-running it is safe.

## (d) Smoke test on one compute node (interactive, small)

Run from the login node:

```bash
srun --partition=rtx --cpus-per-task=2 --mem=8G --time=00:30:00 --pty bash
```

Now on the compute node:

```bash
module load python
source ~/envs/parc/bin/activate
export UV_PROJECT_ENVIRONMENT=$HOME/envs/parc-uv
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
cd ~/parc-ferme
uv run --no-sync --extra track-a python scripts/compare_weekend_prior.py --help
uv run --no-sync --extra track-a python scripts/compare_weekend_prior.py --smoke \
    --races 2024_miami --cuts 5 --max-drivers 1 --n-runs 200 --out-dir ~/hpc_smoke
exit
```

Check `~/hpc_smoke` has a result for `2024_miami`. If `--help` does not show `--shard`, `--resume`
and `--aggregate`, stop and ask before submitting.

## (e) Submit the shard array

Create `logs/` first (Slurm cannot write the output file without it and the job silently never starts).
The job is 64 shards (`N_SHARDS=64`) run as 4 array tasks (`#SBATCH --array=0-3`). Each array task
runs 16 shard processes side by side (`PROCS_PER_JOB=16`), so 64 shards run at once across the 4 jobs.
Each task asks for 16 CPUs, 96 G and 10 h on partition `rtx`. The general QOS allows 4 running jobs,
so all 4 tasks can run together. No GPU is requested.

```bash
cd ~/parc-ferme
mkdir -p logs
JID=$(sbatch --parsable scripts/hpc/shard_job.sbatch)
echo "array job: $JID"
```

If you change `N_SHARDS` or `PROCS_PER_JOB`, change the `--array=` line to `0-(N_SHARDS/PROCS_PER_JOB - 1)` too.

## (f) Monitor

```bash
squeue -u neeti.kurulkar.pg26                      # running and pending
sacct -j $JID --format=JobID,JobName%20,State,Elapsed,MaxRSS,ExitCode
tail -n 20 ~/parc-ferme/logs/parc-wp-${JID}_0.out  # one shard's log (task 0)
ls ~/parc-ferme/outputs/weekend_prior/races | wc -l  # races finished so far (68 when all are done)
```

`seff $JID` (if installed) shows the memory and CPU use of finished tasks.

## (g) Aggregate, chained to run after every shard succeeds

```bash
cd ~/parc-ferme
sbatch --dependency=afterok:$JID scripts/hpc/aggregate_job.sbatch
```

Without chaining, submit `sbatch scripts/hpc/aggregate_job.sbatch` once `squeue` shows no shards.
`afterok` only starts the aggregate if every shard exited cleanly; if one shard timed out, resubmit it
(step i) and chain again.

The aggregate writes `outputs/weekend_prior/results.json` and `outputs/weekend_prior/report.md`.

## (h) Copy the outputs back to Windows

From Git Bash:

```bash
cd /c/Users/NEETI/Desktop/parc-ferme
ssh neeti.kurulkar.pg26@10.1.45.201 'tar -C ~/parc-ferme -czf - outputs/weekend_prior logs' \
  | tar -xzf -
```

This writes `outputs/weekend_prior/` and `logs/` into the local repo (`outputs/` is gitignored).

## (i) Troubleshooting

| What you see | What it means | What to do |
| --- | --- | --- |
| `sacct` State `TIMEOUT` for an array task | The 10 h `--time` ran out. Races finished before that are kept. | Resubmit with the same command, `sbatch scripts/hpc/shard_job.sbatch`; `--resume` skips finished races. The race in progress restarts from its beginning. If races are slower, raise `--time` (up to 12:00:00, the general QOS limit). |
| State `OUT_OF_MEMORY`, or `MaxRSS` near `--mem` | The 16 processes in one task ran out of memory together. | Raise `--mem` in `shard_job.sbatch` (for example `128G`), or lower `PROCS_PER_JOB` and raise `--array` to match, then resubmit. |
| Output file empty, or the job never starts | `logs/` did not exist when you submitted, or you submitted from another folder. | `cd ~/parc-ferme && mkdir -p logs`, then submit again from that folder. |
| `uv: command not found`, or `No module named ...` | Setup not done, or the environment was not activated. | Re-run step (c). Check `source ~/envs/parc/bin/activate` and `UV_PROJECT_ENVIRONMENT` in the log. |
| `refused: ...` in the log | The harness refused on purpose (for example a 2025 race, a seed other than 42 for a real run, or a changed race list). | Read the message. Do not work around it; ask before changing anything. |
| `sbatch: error: ... QOSMax...Limit` or `...JobLimit` | Your job limit is reached (the general QOS allows 4 running and 20 submitted jobs). | Wait for the current jobs to finish, or cancel the spare ones with `scancel`, then submit again. |
| Aggregate did not run after the array | `afterok` requires every shard to finish with exit 0. | Check `sacct -j $JID`, fix or resubmit the failed shards, then chain again. |
| `Disk quota exceeded` in the log | `/home` quota is full. | `quota -s` on the login node; delete old `outputs/` in `~/hpc_smoke` or `logs/`. Do not write to `/scratch` (it is purged without warning). |

## Time estimate

About 5 min per driver-cut at `n_runs` 1000 with 3 variants. At 10 drivers x 3 cuts that is about
2.5 h per race. With 68 races over 64 shards, shards 0 to 3 hold two races and the other 60 hold one.
The slowest shards therefore take about 5 h, inside the 10 h `--time`, so expect about 5 h of wall time
plus queue wait. Check the first job's real timing with `sacct` before trusting this.

After the first job finishes, check its memory with `sacct -j $JID --format=JobID,MaxRSS,Elapsed`.
Per process is roughly MaxRSS divided by 16; if it is far below 6 G, lower `--mem` in `shard_job.sbatch`.
