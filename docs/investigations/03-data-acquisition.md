# 03: Data acquisition: what to download, exactly how, and how much

Investigation date: 2026-11-21. Machine-readable record: `03-data-acquisition.json`. Parents: 01, 02.

Evidence comes from three places, kept separate below:

- **[req]** small test requests to `api.openf1.org/v1` made in this session: about 30 requests, each one session, one lap or one minute, never a season. Responses are in the session scratchpad, not in the project.
- **[docs]** openf1.org/docs and openf1.org/auth.html, read on 2026-11-21 through a fetch agent.
- **[gh]** the GitHub API listing of TUMFTM/racetrack-database.

## A. Investigation identification

| Field | Value |
|---|---|
| Feature | Data acquisition for the whole project |
| Objective | Confirm every needed OpenF1 endpoint's fields, units, filters, limits and size; list TUMFTM circuit coverage for 2023 to 2026; compare with `PLAN.md` Task 6; write a download specification |
| Target path | `parc/f1/ingest/` (Task 6, not built) |
| Document | `docs/MATHEMATICAL_MODEL.md` section 2 |
| Parents | 01 (field audit), 02 (practice laps) |
| Status | completed for field names and coverage; rate limits and full-season size are **unverified** (not documented, and a season was deliberately not downloaded) |

## B. Conceptual understanding

Every number the system shows starts here, so the ingest decides what the models can ever know. Three things matter mathematically:

1. **Which variables exist.** The models may use only these (data rules in `CLAUDE.md`).
2. **Their resolution.** Integer km/h and a ~0.26 s irregular sampling interval set the floor on vehicle-layer accuracy (investigation 05).
3. **Their keys.** Every gold table needs `event, session, lap` so the cut can be enforced (Task 4). A field that cannot be placed on a lap cannot be read safely.

## C. Mathematical formulation

Only bookkeeping relations; no physical model.

```
size_session ≈ N_drivers × duration_s × (rate_car·bytes_car + rate_loc·bytes_loc)
distance(m) = location_step(units) / 10            [req: measured ratio 10.003]
tyre_age(lap) = tyre_age_at_start + (lap − lap_start)
pit_in(lap) ⇔ lap = pit.lap_number;  pit_out(lap) ⇔ laps.is_pit_out_lap
```

Location scale, measured [req]: over one minute (2026 São Paulo race, driver 12), the median of |Δ(x, y)|/Δt was 436.25 units/s, and the median car_data speed was 43.61 m/s, a ratio of 10.003. **Location units are decimetres** (documented nowhere [docs]). This is a median-to-median check on one minute: it is consistent with 10, not a calibration.

## D. Data and evidence

### D1. OpenF1 endpoints, as observed

Authentication: "Historical data (from 2023 onwards) is free and accessible without authentication. Real-time data requires a paid subscription." [docs]. No request in this session needed a token or returned a rate-limit header [req].

| Endpoint | Key filter | Fields observed [req] | Notes |
|---|---|---|---|
| `meetings` | `meeting_key`, `year` | `meeting_key, meeting_name, circuit_key, circuit_short_name, circuit_type, date_start, date_end, gmt_offset, is_cancelled, year, …` | `is_cancelled` is new relative to the plan |
| `sessions` | `year`, `meeting_key`, `session_name` | `session_key, session_name, session_type, date_start, date_end, meeting_key, circuit_short_name, is_cancelled, year, …` | Names seen: `Practice 1/2/3`, `Qualifying`, `Race` |
| `drivers` | `session_key` | `driver_number, name_acronym, team_name, team_colour, full_name, …, country_code` | `country_code` deprecated, removed end of 2026 [docs]; not needed |
| `laps` | `session_key`, `driver_number`, `lap_number` | `lap_number, lap_duration, date_start, duration_sector_1..3, i1_speed, i2_speed, st_speed, is_pit_out_lap, segments_sector_1..3` | **No compound, tyre age or pit-in flag.** Lap 1 had a duration in the sample |
| `stints` | `session_key` | `stint_number, compound, lap_start, lap_end, tyre_age_at_start` | `lap_end` = in-lap; next `lap_start` = out-lap |
| `pit` | `session_key` | `lap_number, lane_duration, pit_duration, stop_duration, date` | `pit_duration` = `lane_duration`, "will be removed at the end of the 2026 season" [docs]. `stop_duration` from the 2024 US GP, null in 5 of 58 rows in the sample |
| `starting_grid` | **qualifying `session_key`, or `meeting_key`** | `position, driver_number, lap_duration, session_key, meeting_key` | **The race `session_key` returns 404 "No results found"** [req], although the docs describe it as "the starting grid for the upcoming race". No compound |
| `position` | `session_key`, `driver_number` | `date, position, driver_number` | Event-based: 14 rows for one driver over a race |
| `intervals` | `session_key`, `driver_number` | `date, gap_to_leader, interval` | About every 3.3 s; `interval` may be null. **1,081 rows, 153 KB per driver per race** |
| `race_control` | `session_key`, `category`, `flag` | `date, lap_number, category, flag, scope, sector, message, driver_number, qualifying_phase` | Categories seen: `Flag, Other, SessionStatus, SafetyCar`. SC messages: `SAFETY CAR DEPLOYED`, `SAFETY CAR IN THIS LAP`, `VIRTUAL SAFETY CAR DEPLOYED`, `VIRTUAL SAFETY CAR ENDING` (2023 Australia). `lap_number` non-null in all 212 rows of the sample |
| `weather` | `session_key` | `date, air_temperature, track_temperature, rainfall, humidity, pressure, wind_speed, wind_direction` | About once a minute |
| `car_data` | `session_key`, `driver_number`, `date>`/`date<` | `date, speed, throttle, brake, n_gear, rpm, drs` | Speed integer km/h; brake 0 or 100; throttle integer 0 to 100. **2026: `drs` null in all 229 samples; 2023: `drs` = 0.** No energy, ERS or active-aero channel |
| `location` | as `car_data` | `date, x, y, z` | Integers, decimetres (C) |

