// Test fixtures built from the real payload shapes (a live /api/race/state of 2024_monza, trimmed to
// four cars and made up of synthetic numbers). Used only by the tests; nothing imports this file in
// the app. Real timing data is never committed (CLAUDE.md data rules).

import type {
  Action,
  CompareResponse,
  CompareSelection,
  DecisionAuditResult,
  Evidence,
  Figure,
  Labelled,
  Mode,
  RaceEntry,
  RaceState,
  TowerRow,
  WhatIfResult,
} from "./types";

export const DRIVERS = ["AAA", "BBB", "CCC", "DDD"];
export const RACE_LAPS = 53;

export function fig(
  value: number | string,
  unit: string,
  evidence: Evidence = "MEASURED",
  caveat: string | null = null,
  mode: Mode = "ex_ante",
): Figure {
  return { value, unit, evidence, source: "fixture", caveat, mode };
}

export function lab(
  label: string,
  value: number | string,
  unit: string,
  evidence: Evidence = "MEASURED",
  caveat: string | null = null,
): Labelled {
  return { label: `${label} [ex_ante]`, figure: fig(value, unit, evidence, caveat) };
}

const OUTLINE = Array.from({ length: 60 }, (_, i) => {
  const a = (i / 59) * 2 * Math.PI;
  return [1000 * Math.cos(a), 600 * Math.sin(a)];
});

/** Stint layout of the fixture: every car starts on MEDIUM and pits once at lap 20 onto HARD. */
const PIT_LAP = 20;

