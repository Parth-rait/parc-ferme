# Runbook (Track A)

For the person who runs Parc Fermé Track A after handover. It is local only. Never expose it beyond `127.0.0.1` (see `do_not_use_for.md`).

## Set up

1. Install `uv`, Python 3.11, Node 22 and Docker (`docs/BUILD_AND_TEST.md`).
2. `make sync` installs the Python extras. `make ui-install` installs the dashboard (`ui/`).
3. Data is never committed. Build the FastF1 cache and the tables as below.

## Make targets (from `Makefile`)

| Target | What it does |
|---|---|
| `make sync` | `uv sync` with the `track-a`, `lab` and `dev` extras |
| `make test` | Track A tests, without the ones that need the real cache (`-m "not needs_cache"`) |
| `make lint` | `ruff check`, `ruff format --check`, `lint-imports` on Track A paths |
| `make data` | `dvc repro`: ingest, eligibility, clean and features for each race in `params.yaml` |
| `make coverage` | the coverage run; writes `reports/coverage.json` |
| `make ui-test`, `make ui-build` | dashboard tests and build |
| `make rules-index` | builds the rules index cache (see below) |
| `make up`, `make down` | start and stop the sealed stack |
| `make seal-check` | proves the app container cannot reach the outside; needs `make up`; writes `reports/seal_check.txt` |
| `make bench` | the local models against the question set; needs a reachable Ollama; writes `reports/ledger.json` |

A7 targets (in the `Makefile`): `make eval`, `make eval-holdout`, `make gate`, `make gate-break`, `make redteam`, `make load-test`, `make rollback-drill`.

Run the full `make test` and `make lint` alone, with no other job running. Competing jobs make them far slower.

## Start the app

- Sealed stack: `make up`. API on `127.0.0.1:8000`, UI on `127.0.0.1:5173` (`compose.yaml`). Stop with `make down`.
- Without Docker: `uv run --extra track-a uvicorn parc.api.app:app --port 8000`, then the dashboard as `ui/README.md` says.
- All published ports are bound to `127.0.0.1` only (`compose.yaml`, D51). Do not change that.

## Fetch a new season

Only a person fetches data, with the network on. `scripts/fetch_fastf1_cache.py` is the only network code; the build reads the cache offline.

1. `uv run --with fastf1 python scripts/fetch_fastf1_cache.py --season <year>`. FastF1 allows 500 calls an hour, so add `--wait` to carry on by itself. Cached sessions load without the network. The script writes `MANIFEST.json` beside the cache.
2. `uv run --extra track-a python scripts/write_race_configs.py <year>` writes `config/races/<year>.yaml` from the cached schedule. A venue missing from `config/circuit_aliases.yaml` stops the write and is listed. Add the line by hand.
3. `uv run --extra track-a python scripts/make_race_starts.py` rewrites `config/events/race_starts.yaml`.
4. Add the race ids to `races` in `params.yaml`, then `make data` and `make coverage`.
5. A refused race is a successful build. Its refusal is recorded in a status file and in `reports/coverage.json` (D54, D73).

Season limits (D45, D48):

- 2022 to 2024 build and choose.
- 2025 is the holdout. `--holdout` (the fetch) and `make eval-holdout` refuse unless `docs/FREEZE.md` exists and the SHA-256 of four files (`config/gate.yaml`, `docs/COMPARISON_RULE.md`, `params.yaml`, `config/strategy.yaml`) match the hashes it records (`scripts/freeze_lib.py`). `make eval-holdout` also requires HEAD to equal the freeze commit, and refuses while `holdout.steps` in `config/gate.yaml` is empty. The holdout run writes `reports/holdout.lock` (tracked) and refuses a second run, and refuses if `reports/holdout.json` exists.
- The script refuses any other season. Seasons outside 2022 to 2025 are not supported.
- The `docs/FREEZE.md` file is not mounted into the app container, so the container refuses 2025 until it is mounted read-only.

## Add a circuit

1. Add the circuit to `config/circuits.yaml`: a key, a name and one entry per layout with `from`, `to` and `official_length_m`, and a `source`. A layout change needs its own entry, because it ends the history pool (D54). A person enters these facts; code never hard-codes them.
2. Map FastF1's event `Location` to the key in `config/circuit_aliases.yaml` (D58). An unknown location raises and writes nothing.
3. Regenerate the race config and race starts as in "Fetch a new season", add the race ids to `params.yaml`, and run `make data`.
4. Run `make test` and `make coverage`, and read the coverage line for the new race.

## Rules index: rebuild rule

`make rules-index` builds the cache in `data/models/rules_index`. It takes about 16 minutes and about 1 GB at peak (`Makefile`, D71).

Rebuild it:

- after any edit to `src/parc/rules/index.py` or `src/parc/rules/pdfs.py`,
- before sealing the stack or building the container.

A missing or stale cache makes `get_rules` answer UNAVAILABLE at once, with the build command in the hint (D71). Moving a rule item to `CITED` is a person's own step with `python -m parc.rules.approval approve ...`. The model never writes rule files.

## Pre-warm the model

Run one question before any demo. A cold first answer is slow: the first prompt must be read in full.

- Warm-path target for time to first token is 1.5 s on the GPU (`config/models.yaml` `ttft_target_s`). It is not met on a cold start or on the sealed CPU container. Both are reported separately (D74).
- Measured figures are in D74 and `reports/ledger.json`.
- Only `qwen2.5:3b` is needed in Ollama by default (`compose.yaml`). Override with `PARC_LLM_MODEL`. Weights are mounted read-only from `PARC_OLLAMA_MODELS`; nothing is pulled inside the stack.
- With no model set, `/api/ask` answers UNAVAILABLE and the rest of the dashboard still works.

## Local only: 127.0.0.1

There is no login and no access control. The proxy publishes `127.0.0.1` ports only, and the app container has no route to the outside (`compose.yaml`, D51). After any change to `compose.yaml`, `Dockerfile` or `docker/proxy/nginx.conf`, run `make up` then `make seal-check` and read `reports/seal_check.txt`. Do not publish a port on `0.0.0.0` or put the stack behind a public address.

## If something fails

- Race "not available" (422 with a code): the race is refused by eligibility. Check `reports/coverage.json` or `data/eligibility/<id>.json` (D73). In a clean clone, run `make coverage` first.
- Rules answer UNAVAILABLE: rebuild the rules index.
- Ask answers UNAVAILABLE: the model is not reachable. Check Ollama and `PARC_LLM_BASE_URL`.
- Never loosen the number guard, a leak test or `config/gate.yaml` to get a build through. Do not edit `evals/baseline.json`.
