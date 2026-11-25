# Maths system: data pipeline

The maths system (`docs/MATHEMATICAL_MODEL.md`, `docs/investigations/`, and later its own code) is **separate from the product**. Its job is to produce data and understanding:

- cleaned race and telemetry tables;
- per-lap physics features;
- fitted parameters with their uncertainty;
- findings.

It changes nothing in the product. It does not edit or extend `CLAUDE.md`, `docs/SPEC.md`, `docs/AGENTS.md`, `PLAN.md`, `BUILD_PROMPT.md` or anything under `parc/`, and it adds no tasks, tables or interfaces to them. If the product ever uses something from here, that is a person's decision, and the link is a one-way read of finished datasets (section 10).

**Status:** design, written 2026-11-21 from investigations 01 to 05. Nothing is built.

---

## 1. Boundary

```mermaid
flowchart LR
  subgraph PRODUCT[Product: not changed by this system]
    pf[product fetcher]
    praw[(product raw cache data/raw/openf1)]
    papp[product code and docs]
  end
  subgraph MATHS[Maths system]
    src[R0 source: read-only view]
    clean[(R1 clean tables)]
    feat[(R2 per-lap features)]
    fit[R3 fits at a cut]
    pub[(R4 published datasets)]
    ev[(evidence: docs/investigations)]
  end
  probe[(probe samples data/probe)]
  tum[(TUMFTM tracks)]
  syn[synthetic generator]
  pf --> praw
  praw -->|read-only| src
  probe --> src
  syn --> src
  tum --> clean
  src --> clean --> feat --> fit --> pub
  fit --> ev
  pub -.->|only if a person decides| papp
```

Arrows cross the boundary in only two places, and both are reads: the maths system reads the product's raw cache, and the product *may* one day read published datasets. Nothing in the maths system writes into the product, imports product code, or is imported by it.

## 2. Source of OpenF1 data (option 1, decided 2026-11-21)

The maths system **has no downloader and makes no network calls** to OpenF1. It reads the product's raw download cache read-only.

| Item | Rule |
|---|---|
| Path | `data/raw/openf1/` as the product's fetcher writes it |
| Access | read-only. The maths system never writes, renames or deletes there |
| Identity | every input file is recorded by path and sha256 in the maths system's own input manifest, so a result names the exact bytes it came from |
| Layout dependency | the maths system expects one JSON file per endpoint per session, and per driver for `car_data` and `location`. If the product writes a different layout, the maths system's reader adapts; the product is not asked to change |
| Until the cache exists | work from `data/probe/` (small samples kept by investigations) and from the synthetic generator (section 9) |

**Open question for a person, not a change request:** the maths system's telemetry work needs `car_data` and `location` for every driver in Race and Qualifying sessions. If the product's fetcher does not download them, there is no telemetry to read. Whether and how that happens is the person's call. Investigation 03 lists what was found about those endpoints.

TUMFTM track files are not OpenF1 data. They are read from a pinned copy, `data/research/sources/tumftm/<commit>/` (LGPL-3.0). Obtaining that copy is a one-time step done by a person.

## 3. Principles (the maths system's own rules)

1. **Inputs are never changed.** Every layer is rebuilt from the one below. A rebuild with different inputs gets a new id.
2. **Every stored row has `event, session, lap`** (plus `driver` where relevant), so any read can be limited to a knowledge cut. A row that cannot be placed on a lap is dropped and counted.
3. **Stored layers hold only what one lap's data supports.** Clean tables are measurements. Per-lap features use that lap's samples only. Anything fitted across laps (R3) is computed for a stated cut and stored with that cut in its key.
4. **Every value is labelled** `MEASURED`, `INFERRED` or `MODELLED`, and carries a caveat where it is not measured.
5. **Era discipline.** Exploration that shapes a method uses 2023 and 2024. 2025 is used only to check a finished method. 2026 is used only for a final test. This keeps the maths system's findings honest. It is the same idea as the product's rule, but held by this system for its own sake.
6. **SI units and UTC** from R1 onwards.
7. **Never hold a season in memory.** Process one session × one driver at a time (the development machine has 8 GB).
8. **No network.** Data arrives only through section 2.

## 4. Layers

