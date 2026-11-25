# Research registry

Every outside source the project reads, reuses or tests against: what it is, its licence, who uses it, and what the project does with it. Its purpose is that no agent rediscovers, rewrites or quietly copies the same material twice. `references/REFERENCES.md` still records the pinned copies kept under `references/`; this file covers everything, pinned or not.

Started 2026-11-24 from two external reviews and the checks behind `docs/MATHEMATICAL_MODEL.md`; updated 2026-11-25 for the third pass of the maths (`docs/investigations/reviews/2026-11-25/`). A source is listed as **verified** only when its page or file was opened; otherwise it says what was not checked.

## Rules

1. `references/` holds pinned upstream code, read-only, never imported by `parc/`.
2. Code under LGPL-3.0 is read and benchmarked, not copied. Copying any outside code needs a licence review recorded here first.
3. Data under a non-commercial licence (CC BY-NC, CC BY-NC-SA) stays non-commercial, and derived data keeps the share-alike terms where they apply.
4. Game and generic-simulator parameters are priors or test worlds, never evidence about real cars.
5. A source reaches the product only through an existing interface (`PLAN.md`), never as a second engine, estimator, downloader or track model.

## Decision codes

| Code | Meaning |
|---|---|
| A | Use directly (data or rules the project depends on) |
| B | Adapt behind an existing project interface |
| C | Independent benchmark only |
| D | Synthetic test world only |
| E | Theory to read; nothing implemented from it |
| F | Rejected, with the reason |

## Sources

### Data and rules

| Source | Version or date | Licence | Used by | Decision | Status | Notes |
|---|---|---|---|---|---|---|
| OpenF1 API (openf1.org) | probe of 2026-11-21; docs read 2026-11-25 | unofficial API; terms not reviewed | Tasks 6, 6a; MM 2, 3.1, 4.6 | A | in use (probe) | Car data about 3.7 Hz; units and fields confirmed in investigation 03. Docs: `stints.tyre_age_at_start` is laps completed; stints carry no tyre-set identifier; `car_data.speed` is in km/h with no stated quantisation rule |
| FastF1 | ≥ 3.9 | not reviewed | Task 6 fallback | A | planned | Needs an F1TV login since October 2026 |
| TUMFTM racetrack-database | last change 2021-09-18 | LGPL-3.0 | Task 6c | A | planned | 16 of the 26 venues raced 2023–26; layouts changed since 2021 are stale |
| TUMFTM f1-timing-database | 2014–2019 | CC BY-NC-SA 3.0 | MM 3.3 | B | verified | SQLite; tables include `fcyphases` (SC and VSC per lap) and pit fields in `laps`. Era-flagged prior data for the safety-car hazard |
| FIA 2026 F1 Regulations, Section C Technical | Issue 21, 2026-10-19 | FIA | MM 4.1, 10; shared rule file | A | verified | Values in MM 10 match Issue 17; C5.2.10(ii) qualifying floor to confirm. Read for the third pass: C4.1, C4.5.2, C4.6, C4.7, C5.2.3 to C5.2.5, Appendix C1 Part A |
| FIA 2026 F1 Regulations, Section B Sporting | Issue 09, 2026-10-01 | FIA | MM 3.5; Tasks 9, 11 | A | verified | B6.3.6 tyre rule, B6.1.2b.ii mandatory tyres, B6.2.4 set allocation, B1.6.3a pit-lane speed |
| FIA competition notes, Pirelli previews | per event, 2026 | FIA | MM 3.5 | A | verified (Silverstone) | Names the mandatory race tyres per event |
| Jolpica F1 API | — | not checked | — | — | not checked | Named by the second review; not opened |
| Race fuel limit and typical use, 2019–25 | Wikipedia (Formula One regulations), Autosport; SlashGear | press and reference pages | MM 3.2 | A | search results only, not opened | 110 kg limit from 2019; 95 to 110 kg typically used. Secondary sources: replace with the Technical Regulations of those years when a fuel prior is fitted |

### Code and simulators

| Source | Version | Licence | Used by | Decision | Status | Notes |
|---|---|---|---|---|---|---|
| LibreCorsa (github.com/KhazP/librecorsa) | `70b4bf7`, pinned in `references/librecorsa-mit` | MIT at this commit; AGPL-3.0 upstream since 2026-11-15 | MM 7, 10; B1.2 | D | in use | Its ERS-K speed taper and override curve don't match C5.2.8; patch them before using it for energy (MM 10) |
| TUMFTM race-simulation | HEAD, not pinned | LGPL-3.0 | Tasks 10, 11; MM 7 | C | verified (README) | 121 race parameter files, 2014–2019; Python 3.8; README: exact reproduction of real races is practically impossible |
| TUMFTM laptime-simulation | HEAD, not pinned | LGPL-3.0 | B1.1; MM 5 | C | listed in PLAN.md | Cross-check of the quasi-steady solver on identical inputs |
| TUMFTM global_racetrajectory_optimization | — | licence not checked | Task 6c | E | not opened | Racing-line methods; the second review describes minimum-curvature and minimum-time options |
| apex-f1, slipstream | HEAD on 2026-11-21 | see `references/REFERENCES.md` | — | E | read | Game code; ideas only |
| Inductiva wind-tunnel | HEAD on 2026-11-21 | no licence file: read and run only | MM 4.11 | E | read, not run | Static case holds the tutorial motorbike, not the car |
| Project Chrono (vehicle module) | — | licence not checked | — | D | not opened | Named by both reviews as a higher-fidelity test world |
| Cappello and Hoegh code, F1_SSM_Paper | — | not checked | MM 3.9 | C | not opened | Repository named in the first review's resource list; Stan |

