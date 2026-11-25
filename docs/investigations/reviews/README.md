# Reviews of the maths

A review checks `docs/MATHEMATICAL_MODEL.md`, and outside reviews of it, claim by claim, revises the model, and keeps the script behind every number it adds. It is not a numbered investigation: investigations follow `../PROTOCOL.md` and end in a JSON result, while a review changes the model directly and records why.

Each review has one folder:

```
reviews/<date>/
  README.md    what was checked, what held, what changed, how to run
  scripts/     the checks; each writes to ../results/, whatever folder it is run from
  results/     their outputs, committed so every number in the model can be compared on a re-run
```

| Date | What it covered | Model sections | Checks |
|---|---|---|---|
| 2026-11-24 | First pass (against PLAN.md, LLD.md, the 2026 regulations, LibreCorsa, the OpenF1 probe) and second pass (a second external review) | 3.1 to 3.9, 4.1 to 4.11, 5, 10 | c1 to c6 |
| 2026-11-25 | Third pass: a third and a fourth external review, and mechanical review Part 1 rev. 2 | 3.1 to 3.4, 4.1 to 4.12, 5, 7 to 11 | P1 to P34, c7 to c10 |

Run from the repository root, for example:

```
uv run --no-project --with numpy python -I docs/investigations/reviews/2026-11-24/scripts/c1_identifiability.py
uv run --no-project --with numpy --with scipy --with sympy --with z3-solver==4.13.4.0 python -I docs/investigations/reviews/2026-11-25/scripts/proofs.py
```

z3-solver is pinned because newer releases have no prebuilt package for some Linux arm64 machines and try to build from source; the proofs pass with 4.13.4.0 and with 5.4.1.

Parameter values in these scripts are illustrative, not evidence about real cars. Results are on toy circuits and synthetic races; none is validated on real data.