| Layer | What | Where | Format | Rebuilt from |
|---|---|---|---|---|
| **R0 source** | Read-only view of input files plus `inputs.json` (path, sha256) | product cache, `data/probe/`, synthetic, TUMFTM copy | JSON, CSV | — |
| **R1 clean** | One typed table per endpoint, SI units, UTC, driver acronym, lap-keyed; telemetry aligned and lap-assigned | `data/research/<build>/clean/` | Parquet, telemetry partitioned | R0 |
| **R2 features** | Per-lap features from one lap's own samples; venue geometry | `data/research/<build>/features/` | Parquet | R1 |
| **R3 fits** | Fitted quantities for a stated cut: race-layer decomposition, vehicle parameters, L/D, solver outputs | `data/research/<build>/fits/<cut>/` | Parquet + JSON | R1, R2 |
| **R4 published** | Finished, versioned datasets with a datasheet | `data/research/published/<dataset>/<version>/` | Parquet + `datasheet.md` + `manifest.json` | R1 to R3 |
| **Evidence** | Investigation write-ups, JSON records, scripts | `docs/investigations/` | Markdown, JSON, Python | — |

`<build>` = sha256 of `inputs.json` plus the code version. A build never mixes inputs.

## 5. On disk

```
data/                                   git-ignored
  raw/openf1/…                          the product's cache: read-only to the maths system
  probe/<date>/                         investigation samples + manifest.json
  research/
    sources/tumftm/<commit>/            pinned TUMFTM copy
    <build>/inputs.json                 every input file: path, sha256
    <build>/clean/{table}/event=…/session=…/part.parquet
    <build>/features/{table}/event=…/session=…/part.parquet
    <build>/fits/<cut>/…
    <build>/quality_report.json
    published/<dataset>/<version>/      R4
docs/
  MATHEMATICAL_MODEL.md                 the maths
  MATHS_DATA_PIPELINE.md                this file
  investigations/                       evidence, scripts/
research/                               maths-system code, when it is written (separate from parc/)
```

## 6. R1 clean tables

All keyed `event, session, lap` (+ `driver`), joined to `sessions` for `year, venue, era`. Facts about the source fields come from investigation 03.

| Table | Grain | Columns | From |
|---|---|---|---|
| `sessions` | session | `year, venue, session_start, total_laps, era, is_cancelled` | sessions, meetings |
| `laps` | driver × lap | `lap_time_s, s1_s, s2_s, s3_s, i1_ms, i2_ms, st_ms, date_start, compound, tyre_age, stint, pit_in, pit_out, track_status, is_wet, position, cum_time_s` | laps, stints, pit, race_control, weather, position |
| `pits` | stop | `lane_s` (from `lane_duration`), `stop_s` | pit; `pit.lap_number` is the in-lap |
| `status` | lap | `track_status` (`green, yellow, vsc, sc, red`) | race_control; unknown SafetyCar message stops the build |
| `weather` | lap | `rainfall, track_temp_c, air_temp_c, wind_ms, wind_dir_deg, pressure_hpa, humidity` | weather, nearest to lap end |
| `grid` | driver, lap 0 | `position, compound` | starting_grid (qualifying session key), first stint |
| `gaps` | driver × lap | `gap_ahead_s, gap_leader_s` | intervals, nearest to lap end |
| `telemetry` | sample | `t_utc, t_lap_s, s_m, v_ms, throttle, brake, gear, rpm, drs, x_m, y_m, z_m, align_gap_s` | car_data + location (section 7) |

## 7. Telemetry pipeline

```mermaid
flowchart LR
  A[read car_data and location per driver per session] --> B[convert units]
  B --> C[align location onto car_data times]
  C --> D[assign samples to laps]
  D --> E[distance along lap]
  E --> F[per-lap features]
  F --> G[quality checks]
```

