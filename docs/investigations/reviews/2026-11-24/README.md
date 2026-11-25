# Review of 24 November 2026

Two passes over `docs/MATHEMATICAL_MODEL.md` on 24 November.

- **First pass.** The model was checked against `PLAN.md`, `docs/LLD.md`, the FIA 2026 regulations, LibreCorsa at `70b4bf7` and the OpenF1 probe samples, using checks c1 to c5. The full write-up is the doc "Parc Fermé: maths, physics and phase review" (https://claude.ai/artifact/4TiukLbHiaG4UYGx2hcc8N).
- **Second pass.** A second external review was checked claim by claim, adding check c6. Claims that did not hold are at the end of `docs/RESEARCH_REGISTRY.md`.

The model's "Revision of 2026-11-24" section lists what changed.

| Script | What it checks | Model section | Needs | Output |
|---|---|---|---|---|
| `scripts/c1_identifiability.py` | Rank of the lap-time design and the reference-compound gauge; why no separate track-evolution term; pre-stop offset identifiability; what an unpenalised ridge does | 3.1, 3.2 | numpy | `results/c1.json` |
| `scripts/c2_strategy.py` | Discrete one-stop optimum, stop-count bound, and the single-SC decision against the withdrawn ×1.35 rule | 3.8 | numpy | `results/c2.json` |
| `scripts/c3_lapsolver.py` | Traction limit, friction ellipse, Euler against Heun, 2026 ERS-K caps and top speed | 4.1, 4.3, 5, 10 | numpy | `results/c3.json` |
| `scripts/c4_cornering.py` | The cornering line on LibreCorsa's LC26 table, and the bias tyre load sensitivity puts into it and into L/D | 4.4, 4.11 | numpy | `results/c4.json` |
| `scripts/c5_apex_gap.py` | Length-biased sampling gap E[G²]/E[G] on the real probe, and a renewal-process check of the bias formula | 4.6 | numpy; `data/probe/2026-11-21/car_data.json` (git-ignored, not committed) | printed |
| `scripts/c6_estimator.py` | Estimator matched to the residual model: Prais–Winsten against GLS; the iid formula's error under AR(1); Student-t against traffic laps | 3.1 | numpy | `results/c6.json` |

Run from the repository root:

```
uv run --no-project --with numpy python -I docs/investigations/reviews/2026-11-24/scripts/<script>.py
```

**Superseded.** c3's Euler-against-Heun convergence table used a toy circuit whose length changed with the step, so it mixed geometry with integration error. Check c7 of the 25 November review replaces it (model section 5). c3's lap-time cost of the omitted traction limit and ellipse still stands. **Re-running on another machine.** Three results move with floating-point details, and none changes a conclusion:

- c1's unpenalised case is singular, so its compound level is arbitrary: 96.2 s on one machine and −144.3 s on another. That is the point of that check.
- c3's convergence errors can differ in the fourth decimal.
- c6's Prais–Winsten-against-GLS difference varies in the thirteenth decimal; it stays at about 5 × 10⁻¹¹.
