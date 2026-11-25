# Investigation scripts

The computations behind the investigations, kept so every reported number can be re-run. Run from the repository root:

```
uv run --no-project --with numpy python -I docs/investigations/scripts/<script>.py
```

| Script | Investigation | Needs |
|---|---|---|
| `02_separation.py` | 02, checks A to C | nothing |
| `02_offsets_practice.py` | 02, checks D to F | nothing |
| `05_apex_bias.py` | 05 | `data/probe/2026-11-21/car_data.json` (real OpenF1 sample; git-ignored, not committed) |

Parameter values in these scripts are illustrative, not evidence about real cars.

The scripts behind the reviews of the maths are not here: each review keeps its own in `../reviews/<date>/scripts/`, with outputs in `../reviews/<date>/results/` (see `../reviews/README.md`).
