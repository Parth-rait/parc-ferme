// Hand-written shapes for the payloads the OpenAPI schema types as `Any`
// (see src/parc/mcp/views.py `race_state` and tests/mcp/test_views_a5.py for the source of truth).
// Everything the API sends that is a number to a person is a Figure with an evidence label.

import type { components } from "./api.gen";

// ---- generated from ui/openapi.json (npm run gen:api) ----
type Schemas = components["schemas"];
export type RaceEntry = Schemas["RaceEntry"];
export type WhatIfRequest = Schemas["WhatIfRequest"];
export type DecisionAuditRequest = Schemas["DecisionAuditRequest"];
export type AskRequest = Schemas["AskRequest"];
export type CompareRequest = Schemas["CompareRequest"];
export type ErrorBody = Schemas["ErrorBody"];
export type MetricsResponse = Schemas["MetricsResponse"];

// ---- figures ----
export type Evidence = "MEASURED" | "INFERRED" | "MODELLED" | "CITED" | "ASSUMED";
export type Mode = "ex_ante" | "ex_post";

export interface Figure {
  value: number | string;
  unit: string;
  evidence: Evidence;
  source: string;
  caveat: string | null;
  mode: Mode;
}

/** `{label, figure}` pair; null when the value is missing (never a made-up number). */
export interface Labelled {
  label: string;
  figure: Figure;
}
export type MaybeLabelled = Labelled | null;

/** A tagged series (the outline): one value per sample. */
export interface TaggedSeries {
  label: string;
  unit: string;
  evidence: Evidence;
  source: string;
  caveat: string | null;
  mode: Mode;
  columns: string[];
  values: number[][];
}

// ---- race state ----
export interface TowerRow {
  driver: string;
  status?: string;
  session?: string;
  order: MaybeLabelled;
  position?: MaybeLabelled;
  lap?: MaybeLabelled;
  last_lap_time?: MaybeLabelled;
  gap_to_leader?: MaybeLabelled;
  gap_ahead?: MaybeLabelled;
  compound?: MaybeLabelled;
  stint?: MaybeLabelled;
  tyre_age?: MaybeLabelled;
  pit_stops?: MaybeLabelled;
  best_lap_time?: MaybeLabelled; // cut 0: qualifying classification
}

export interface TimingTower {
  kind: "race" | "qualifying_classification" | string;
  label: string;
  rows: TowerRow[];
}

export interface StintEntry {
  stint: MaybeLabelled;
  compound: MaybeLabelled;
  fresh_tyre: MaybeLabelled;
  first_lap: MaybeLabelled;
  last_lap_at_cut: MaybeLabelled;
  laps_at_cut: MaybeLabelled;
}
export interface DriverStints {
  driver: string;
  stints: StintEntry[];
}

export interface GapPoint {
  lap: number;
  gaps: { driver: string; gap_to_leader: MaybeLabelled }[];
}

export interface PacePoint {
  lap: MaybeLabelled;
  tyre_age: MaybeLabelled;
  lap_time: MaybeLabelled;
}
export interface PaceDriver {
  driver: string;
  label: string;
  caveat: string | null;
  stints: { stint: MaybeLabelled; compound: MaybeLabelled; points: PacePoint[] }[];
}

export interface CarPosition {
  driver: string;
  lap: MaybeLabelled;
  session_time_s: MaybeLabelled;
  x_m: MaybeLabelled;
  y_m: MaybeLabelled;
  z_m: MaybeLabelled;
}

/** One outline sample: `[x_m, y_m]` for a store built before D78, `[x_m, y_m, z_m]` after it (`columns` says which).
 * `values` stays `number[][]` so both shapes load; `src/replay3d.ts` reads the third value only when `columns` names `z_m`. */
export type OutlineRow = [number, number] | [number, number, number];

/** Where sector 1 and sector 2 end, as indices into `track_outline.outline.values` (the outline's own lap). Drawing only. */
export interface SectorMarks {
  label: string;
  evidence: Evidence;
  source: string;
  caveat: string | null;
  mode: Mode;
  ends: [number, number];
}

/** A polyline in the outline's own columns (the pit lane, from stops completed at or before the cut). */
export interface TrackPolyline {
  label: string;
  unit: string;
  evidence: Evidence;
  source: string;
  caveat: string | null;
  mode: Mode;
  columns: string[];
  values: number[][];
}

export interface TrackOutlineBlock {
  label: string;
  outline: TaggedSeries;
  cars: CarPosition[];
  message: string | null;
  /** Both optional: null or absent when the data cannot give them. */
  sectors?: SectorMarks | null;
  pit_lane?: TrackPolyline | null;
}

/** One driver's real position samples for the cut lap (`GET /api/race/positions`, D69). `values` rows
 * follow `columns` (`t_s`, `x_m`, `y_m`); `gaps_before` lists the sample indexes that follow a gap. */
export interface PositionDriverPayload {
  driver: string;
  gaps_before: number[];
  samples: TaggedSeries;
}
export interface PositionSamplesPayload {
  race_id: string;
  cut_lap: number;
  lap: number;
  from_lap: number | null;
  label: string;
  window_start_s: MaybeLabelled;
  window_end_s: MaybeLabelled;
  drivers: PositionDriverPayload[];
  message: string | null;
}