export function stateAtLap(cut: number, total = RACE_LAPS): RaceState {
  const timed = cut >= 1 ? (cut === 1 ? [DRIVERS[0]] : DRIVERS) : [];
  const rows: TowerRow[] = timed.map((d, i) => ({
    driver: d,
    status: "running",
    order: lab("Order", i + 1, "place", "INFERRED", "Order at the cut moment, inferred."),
    position: lab("Position at last lap end", i + 1, "place"),
    lap: lab("Laps completed", cut, "lap"),
    last_lap_time: lab("Last lap time", 88.1 + i * 0.1234567, "s"),
    gap_to_leader: lab("Gap to leader", i * 2.3456789, "s"),
    gap_ahead: i === 0 ? null : lab("Gap to the car ahead", 2.3456789, "s"),
    compound: lab("Compound", cut > PIT_LAP ? "HARD" : "MEDIUM", "compound"),
    stint: lab("Stint", cut > PIT_LAP ? 2 : 1, "stint"),
    tyre_age: lab("Tyre age", cut > PIT_LAP ? cut - PIT_LAP : cut, "laps", "INFERRED", "FastF1 tyre life."),
    pit_stops: lab("Pit stops", cut > PIT_LAP ? 1 : 0, "stops", "INFERRED", "Counted in code."),
  }));

  const lapsSeen = Array.from({ length: cut }, (_, i) => i + 1);
  const gap_trace = lapsSeen.map((lap) => ({
    lap,
    gaps: (lap === 1 ? [DRIVERS[0]] : DRIVERS).map((d, i) => ({
      driver: d,
      // one missing value (a car in the pits on lap 7): the API sends null, never a made-up number
      gap_to_leader:
        d === "CCC" && lap === 7
          ? null
          : lab(`Gap to leader at the end of lap ${lap}`, i * 2.5 + lap * 0.01, "s"),
    })),
  }));

  const pace_by_tyre_age = cut < 2 ? [] : DRIVERS.map((d, i) => {
    const stintOf = (from: number, to: number, stint: number, compound: string) => ({
      stint: lab("Stint", stint, "stint"),
      compound: lab("Compound", compound, "compound"),
      points: Array.from({ length: Math.max(0, Math.min(to, cut) - from + 1) }, (_, k) => {
        const lap = from + k;
        return {
          lap: lab("Lap", lap, "lap"),
          tyre_age: lab("Tyre age", k + 1, "laps", "INFERRED", "FastF1 tyre life."),
          lap_time: lab("Lap time", 86 + i * 0.1 + k * 0.05, "s"),
        };
      }),
    });
    const stints = [stintOf(2, PIT_LAP - 1, 1, "MEDIUM")];
    if (cut >= PIT_LAP + 2) stints.push(stintOf(PIT_LAP + 1, total, 2, "HARD"));
    return {
      driver: d,
      label: `${d}: clean-lap time against tyre age, by stint [ex_ante]`,
      caveat: "Clean laps only (thresholds assumed).",
      stints: stints.filter((s) => s.points.length > 0),
    };
  });

  const stints = cut < 1 ? [] : DRIVERS.map((d) => ({
    driver: d,
    stints: [
      {
        stint: lab("Stint", 1, "stint"),
        compound: lab("Compound", "MEDIUM", "compound"),
        fresh_tyre: lab("Fresh set at stint start", "yes", "flag"),
        first_lap: lab("First lap of stint", 1, "lap"),
        last_lap_at_cut: lab("Last lap of stint so far", Math.min(cut, PIT_LAP), "lap"),
        laps_at_cut: lab("Laps in stint so far", Math.min(cut, PIT_LAP), "laps", "INFERRED", "Counted in code."),
      },
      ...(cut > PIT_LAP
        ? [
            {
              stint: lab("Stint", 2, "stint"),
              compound: lab("Compound", "HARD", "compound"),
              fresh_tyre: lab("Fresh set at stint start", "yes", "flag"),
              first_lap: lab("First lap of stint", PIT_LAP + 1, "lap"),
              last_lap_at_cut: lab("Last lap of stint so far", cut, "lap"),
              laps_at_cut: lab("Laps in stint so far", cut - PIT_LAP, "laps", "INFERRED", "Counted in code."),
            },
          ]
        : []),
    ],
  }));

  const cars = cut >= 1
    ? DRIVERS.map((d, i) => ({
        driver: d,
        lap: lab("Lap of the sample", cut, "lap"),
        session_time_s: lab("Session time of the sample", 100 * cut, "s"),
        x_m: lab("Map x", OUTLINE[(i * 7) % 60][0], "m"),
        y_m: lab("Map y", OUTLINE[(i * 7) % 60][1], "m"),
        z_m: lab("Map z", 100, "m"),
      }))
    : [];

  return {
    race_id: "2024_monza",
    cut_lap: cut,
    backend_name: "baseline_v1",
    evidence_labels: cut === 0 ? ["MEASURED", "INFERRED"] : ["MEASURED", "INFERRED"],
    race_laps: lab("Race distance", total, "laps"),
    cut_moment_s: lab(`Cut moment, end of the leader's lap ${cut}`, 100 * cut, "s"),
    eligibility: { race: "ok" },
    timing_tower:
      cut === 0
        ? {
            kind: "qualifying_classification",
            label: "Qualifying classification by best qualifying lap time (not the starting grid); the race has not started [ex_ante]",
            rows: DRIVERS.map((d, i) => ({
              driver: d,
              session: "Qualifying",
              order: lab("Qualifying order", i + 1, "place", "INFERRED", "Not the starting grid."),
              best_lap_time: lab("Best qualifying lap time", 79.3 + i * 0.1, "s"),
            })),
          }
        : { kind: "race", label: `Timing tower at the end of the leader's lap ${cut} [ex_ante]`, rows },
    stints,
    track_status: cut === 0 ? { note: "the race has not started", meaning: [] } : { code: lab("Track status", "1", "status code"), meaning: ["green"] },
    weather: cut === 0 ? { note: "weather" } : { air_temp_c: lab("Air temperature", 32.5, "degC") },
    positions: { cars, retired: [], no_position_yet: [], note: cut === 0 ? "race not started" : null },
    weekend_coverage: null,
    gap_trace,
    pace_by_tyre_age,
    track_outline: {
      label: "Track map at the cut [ex_ante]",
      outline: {
        label: "Track outline (map x, y) [ex_ante]",
        unit: "m",
        evidence: "MEASURED",
        source: "track_outline",
        caveat: "The leader's own lap 1 position samples, drawn as the circuit outline; not an official map.",
        mode: "ex_ante",
        columns: ["x_m", "y_m"],
        values: cut >= 1 ? OUTLINE : [],
      },
      cars,
      message: cut === 0 ? "race not started" : null,
    },
    not_yet_timed: cut === 1 ? DRIVERS.slice(1) : [],
  };
}

export const stateAtLap0 = stateAtLap(0);
export const stateAtLap1 = stateAtLap(1);
export const stateAtLap20 = stateAtLap(20);
export const stateAtLap38 = stateAtLap(38);

// ---- races ----

function race(race_id: string, season: number, name: string, refusal: RaceEntry["refusal_code"] = null, reason: string | null = null): RaceEntry {
  return {
    race_id,
    season,
    name,
    eligibility: refusal ?? "ok",
    reason,
    refusal_code: refusal,
    note: refusal ? "A refusal covers the whole race, at every lap (D54); no part of it is answered." : null,
    openable: refusal === null,
  };
}

export const racesWithAWetRace: RaceEntry[] = [
  race("2024_monza", 2024, "Italian Grand Prix"),
  race("2024_miami", 2024, "Miami Grand Prix"),
  race("2024_wet_fixture", 2024, "Wet fixture Grand Prix", "UNSUPPORTED_RACE_CONDITION", "A wet race."),
  race("2022_imola", 2022, "Emilia Romagna Grand Prix", "INSUFFICIENT_DATA", "No clean table for this race is available on this server."),
  race("2023_bahrain", 2023, "Bahrain Grand Prix"),
];

