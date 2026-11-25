# Build and test

## Environment

- Python 3.11 for the whole repository (`.python-version`); the Lab code is also tested on 3.13.
- Node 22 for the pinned World fork, from W0 (not in the repository yet).
- `uv`; the Lab's extras: `lab` (NumPy, Pydantic v2, PyYAML), `optim` (CasADi with IPOPT), `dev` (pytest, Ruff).

## Commands

```bash
uv sync --extra lab --extra optim --extra dev
make lab-test        # uv run pytest tests/lab
make lab-lint        # uv run ruff check, then ruff format --check, on src/parc/lab and tests/lab
make lab-demo        # uv run parc-lab demo  (synthetic only; writes outputs/, gitignored)
make architecture    # python3 scripts/verify_architecture.py  (standard library only)
make lab-verify      # all four
```

To keep a virtual environment outside the repository (for example in a Linux VM next to a macOS `.venv`), set `UV_PROJECT_ENVIRONMENT` to its path. Track A adds its own extra and Make targets; the `lab-` prefix keeps the two apart.

## Test groups

| Group | What it proves | What it does not prove |
|---|---|---|
| Rules | cap boundaries and piecewise continuity | FIA interpretation for an unconfigured event |
| Powertrain | energy balance, window and per-lap harvest invariants | electrochemical battery dynamics |
| GGV | export shape and monotonic friction use | correctness of the World physics that emitted it |
| QSS | convergence and lateral-envelope compliance | free-trajectory global optimality |
| OCP | IPOPT respects bounds and allocates energy by supplied marginal gain | whether the supplied marginal gain matches the World |
| Pace/race | formula, strategy legality subset, seeded repeatability and ranking | full race control, traffic or 22-car physical interaction |
| Contracts | origin/hash/schema consistency | correctness of World internals |

## Required World-side tests when the fork is present

1. `npm run verify` remains green before any Parc Fermé patch.
2. The headless runner repeats the same race under the same commit/config/seed.
3. Measure full-physics races per minute for 22 cars and full race distance; also record peak memory and output size.
4. Exercise the ERS curve at every breakpoint, store limits, sector cap, harvest-per-lap ceiling, fuel flow, race mass and rule-date selection.
5. Exercise tyre changes, tyre-set inventory, pit entry/exit and speed limit, SC/VSC state transitions and restart gaps.
6. Export one full race and g-g-v envelope; validate it with the Python contract.
7. Replay a Lab QSS line in World. Record World lap time, Lab estimate, absolute/relative gap and whether the AI tracked the line.
8. Replay the same candidate strategies on held-out seeds; compare rankings and regret.

## Pass/fail discipline

No test gets marked passed because a module imports or because a demo prints a number. Each gate states its input, expected invariant, tolerance and evidence file. Any model output records whether it is a World run, a Lab surrogate, a synthetic fixture or a sourced rule value.