Sampling [req]: car_data median gap 0.240 s, mean 0.262 s, 90th percentile 0.400 s, maximum 0.88 s (3.84 rows/s). Location 3.73 rows/s. Sampling is **irregular**, which investigation 05 uses directly.

Other endpoints exist that the plan does not use [docs]: `session_result`, `overtakes` ("only available during races and may be incomplete"), `team_radio` (coverage "decreased significantly starting in 2026"), `championship_drivers` and `championship_teams` (both beta). `session_result` could check `cum_time_s` and finishing order in Task 6 quality checks; this is a suggestion only.

Filters and output [docs]: any non-array field, with `=, >, <, >=, <=`; dates parsed like Python's `dateutil`; `csv=true` returns CSV. **Rate limits, row caps and timeouts are not stated** [docs]. The auth page says only that authentication "increases rate limits".

### D2. Seasons [req]

| Year | Races listed | Cancelled | Still to run on 2026-11-21 | Usable races |
|---|---|---|---|---|
| 2023 | 23 | 1 (Imola) | 0 | 22 |
| 2024 | 24 | 0 | 0 | 24 |
| 2025 | 24 | 0 | 0 | 24 |
| 2026 | 25 | 2 (Sakhir, Jeddah) | 3 (Las Vegas 22 Nov, Lusail 29 Nov, Yas Marina 6 Dec) | 20 so far |

"Usable" still includes wet races, which the system refuses (invariant 10). The 2026 São Paulo race in the sample ran INTERMEDIATE → SOFT → SOFT → INTERMEDIATE, so it is wet. The dry-race count per year is **unknown** until the snapshot is built. It is the real size of the 2025 validation set and the 2026 test set, so the snapshot report must state it.

### D3. Size

Measured per row [req]: car_data 192 bytes of JSON, location 144 bytes. Per driver-hour: car_data 3.84 × 3600 × 192 ≈ 2.65 MB, location 3.73 × 3600 × 144 ≈ 1.93 MB, together **≈ 4.6 MB per driver-hour**.

| Scope | Estimate (JSON, upper bound: assumes 22 cars stream for the whole session) |
|---|---|
| Lap-level endpoints, one race | ≈ 4.5 MB: intervals ≈ 3.4 MB, laps ≈ 0.7 MB, the rest < 0.2 MB |
| Lap-level, one season | ≈ 110 MB |
| Telemetry, one race (2 h session) | ≈ 200 MB, ≈ 600,000 car_data rows |
| Telemetry, one qualifying or practice (1 h) | ≈ 100 MB |
| Telemetry, full weekend (R, Q, FP1 to 3) | ≈ 600 MB |
| Telemetry, 2023 to 2026, all five sessions | ≈ 55 GB |
| Telemetry, 2023 to 2026, race and qualifying only | ≈ 28 GB |

These are estimates from one minute of one car, scaled. Session durations are upper bounds, so the real sizes should come out lower. Columnar storage compresses this, but by how much is **unverified**. The investigation 01 figure of about 400,000 rows per race is revised to about 600,000 here, because the measured rate is 3.84 rows/s and 22 cars run in 2026.