### Papers

| Source | Where | Used by | Decision | Status | Notes |
|---|---|---|---|---|---|---|
| Cappello and Hoegh, state-space tyre degradation | arXiv 2512.00640 (2025-11-29); Journal of Sports Analytics, DOI 10.1177/22150218261446170 (online 2026-04-27) | MM 3.1, 3.9 | C | arXiv verified (abstract, results table); journal version listed by ACM and ResearchGate, publisher page refused automated access | arXiv: one driver, one race, rolling-origin folds within stints against an ARIMA(2,1,2) baseline; compound differences not statistically distinct. The journal evaluation was not opened and is not relied on |
| Heilmeier et al. 2020, Monte Carlo race simulation | Applied Sciences 10(12):4229 | MM 3.3, 3.4 | E | verified | SC and VSC by race phase, lap factors |
| Heilmeier et al. 2018, race simulation; 2019, quasi-steady lap simulation | ITSC 2018; EVER 2019 | MM 3, 5 | E | not opened | DOIs from the first review's resource list |
| Heilmeier et al. 2020, Virtual Strategy Engineer | Applied Sciences, DOI given by the second review | later | E | not opened | — |
| Fieni et al., learning-based race strategies | arXiv 2512.21570 (2025-12-25) | B1.2 | E | verified | v1 title "Towards Learning-Based Formula 1 Race Strategies"; benchmarks RL against a mixed-integer optimum |
| Wüthrich et al., bridging RL and MPC | arXiv 2604.00826 | B1.2 | E | verified (search) | — |
| Fieni et al., multi-agent race strategies | arXiv 2602.23056 (2026-02-26) | later | E | verified | Rival response |
| Santillana, Pitwall | arXiv 2607.06495 (2026-07-07) | MM 3.9, 7; Task 13 | C | verified (summary) | Nearest published system: calibrated Monte Carlo plus claim-checked briefings; no code URL given |
| Aguad and Thraves 2024, pit strategy as a game | EJOR | later | E | not opened | Rival response as a Stackelberg game |
| West and Limebeer 2020, optimal tyre management | IFAC | — | E | not opened | Thermal tyre model; needs channels OpenF1 lacks |
| Rohan and Farhan 2026, piecewise against linear degradation | DOI 10.1177/17543371261495643 per the second review | MM 3.9 | E | could not open | Not relied on until opened |
| Kennedy and O'Hagan 2001; Brynjarsdóttir and O'Hagan 2014 | JRSS B; Inverse Problems | MM 3.6, 6.2 | E | from memory | Model discrepancy |
| Varney et al. 2020, DrivAer experimental data | Fluids 5(4):236 | MM 4.11 | C | verified | 25 % scale road car; dataset CC BY-NC 4.0 |
| Turbulence Modeling Resource | tmbwg.github.io/turbmodels | MM 4.11 | C | verified | Moved from NASA Langley in February 2026 |
| ASME V&V 20-2009 (R2021) | ASME | MM 4.11 | E | not opened | — |
| Massaro and Limebeer 2021, minimum-lap-time optimization and simulation | Vehicle System Dynamics | MM 4.12 | E | listed (search), not opened | Survey of quasi-steady-state and transient lap simulation; the g-g-v envelope the axle car follows |
| Lovato and Massaro 2022, three-dimensional free-trajectory quasi-steady-state method | Vehicle System Dynamics 60(5) | MM 4.12 | E | listed (search), not opened | g-g-g maps for three-dimensional tracks |
| Pacejka, Tire and Vehicle Dynamics | book | MM 4.4 | E | from memory | Magic Formula: peak friction linear in normalised load; reason the power law is not used |

## Claims from the external reviews that did not hold

| Claim | Review | Finding |
|---|---|---|
| Add an explicit track-evolution term beside the fuel term | first | A linear term is exactly collinear with laps remaining (MM 3.2, check c1) |
| LibreCorsa is at `NatalTiger26/reasoning-loop-detection-and-weight-editing` | first | Wrong repository; the pinned copy is `KhazP/librecorsa` |
| Fieni et al., arXiv 2512.21570, could not be verified | second | It exists (arXiv, 2025-12-25) |
| The project has no Git repository | second | Out of date: the repository has commits since 2026-11-21. There is no Python package yet |
| Cappello and Hoegh validate on 19 dry sessions of 2025 | second, third | Not verified. A journal version exists, but its evaluation could not be opened; the arXiv case study is one driver in one race |
| "Two different dry compounds" is the 2026 rule | plan, first review | Only when the FIA names two mandatory race tyres; it may name one (B6.1.2b.ii) |

Claims from the third and fourth reviews, with their verdicts, are in `docs/investigations/reviews/2026-11-25/README.md`.