1. **Convert.** v = speed/3.6 m/s: whole km/h, so ±0.139 m/s rounding. x, y, z = location/10 m: decimetres, measured in investigation 03. Brake {0, 100} → {0, 1}. Throttle 0..100 → 0..1. `drs` kept raw; it is null throughout 2026 in the sample.
2. **Align.** car_data and location are separate streams. Interpolate x, y, z linearly onto car_data times. Store `align_gap_s` and flag samples where it exceeds 1 s. Speed is never interpolated.
3. **Assign laps.** lap(t) = n where date_start[n] ≤ t < date_start[n+1]. The last lap ends at date_start[N] + lap_time[N]. Samples outside any lap are dropped and counted. Whether lap 1 always has a `date_start` is **unverified**; if not, take the race start from race_control.
4. **Distance.** Two estimates:
   - s_int = Σ ½(v_i + v_{i+1})·Δt_i, reset each lap;
   - s_proj = arc length of the nearest point on the venue reference line.

   Store s_proj when a reference exists, and record the closure error |s_int(end) − L_venue| / L_venue.
5. **Reference line (`venue_geometry`).** From TUMFTM where the venue is covered and its length agrees with an OpenF1-traced lap; otherwise from location averaged over clean laps. Coverage is 16 of 26 venues (03 D4). **Rule (`docs/DECISIONS.md` D11):** only published static geometry (TUMFTM boundaries and centreline, elevation, layout version) is a fixed property of the circuit and exempt from leak checks. A line averaged from location carries the sessions it was built from as its cut: it serves only later cuts, and leak checks (section 8) scramble it with everything else. This is stated in every dataset built on it.
6. **Per-lap features** (R2): next table.
7. **Quality checks:**
   - sample-gap distribution (median about 0.24 s expected);
   - share of samples assigned to laps;
   - location scale 10 ± 0.3 units/m;
   - share of samples with large `align_gap_s`;
   - closure error;
   - 2026 `drs` all null;
   - telemetry speed at the trap position against `st_ms`.

   A failing session is excluded from telemetry outputs and listed in `quality_report.json`.

## 8. R2 per-lap features

Each uses one lap's own samples plus a reference line that is static geometry or has its own cut before the lap's (D11), so it is cut-safe by its lap key.

| Feature | Grain | Definition | Label and caveat |
|---|---|---|---|
| `corner_vmin_obs` | corner × lap | minimum sampled speed in the corner window | MEASURED; overstates the true minimum (investigation 05) |
| `corner_vmin_fit` | corner × lap | apex of braking and acceleration branches fitted to the samples around the minimum | INFERRED; ± fit error, bounded by (Δt/2)·a_a·a_b/(a_a + a_b) |
| `corner_a_b`, `corner_a_a` | corner × lap | branch slopes | INFERRED |
| `corner_limited` | corner × lap | brake applied or throttle < 1 near the apex | MEASURED flag; non-limited corners are never used for grip (investigation 05) |
| `corner_kappa` | corner | peak curvature of the reference line | INFERRED; curvature error open |
| `straight_samples` | straight × lap | full throttle, no brake, low curvature: v(s) and `drs` | MEASURED selection |
| `traffic` | lap | `gap_ahead_s` under a threshold | MEASURED flag |

**Leak check:** rebuilding R2 after scrambling every lap after lap N must leave every feature for laps ≤ N unchanged.

## 9. R3 fits and the quantities of `MATHEMATICAL_MODEL.md`

Fits are computed for a stated cut and stored under it. They are the maths system's results, not the product's models.

| Quantity | Section | Label | Inputs |
|---|---|---|---|
| Lap-time decomposition b_d, o_c, k_c, q_c, f, σ, with prior influence H | 3.1, 3.2 | INFERRED | R1 laps |
| Stop-lap and stop-count sensitivities on real designs | 3.8 | MODELLED | the decomposition above |
| P/m per straight, C_D·A/m per mode, μ, C_L·A/m, braking, with covariance | 4.1 to 4.5, 4.9 | INFERRED; unidentified ones reported as such | R2 features |
| L/D from telemetry | 4.11 | INFERRED | the fits above, 2023–2025, DRS closed |
| Lap-solver speed profiles, ∂T/∂θ | 5 | MODELLED | fitted parameters + geometry |
| Clean-air pace per team and venue | 6.1 | MODELLED | solver |

**Synthetic generator.** For testing its own code, the maths system has a generator written independently of the feature and fit code: a quasi-steady-state lap on a toy circuit with planted parameters, sampled with the real OpenF1 gap pattern. Investigation 05 is a miniature of it. Recovery of the planted values is the first check on any fit.

## 10. R4 published datasets