### D4. TUMFTM racetrack-database [gh]

LGPL-3.0, 25 tracks, last pushed **2021-09-18**. Each track has a centreline with widths (`tracks/`) and a racing line (`racelines/`).

| 2023 to 2026 venue (OpenF1 name) | TUMFTM |
|---|---|
| Austin, Catalunya, Hungaroring (Budapest), Interlagos (SaoPaulo), Melbourne, Mexico City, Montreal, Monza, Sakhir, Shanghai, Silverstone, Spa-Francorchamps, Spielberg, Suzuka, Yas Marina, Zandvoort | present (16) |
| Kuala Lumpur (2026) | Sepang is present; **unverified** that the 2026 venue is Sepang |
| Baku, Imola, Jeddah, Las Vegas, Lusail, Madring, Miami, Monte Carlo, Singapore | **missing (9)** |

Layout changes after September 2021 are not in TUMFTM. From memory, these include Melbourne, Yas Marina and the Barcelona final sector; that list is **unverified**. Test: the TUMFTM length must match the length of a lap traced from OpenF1 location to within a tolerance, or the track is marked stale.

Alternative for every venue: OpenF1 location averaged over many clean laps. Task 6 already builds `track_outline` from one lap, so this would add no second source. **Hypothesis:** an average over about 20 cars × several laps gives a driven line that is better for curvature than TUMFTM's smoothed centreline. To be tested in a later investigation.

### D5. Notes for the product's Task 6 (for a person to decide; this investigation changes nothing in the product)

1. Add `starting_grid` to the endpoint list, **fetched with the qualifying session key or the meeting key**, not the race key.
2. Add `intervals`. Traffic and clean-air lap selection need the gap to the car ahead, and `position` alone does not give it.
3. Map `pit_lane_s` from `lane_duration`. Never read `pit_duration`, which is removed at the end of 2026.
4. Derive `pit_in` from `pit.lap_number`. `laps` has no pit-in flag. `pit_out` can come from `laps.is_pit_out_lap`, cross-checked against `stints.lap_start`.
5. Skip sessions with `is_cancelled` true, and sessions whose `date_end` is after the fetch time.
6. `track_status`: map `race_control` messages. `SafetyCar` category: `SAFETY CAR DEPLOYED` → `sc` until `SAFETY CAR IN THIS LAP` takes effect at the end of that lap; `VIRTUAL SAFETY CAR DEPLOYED` → `vsc` until `… ENDING`. `flag = RED` → `red`. `YELLOW` and `DOUBLE YELLOW` → `yellow`. The full message vocabulary across 2023 to 2026 is **unverified** beyond the samples, and the quality check should fail on an unknown SafetyCar message rather than ignore it.
7. `car_data` behind an opt-in flag, Race and Qualifying only at first, stored columnar. Add `location` beyond `track_outline` and `track_position` only with it.
8. Keep sector times and `i1_speed`, `i2_speed`, `st_speed` in the gold `laps` table (01). They cost nothing and feed the vehicle layer.
9. Record in `docs/DECISIONS.md`: location is in decimetres (measured), starting_grid is keyed by qualifying, and 2026 `drs` is null.

## E. Identifiability

| Quantity | Class | Reasoning |
|---|---|---|
| Lap time, sectors, trap speeds, compound, stint, pit-lane time | directly observed | fields above |
| Tyre age, pit in and out, laps remaining | directly calculable | stints and pit joined to laps |
| Track status per lap | calculable under assumptions | message vocabulary partly verified |
| Gap to car ahead per lap | calculable | intervals at ~3.3 s, nearest to lap end |
| Distance along lap | calculable, drifts | integrate speed, or project location (decimetres) |
| Active-aero mode, energy deployment, battery state | **unobserved** | no field; 2026 `drs` is null |
| Dry-race count per season | calculable after snapshot | unknown today |

This answers the question left for "investigation 00" in `MATHEMATICAL_MODEL.md` 2.2 and 4.2. On the evidence of one 2026 sample, OpenF1 exposes no active-aero or energy signal. The 2026 drag mode must be inferred from position on the lap, and it carries misclassification uncertainty.

## F. Predictive interpretation

Not a predictive model. What the data supports: lap-level strategy for dry races from 2023, and a vehicle layer only on integer-km/h speed at ~0.26 s irregular intervals, with no energy or aero-mode state.

## G. Validation and falsifiability

Each item can become a test or a check in the snapshot quality report:

1. Every endpoint response has exactly the fields in D1; a missing or renamed field is fatal (catches the `pit_duration` removal).
2. `starting_grid` is non-empty for every race with a qualifying session; empty is fatal.
3. For every pit stop, `stints.lap_end` = `pit.lap_number` and the next `lap_start` = `pit.lap_number + 1`.
4. An unknown SafetyCar message is fatal.
5. The location scale is 10 ± 0.3 units/m on a sample of laps from each season (median step over speed).
6. 2026 `drs` is all null. If it starts carrying values, that is new information and must be investigated, not silently used.
7. The track length from TUMFTM agrees with the OpenF1-traced lap length within a tolerance, or the venue is marked stale.
8. The snapshot reports dry races per season.

## H. Relationship to the project

Upstream: none (this is the source). Downstream: every gold table (Task 6), the cut (Task 4), the vehicle layer. The maths system makes no network calls. It reads the product's raw cache read-only (`docs/MATHS_DATA_PIPELINE.md` section 2), so section J is offered as notes for the product's own fetcher, not as a second downloader. TUMFTM files are data under LGPL-3.0, and using them needs a licence note in `docs/DECISIONS.md`.

## I. Findings

- **Established [req]:** the field lists in D1; `starting_grid` keyed by qualifying; `pit.lap_number` is the in-lap; integer km/h; irregular sampling at 3.84 rows/s; 2026 `drs` null; location in decimetres (one-minute check); seasons and cancellations in D2.
- **Established [docs]:** historical data needs no authentication; `pit_duration` and `drivers.country_code` are removed at the end of 2026; CSV and comparison filters.
- **Estimated:** sizes in D3.
- **Unverified:** rate limits; full SafetyCar vocabulary; the post-2021 layout-change list; Kuala Lumpur = Sepang; compression ratio.
- **Unknown:** dry-race counts per season.

## J. Download notes for the product's fetcher (for a person to decide)

The maths system never downloads anything; see `docs/MATHS_DATA_PIPELINE.md` section 2. These notes describe what was found, should the product's own fetcher (`PLAN.md` Task 6) use them. Its planned signature `fetch(year, out, client, max_per_s=2.5)` would need only a switch for telemetry.

**Seasons:** 2023, 2024 (tuning), 2025 (validation), 2026 (test). Fetching 2026 is allowed; using it for tuning is not (invariant 5). Re-fetch 2026 after Yas Marina (6 Dec) for the complete season.

**Sessions:** Race, Qualifying, Practice 1 to 3. Skip sprint sessions (as the plan says), cancelled sessions, and sessions that have not ended.

**Storage:**

```
data/raw/openf1/                          shared download cache, never edited
  {year}/{meeting_key}/meeting.json
  {year}/{meeting_key}/{session_key}/{endpoint}.json
  {year}/{meeting_key}/{session_key}/car_data/{driver_number}.json     (opt-in)
  {year}/{meeting_key}/{session_key}/location/{driver_number}.json     (opt-in)
  manifest.jsonl   one line per request: url, params, fetched_at, http_status, bytes, sha256
data/snapshots/<name>/bronze/             what Task 6 calls bronze: copied from the cache, hashed into the snapshot manifest
```

**Fetch order:**

1. `sessions?year=Y`, then `meetings?year=Y`. Filter as above.
2. Per meeting: `starting_grid?meeting_key=M`.
3. Per session: `drivers`, `laps`, `stints`, `pit`, `race_control`, `weather`, `position`.
4. Per race session, per driver: `intervals`.
5. Opt-in, per driver, Race then Qualifying: `car_data`, then `location`.

**Requests:** 7 per session, 1 per meeting for the grid, and 22 per race for intervals. Telemetry adds 44 per session (22 drivers × 2 endpoints). For 24 meetings × 5 sessions that is 24 × (5 × 7 + 1 + 22) ≈ 1,400 requests a season without telemetry, plus 24 × 2 × 44 ≈ 2,100 with telemetry on R and Q: about 9.5 minutes and 14 minutes at 2.5 requests/s.

**Caching:** a file present with a manifest line of status 200 (or 404 "No results found", stored as an empty list) is never re-fetched, unless `--refresh` is given for that session. Snapshots copy from the cache; the cache is never edited in place.

**Retries:** on 429, 5xx or a timeout (60 s), exponential backoff from 1 s with jitter, at most 5 attempts, honouring `Retry-After` if present. On a 429, halve `max_per_s` for the rest of the run. The plan's 2.5 requests/s is untested: this session made about 30 requests at up to ~1.7/s without a 429.

**Checks after fetch:** the G1 to G8 list above goes into `quality_report.json`.
