export declare const PINS: Readonly<{ comparison: string; laps: string; ggv: string; riseOutline: string; carApp: string; ersApp: string }>;
export declare const OUTLINE_SCHEMA: string;
export declare const COMPARISON_SCHEMA: string;
export declare const COMPARISON_GRAPH: string;
export declare function sha256Hex(text: string): Promise<string>;
export declare function assertComparison<T>(artifact: T): T;

export type Difference = { name: string; ggv: unknown; world: unknown; status: string };
export type ComparisonSummary = {
  schema: string;
  graphId: string;
  graphVersion: string;
  evidence: string[];
  caveats: Record<string, string>;
  verdict: string;
  qssLapS: number;
  worldLapS: number;
  deltaS: number;
  deltaPct: number;
  maeMps: number;
  rmseMps: number;
  maxAbsMps: number;
  weighting: string;
  worldSamples: number;
  dropped: number;
  qssConverged: boolean;
  profile: { distanceM: number[]; qssMps: number[]; worldMps: number[] };
  world: { sourceRunId: string; replayId: string; lapNumber: number; trackId: string; vehicleId: string; worldCommit: string; raceId: string };
  parameters: { integrator: string; topKnotPolicy: string };
  assumed: { name: string; value: unknown; label: string }[];
  differences: Difference[];
  limitations: string[];
  functions: string[];
  inputs: { name: string; relpath: string; sha256: string }[];
  sourceFiles: Record<string, string>;
  runtime: Record<string, string>;
};
export declare function summarizeComparison(artifact: unknown): ComparisonSummary;

export type LapRow = { lap: number; timeS: number; driverId: string; compound: string; fuelKg: number; notes: string[]; comparable: boolean };
export declare function classifyLaps(laps: unknown[], comparisonLap: number): LapRow[];

export type GgvPoint = { speed: number; value: number | null };
export type GgvSeries = { id: "lateral" | "drive" | "brake"; name: string; points: GgvPoint[] };
export declare function ggvSeries(ggv: unknown): {
  provenance: { label: string; origin: string; caveat: string } | null;
  contextHash: string;
  series: GgvSeries[];
};

export type SpeedBand = { id: "qss" | "world"; name: string; distanceM: number[]; values: number[] };
export declare function speedBands(summary: ComparisonSummary): SpeedBand[];

export type Turn = { number: number; name: string; sample: number; x: number; z: number };
export type TrackOutline = {
  name: string;
  lengthM: number;
  direction: string;
  credit: string;
  licence: string;
  licenceUrl: string;
  changes: string;
  sourceSha256: string;
  points: [number, number][];
  turns: Turn[];
};
export declare function trackOutline(outline: unknown): TrackOutline;