// ---- strategy results ----

const CAVEATS = [
  "Modelled by a lap-level race simulation fitted on timing data at the cut; ignores tyre temperature, damage, driver error and tyre-set inventory.",
];

function mod(value: number, unit: string, mode: Mode = "ex_ante"): Figure {
  return { value, unit, evidence: "MODELLED", source: "baseline_v1", caveat: CAVEATS[0], mode };
}

const NO_ACTION: Action = { pit_laps: [], compounds: [] };

/** Real shape: one entry per projected lap and scenario, each with its own figures. Synthetic values. */
function projectedTrace(cut: number, last: number): WhatIfResult["projected_lap_trace"] {
  const out: NonNullable<WhatIfResult["projected_lap_trace"]> = [];
  for (let lap = cut + 1; lap <= last; lap++) {
    for (const scenario of ["baseline", "alt"] as const) {
      out.push({
        lap,
        scenario,
        gap_to_leader_s: mod(10 + lap * (scenario === "alt" ? 0.7 : 0.5), "s"),
        position: mod(scenario === "alt" ? 5 : 4, "position"),
      });
    }
  }
  return out;
}

export const whatIfResponse: WhatIfResult = {
  race_id: "2024_monza",
  cut_lap: 20,
  backend_name: "baseline_v1",
  evidence_labels: ["MODELLED"],
  status: "ok",
  baseline_action: NO_ACTION,
  alt_action: { pit_laps: [25], compounds: ["HARD"] },
  baseline_exp_pts: mod(12.97, "points"),
  alt_exp_pts: mod(9.94, "points"),
  delta_pts: mod(-3.03, "points"),
  ci_90: [mod(-3.4469852665, "points"), mod(-2.6130147334, "points")],
  p_alt_better: mod(0.025, "probability"),
  distinguishable: true,
  position_dist_baseline: { "1": mod(0.225, "probability"), "2": mod(0.4, "probability") },
  position_dist_alt: { "1": mod(0.08, "probability") },
  projected_lap_trace: projectedTrace(20, 24),
  mc_se: mod(0.2535, "points"),
  param_se: mod(0.2603, "points"),
  priors_dominant: ["k_SOFT"],
  prior_sources: { k_SOFT: "default", pit_loss: "circuit_history" },
  inventory_unverified: true,
  refusal: null,
  reason: null,
  caveats: CAVEATS,
};

/** HTTP 200 with status "unavailable": the real shape (nulls, no evidence labels, a reason). */
export const whatIfUnavailable: WhatIfResult = {
  ...whatIfResponse,
  status: "unavailable",
  evidence_labels: [],
  baseline_action: null as never,
  alt_action: null as never,
  baseline_exp_pts: null,
  alt_exp_pts: null,
  delta_pts: null,
  ci_90: null,
  p_alt_better: null,
  distinguishable: null,
  position_dist_baseline: null,
  position_dist_alt: null,
  projected_lap_trace: null,
  mc_se: null,
  param_se: null,
  priors_dominant: [],
  prior_sources: {},
  inventory_unverified: false,
  reason: "ValueError: no legal alternative matches the request (stop lap 20, compound None, further stops 0)",
};

export const auditResponse: DecisionAuditResult = {
  race_id: "2024_monza",
  cut_lap: 38,
  backend_name: "baseline_v1",
  evidence_labels: ["MODELLED"],
  status: "ok",
  driver: "AAA",
  decision_lap: 20,
  verdict: "mistake",
  threshold_verdicts: { "1": "mistake" },
  ex_ante_regret_pts: mod(1.5, "points"),
  ex_post_regret_pts: mod(2.1, "points", "ex_post"),
  p_poor_ex_ante: mod(0.4, "probability"),
  p_poor_ex_post: mod(0.6, "probability", "ex_post"),
  ci_90: [mod(0.5, "points"), mod(2.5, "points")],
  recommended_action: { pit_laps: [32], compounds: ["SOFT"] },
  actual_action: NO_ACTION,
  priors_dominant: [],
  prior_sources: {},
  inventory_unverified: true,
  refusal: null,
  reason: null,
  caveats: CAVEATS,
};

export const auditUnavailable: DecisionAuditResult = {
  ...auditResponse,
  cut_lap: 19,
  status: "unavailable",
  verdict: null,
  threshold_verdicts: null,
  ex_ante_regret_pts: null,
  ex_post_regret_pts: null,
  p_poor_ex_ante: null,
  p_poor_ex_post: null,
  ci_90: null,
  recommended_action: null,
  actual_action: null,
  evidence_labels: [],
  reason: "the actual action is not visible yet at this view; scrub to at least decision lap + 2",
};