export interface WeekendSession {
  session: string;
  role: string | null;
  status: "ok" | "excluded" | string;
  reason: string | null;
  timed_laps?: MaybeLabelled;
  long_runs?: Record<string, MaybeLabelled>;
}
export interface WeekendCoverage {
  label: string;
  sessions: WeekendSession[];
}

export interface RaceState {
  race_id: string;
  cut_lap: number;
  backend_name: string;
  evidence_labels: Evidence[];
  race_laps: Labelled;
  cut_moment_s: Labelled;
  eligibility: { race: string };
  timing_tower: TimingTower;
  stints: DriverStints[];
  track_status: {
    code?: MaybeLabelled;
    meaning?: string[];
    note?: string;
    history?: { lap: number; code: string | null; meaning: string[] }[];
    history_evidence?: Evidence;
    history_source?: string;
  };
  weather: Record<string, unknown> & { note?: string };
  positions: {
    cars: CarPosition[];
    retired: { driver: string; last_lap: MaybeLabelled }[];
    no_position_yet: string[];
    note: string | null;
  };
  weekend_coverage: WeekendCoverage | null;
  gap_trace: GapPoint[];
  pace_by_tyre_age: PaceDriver[];
  track_outline: TrackOutlineBlock;
  not_yet_timed: string[];
}

// ---- strategy results (StrategyBackend) ----
export interface Action {
  pit_laps: number[];
  compounds: string[];
}

export interface StrategyEnvelope {
  race_id: string;
  cut_lap: number;
  backend_name: string;
  evidence_labels: Evidence[];
  status: "ok" | "unavailable";
  refusal: string | null;
  reason: string | null;
  caveats: string[];
  priors_dominant: string[];
  prior_sources: Record<string, string>;
  inventory_unverified: boolean;
}

/** One projected lap of one scenario: the lap and two labelled figures (`MODELLED`). */
export interface ProjectedPoint {
  lap: number;
  scenario: "baseline" | "alt";
  gap_to_leader_s: Figure | null;
  position: Figure | null;
}

export interface WhatIfResult extends StrategyEnvelope {
  baseline_action: Action | null;
  alt_action: Action | null;
  baseline_exp_pts: Figure | null;
  alt_exp_pts: Figure | null;
  delta_pts: Figure | null;
  ci_90: Figure[] | null;
  p_alt_better: Figure | null;
  distinguishable: boolean | null;
  position_dist_baseline: Record<string, Figure> | null;
  position_dist_alt: Record<string, Figure> | null;
  projected_lap_trace: ProjectedPoint[] | null;
  mc_se: Figure | null;
  param_se: Figure | null;
}

export type VerdictCode =
  | "good_call"
  | "unlucky"
  | "lucky"
  | "mistake"
  | "too_close_to_call"
  | "pending_hindsight";

export interface DecisionAuditResult extends StrategyEnvelope {
  driver: string;
  decision_lap: number;
  verdict: VerdictCode | null;
  threshold_verdicts: Record<string, VerdictCode> | null;
  ex_ante_regret_pts: Figure | null;
  ex_post_regret_pts: Figure | null;
  p_poor_ex_ante: Figure | null;
  p_poor_ex_post: Figure | null;
  ci_90: Figure[] | null;
  recommended_action: Action | null;
  actual_action: Action | null;
  /** What the ex_ante half alone says, by the verdict rule's lines (set by the API, never computed here). */
  ex_ante_judgement?: AnteJudgement | null;
}

export type AnteJudgement = "sound" | "poor" | "between";

export interface AskResult {
  status: string;
  race_id: string;
  cut_lap: number;
  backend_name: string | null;
  evidence_labels: Evidence[];
  code: string | null;
  reason: string | null;
  hint: string | null;
  [key: string]: unknown;
}

// ---- compare laps (POST /api/race/compare; shape of parc.mcp.views.compare_laps) ----
export interface CompareSelection {
  driver: string;
  lap: number;
  label: string;
  compound: MaybeLabelled;
  tyre_age: MaybeLabelled;
  sectors: Record<string, MaybeLabelled>; // s1, s2, s3, lap
  speed_traps: Record<string, MaybeLabelled>; // speed_i1, speed_i2, speed_fl, speed_st
  trace_usable: boolean;
  fallback_reason: string | null;
  /** `distance_m`, `t_lap_s`, `speed_kmh`, `throttle`, ...: one tagged series each. */
  trace: Record<string, TaggedSeriesFlat> | null;
  zones: CompareZone[] | null;
  zones_note?: string;
  coasting_pct: MaybeLabelled;
}

/** A trace series: a flat list of values with its own label, unit, evidence and mode. */
export interface TaggedSeriesFlat {
  label: string;
  unit: string;
  evidence: Evidence;
  source: string;
  caveat: string | null;
  mode: Mode;
  values: (number | boolean | null)[];
}

export interface CompareZone {
  zone: string;
  time_s: MaybeLabelled;
  min_speed: MaybeLabelled;
  max_speed: MaybeLabelled;
}

export interface CompareResponse {
  race_id: string;
  /** The cut the compare was read at: the largest selected lap plus one, capped at the race length (D68). */
  cut_lap: number;
  backend_name: string;
  evidence_labels: Evidence[];
  selections: CompareSelection[];
}