What the maths system hands out. Each version is immutable and has:

- `manifest.json`: files with sha256, the build id, the input manifest;
- `datasheet.md`: what each column is, its unit and label, how it was made, which investigation supports it, its known biases, the years it covers, and its era;
- for anything fitted, the cut it was fitted at.

Planned datasets:

| Dataset | Content | Depends on |
|---|---|---|
| `race_laps_clean` | R1 lap-level tables, 2023 to 2026 | product cache |
| `venue_geometry` | reference lines, curvature, source and length check per venue, and the sessions behind any line from telemetry | TUMFTM, telemetry |
| `lap_features` | R2 corner and straight features | telemetry |
| `laptime_decomposition` | R3 race-layer fits by event and cut, with prior influence | race_laps_clean |
| `vehicle_parameters` | R3 mass-normalised parameters by team, event and era, with covariance | lap_features |

The product reads none of these unless a person decides it should. If one is ever used, the datasheet travels with it.

## 11. Size and compute

| Item | Estimate | Basis |
|---|---|---|
| Lap-level inputs, 2023–2026 | about 0.5 GB JSON | investigation 03 D3 |
| Telemetry inputs, Race + Qualifying, 2023–2026 | about 28 GB JSON, upper bound | investigation 03 D3 |
| One race of telemetry in memory | about 600,000 rows × 15 columns: tens of MB | 3.84 rows/s × 22 cars × 2 h |
| Parquet compression | **unknown**: measure on the first race | — |

## 12. Analysis agenda

Each question names the table that answers it and what it settles in the maths. Exploration that shapes methods uses 2023 and 2024 only (principle 5).

| # | Question | Table | Settles |
|---|---|---|---|
| A1 | Dry, red-flag-free races per season | `laps`, `status` | How much data each era really offers |
| A2 | Share of clean laps; why laps are rejected | `laps`, `status`, `pits` | The clean-lap rule (3.1) |
| A3 | Residual σ of clean laps by venue | `laps` | Noise level in 3.1; the σ used in investigation 02 |
| A4 | Stop-lap and compound spread; prior influence H by cut lap on real races | `laps`, `pits` | Investigation 02 on real data |
| A5 | Pit-lane time by venue, green against safety car | `pits`, `status` | Pit loss and the 0.55 ratio (3.3) |
| A6 | Safety car starts and durations by venue | `status` | Safety-car rate (3.3) |
| A7 | Gap ahead against lap-time loss | `gaps`, `laps` | Traffic rule (3.4) |
| A8 | Is wear linear? Residuals against tyre age | `laps` | Whether q_c is needed |
| A9 | Telemetry coverage, sampling gaps, location scale across seasons | `telemetry` | Whether investigation 05's gap pattern holds |
| A10 | Trap speed against telemetry; DRS-closed straights per venue | `telemetry`, R2 | Whether the L/D check (4.11) is feasible |
| A11 | Averaged-location curvature against TUMFTM | `venue_geometry` | Reference line; curvature error on μ (4.7) |

A1 to A8 need only lap-level data. A9 to A11 need telemetry.

## 13. Build order (maths system only)

1. Synthetic generator and the R1 readers, tested on `data/probe/` samples and synthetic data. No dependency on the product.
2. R1 lap-level tables from the product cache once it exists; analyses A1 to A8 on 2023–2024; publish `race_laps_clean`.
3. Telemetry R1 and R2 with quality checks, once telemetry is in the cache; analyses A9 to A11; publish `venue_geometry`, `lap_features`.
4. R3 fits, validated by synthetic recovery first, then real holdout; publish `laptime_decomposition`, `vehicle_parameters`.

Each step's findings go into investigations and `MATHEMATICAL_MODEL.md`.

## 14. Questions for a person

1. Will the product's cache include `car_data` and `location` for Race and Qualifying (section 2)? Without them, steps 3 and 4 have no input.
2. Where should the maths system's code live: `research/` at the top level, as sketched, or elsewhere? It must stay out of `parc/`.
3. Decided (`docs/DECISIONS.md` D11): only published static geometry is exempt from leak checks; a line from telemetry carries its cut (section 7, item 5).
4. Is limiting exploration to 2023–2024 acceptable (principle 5)?