// ---- compare laps (real shape of POST /api/race/compare; every number synthetic) ----

function series(label: string, unit: string, evidence: Evidence, values: (number | boolean | null)[], caveat: string | null = null) {
  return { label: `${label} [ex_ante]`, unit, evidence, source: "fixture", caveat, mode: "ex_ante" as Mode, values };
}

const ZONES = ["T1", "T2", "T3"];

function compareSelection(driver: string, lap: number, k: number, withTrace = true): CompareSelection {
  const n = 40;
  const dist = Array.from({ length: n }, (_, i) => (i * 5793) / (n - 1));
  const t = dist.map((_d, i) => 0.164 + (i * 80) / (n - 1) + k * 0.05 * (i / n));
  const speed = dist.map((_, i) => 120 + 180 * Math.abs(Math.sin((i / n) * 3 * Math.PI)) - k * 2);
  return {
    driver,
    lap,
    label: `${driver}, lap ${lap} [ex_ante]`,
    compound: lab("Compound", "MEDIUM", "compound"),
    tyre_age: lab("Tyre age", lap, "laps", "INFERRED", "FastF1 tyre life."),
    sectors: {
      s1: lab("Sector 1", 25.1 + k * 0.1, "s"),
      s2: lab("Sector 2", 30.2 + k * 0.1, "s"),
      s3: lab("Sector 3", 24.3 + k * 0.1, "s"),
      lap: lab("Lap time", 79.6 + k * 0.3, "s"),
    },
    speed_traps: {
      speed_i1: lab("Speed trap, intermediate 1", 301 - k, "km/h"),
      speed_i2: lab("Speed trap, intermediate 2", 289 - k, "km/h"),
      speed_fl: lab("Speed at the finish line", 310 - k, "km/h"),
      speed_st: lab("Speed trap", 335 - k, "km/h"),
    },
    trace_usable: withTrace,
    fallback_reason: withTrace ? null : "trace_usable is False for this lap (fixture): sectors only, no trace is drawn",
    trace: withTrace
      ? {
          distance_m: series("Distance along the lap", "m", "INFERRED", dist, "Distance integrated from speed and rescaled to the lap length."),
          t_lap_s: series("Time since lap start", "s", "MEASURED", t),
          speed_kmh: series("Speed", "km/h", "MEASURED", speed),
          throttle: series("Throttle", "%", "MEASURED", dist.map(() => 99)),
        }
      : null,
    zones: withTrace
      ? ZONES.map((z, i) => ({
          zone: z,
          time_s: lab(`Time in ${z}`, 10 + i + k * 0.05, "s", "INFERRED", "Time in a zone, summed from samples."),
          min_speed: lab(`Lowest speed in ${z}`, 80 + 10 * i, "km/h"),
          max_speed: lab(`Highest speed in ${z}`, 280 - 10 * i, "km/h"),
        }))
      : null,
    coasting_pct: withTrace ? lab("Coasting share of the lap", 4.2 + k, "%", "INFERRED", "Share of samples with neither throttle nor brake.") : null,
  };
}

export function compareResponse(laps: [string, number][], total = RACE_LAPS, noTrace: string[] = []): CompareResponse {
  return {
    race_id: "2024_monza",
    cut_lap: Math.min(Math.max(...laps.map(([, n]) => n)) + 1, total),
    backend_name: "baseline_v1",
    evidence_labels: ["MEASURED", "INFERRED"],
    selections: laps.map(([d, n], k) => compareSelection(d, n, k, !noTrace.includes(`${d}:${n}`))),
  };
}

export const compareTwo = compareResponse([["AAA", 19], ["BBB", 20]]);
export const compareWithFallback = compareResponse([["AAA", 19], ["BBB", 20], ["CCC", 20]], RACE_LAPS, ["CCC:20"]);

// ---- audits at a view lap (ex_ante half only, then the hindsight half) ----

/** A decision audit read at a view lap before the flag: ex_ante figures, verdict pending, no hindsight. */
export const auditPending: DecisionAuditResult = {
  ...auditResponse,
  cut_lap: 22,
  decision_lap: 20,
  verdict: "pending_hindsight",
  threshold_verdicts: { "0.5": "pending_hindsight", "1": "pending_hindsight", "2": "pending_hindsight" },
  ex_post_regret_pts: null,
  p_poor_ex_post: null,
};

/** The same decision read at the flag: both halves and a verdict. */
export const auditAtFlag: DecisionAuditResult = { ...auditResponse, cut_lap: RACE_LAPS, decision_lap: 20 };
