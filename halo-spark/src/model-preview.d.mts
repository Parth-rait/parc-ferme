export type GgvInput = { speed_mps: number[]; lateral_max_mps2: (number | null)[] };
export type ScreeningConfig = {
  trackLengthM: number;
  gripScale: number;
  vehicleMassKg: number;
  downforceScale: number;
  dragScale: number;
  trackProfile: "balanced" | "high_speed" | "technical";
  objective: "lap_time" | "energy";
  topKnotPolicy: "cap_at_last_valid" | "reject";
};
export type ScreeningResult = {
  kind: "SCREENING_ESTIMATE";
  estimatedTimeS: number;
  meanSpeedMps: number;
  maxSpeedMps: number;
  energyIndex: number;
  validInputKnots: number;
  missingInputKnots: number;
  speedMps: number[];
};
export function runScreeningModel(ggv: GgvInput, config: ScreeningConfig): ScreeningResult;
