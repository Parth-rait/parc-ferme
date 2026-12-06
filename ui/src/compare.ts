// Compare Laps (plan tab 3). Pure functions: which laps may be offered, what a request looks like, the
// table and the traces of a response. The UI computes no numbers: every plotted or shown value is the
// API's (a Figure with its evidence label and mode, or a tagged series), and nothing is plotted that the
// response did not return. The cut rule (D68) is the API's; here it is only displayed.

import type { Layout, PlotData } from "plotly.js";
import {
  PALETTE,
  cellOf,
  evidenceSummary,
  figValue,
  formatFigure,
  numValue,
  plainLayout,
  type Cell,
  type ChartSpec,
  type ColumnTyre,
  type EvidenceSummary,
  type MatrixPanel,
} from "./charts";
import { driverColours } from "./palette";
import type { CompareRequest, CompareResponse, CompareSelection, RaceState, TowerRow } from "./types";

export const MAX_SELECTIONS = 4;
export const MIN_SELECTIONS = 2;

export interface CompareChoice {
  driver: string;
  /** The laps that may be picked for this driver: 1 to the laps the tower shows completed, never past the cut. */
  laps: number[];
}

export interface CompareOptions {
  cut: number;
  total: number;
  leader: string | null;
  drivers: CompareChoice[];
  /** How many (driver, lap) pairs can be picked in all. */
  comparable: number;
  /** Why fewer than two laps can be compared, or null. */
  reason: string | null;
  /** The last-lap rule of the API, when the cut is the last lap. */
  lastLapNote: string | null;
}

export interface Selection {
  driver: string;
  lap: number;
}

/** The compare cut of the API (D68): the largest selected lap plus one, capped at the race length. Shown, not used to read. */
export function compareCutLap(laps: number[], total: number): number {
  return Math.min(Math.max(...laps) + 1, total);
}

function leaderOf(rows: TowerRow[]): string | null {
  let best: TowerRow | null = null;
  for (const r of rows) {
    const o = numValue(r.order);
    if (o === null) continue;
    if (best === null || o < (numValue(best.order) as number)) best = r;
  }
  return best?.driver ?? rows[0]?.driver ?? null;
}

/** The laps a person may pick, from the tower at the cut: laps up to the cut only, whatever the payload says. */
export function compareLapOptions(state: RaceState): CompareOptions {
  const cut = state.cut_lap;
  const total = numValue(state.race_laps) ?? 0;
  const timed = state.timing_tower.kind === "race" && cut >= 1 ? state.timing_tower.rows : [];
  const leader = leaderOf(timed);
  const last = total > 0 && cut >= total;
  const drivers: CompareChoice[] = [];
  for (const r of timed) {
    const done = numValue(r.lap);
    if (done === null) continue; // no completed-lap figure from the API: nothing is offered for this car
    const top = Math.min(Math.floor(done), cut, total);
    const laps: number[] = [];
    for (let n = 1; n <= top; n++) {
      if (last && n === total && r.driver !== leader) continue; // at the last lap only the leader's lap is comparable
      laps.push(n);
    }
    if (laps.length > 0) drivers.push({ driver: r.driver, laps });
  }
  const comparable = drivers.reduce((n, d) => n + d.laps.length, 0);
  let reason: string | null = null;
  if (cut < 1) reason = "The race has not started: no lap has ended, so there is nothing to compare.";
  else if (comparable < MIN_SELECTIONS) {
    reason =
      `Fewer than two laps can be compared at the cut after lap ${cut} (${comparable} offered): compare needs at least two, each a driver and a lap.` +
      (cut === 1 ? " At lap 1 only the leader has a timed lap; the other cars are still on lap 1." : "");
  }
  return {
    cut,
    total,
    leader,
    drivers,
    comparable,
    reason,
    lastLapNote: last
      ? `At the last lap of the race (lap ${total}) only the leader's lap can be compared; other cars' laps from ${total} are not offered.`
      : null,
  };
}

/** Problems with a set of selections, before any call. An empty list means the request may be sent. */
export function compareSelectionProblems(opts: CompareOptions, sels: Selection[]): string[] {
  const problems: string[] = [];
  if (sels.length < MIN_SELECTIONS || sels.length > MAX_SELECTIONS) {
    problems.push(`Choose 2 to 4 laps, each a driver and a lap (${sels.length} chosen).`);
  }
  const seen = new Set<string>();
  for (const s of sels) {
    const key = `${s.driver}:${s.lap}`;
    if (seen.has(key)) problems.push(`${s.driver} lap ${s.lap} is chosen twice.`);
    seen.add(key);
    const choice = opts.drivers.find((d) => d.driver === s.driver);
    if (s.lap > opts.cut) {
      problems.push(`${s.driver} lap ${s.lap} is after the cut (lap ${opts.cut}): only laps up to the cut can be compared.`);
    } else if (!choice || !choice.laps.includes(s.lap)) {
      problems.push(`${s.driver} lap ${s.lap} is not a lap that can be compared at this cut.`);
    }
  }
  return problems;
}

export interface CompareRequestResult {
  body: CompareRequest | null;
  problems: string[];
  /** The cut the API will read at (D68), for display. */
  readsAt: number | null;
}

export function compareRequest(raceId: string, opts: CompareOptions, sels: Selection[]): CompareRequestResult {
  const problems = compareSelectionProblems(opts, sels);
  if (problems.length > 0) return { body: null, problems, readsAt: null };
  return {
    body: { race_id: raceId, selections: sels.map((s) => ({ driver: s.driver, lap: s.lap })) },
    problems: [],
    readsAt: compareCutLap(
      sels.map((s) => s.lap),
      opts.total,
    ),
  };
}

/** The question sent to the agent to explain a shown comparison. It names every driver with a lap, in order,
 * in the form the backend `compare` playbook parses (one lap per driver). Null when there are fewer than two. */
export function explainQuestion(selections: { driver: string; lap: number }[]): string | null {
  if (selections.length < MIN_SELECTIONS) return null;
  const parts = selections.map((s) => `${s.driver} lap ${s.lap}`);
  if (parts.length === 2) return `Compare ${parts[0]} with ${parts[1]}`;
  return `Compare ${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

/** The cut the agent is asked at: the same cut the compare request read at (D68), so it can see the laps. */
export function explainCut(selections: { driver: string; lap: number }[], total: number): number | null {
  if (selections.length === 0) return null;
  return compareCutLap(
    selections.map((s) => s.lap),
    total,
  );
}

// ---- the table ----

export interface ComparePanel extends MatrixPanel {
  fallbacks: { label: string; reason: string }[];
  notes: string[];
  cutLap: number;
  backend: string;
  summary: EvidenceSummary;
}

const SECTOR_ROWS: [string, string][] = [
  ["s1", "Sector 1"],
  ["s2", "Sector 2"],
  ["s3", "Sector 3"],
  ["lap", "Lap time"],
];
const TRAP_ROWS: [string, string][] = [
  ["speed_i1", "Speed trap, intermediate 1"],
  ["speed_i2", "Speed trap, intermediate 2"],
  ["speed_fl", "Speed at the finish line"],
  ["speed_st", "Speed trap"],
];

const selLabel = (s: CompareSelection) => `${s.driver} lap ${s.lap}`;

/** The tyre of a selection from the API's compound and tyre-age figures: nothing is worked out, and a figure
 * the API did not send is said to be missing. */
export function selectionTyre(s: CompareSelection): ColumnTyre {
  const compoundRaw = figValue(s.compound ?? undefined);
  const compound = compoundRaw === null ? null : String(compoundRaw);
  const age = s.tyre_age ? formatFigure(s.tyre_age.figure) : null;
  const compoundCell = s.compound ? cellOf("Compound", s.compound) : null;
  const ageCell = s.tyre_age ? cellOf("Tyre age", s.tyre_age) : null;
  const unit = age === "1" ? "lap" : "laps";
  const compoundText = compound ?? "tyre not given";
  const ageText = age === null ? "age not given" : `${age} ${unit} old`;
  return {
    compound,
    text: `${compoundText}, ${ageText}`,
    compoundText,
    ageText,
    compoundCell,
    ageCell,
    cells: [compoundCell, ageCell].filter((c): c is Cell => c !== null),
  };
}
const selLabelTyre = (s: CompareSelection) => `${selLabel(s)} (${selectionTyre(s).text})`;

export function comparePanel(r: CompareResponse): ComparePanel {
  const sels = r.selections;
  const row = (label: string, pick: (s: CompareSelection) => Parameters<typeof cellOf>[1]) => ({
    label,
    cells: sels.map((s): Cell | null => {
      const l = pick(s);
      return l ? cellOf(label, l) : null;
    }),
  });
  const rows = [
    row("Compound", (s) => s.compound),
    row("Tyre age", (s) => s.tyre_age),
    ...SECTOR_ROWS.map(([k, name]) => row(name, (s) => s.sectors?.[k])),
    ...TRAP_ROWS.map(([k, name]) => row(name, (s) => s.speed_traps?.[k])),
    row("Coasting share of the lap", (s) => s.coasting_pct),
  ];
  const zoneNames: string[] = [];
  for (const s of sels) for (const z of s.zones ?? []) if (!zoneNames.includes(z.zone)) zoneNames.push(z.zone);
  for (const name of zoneNames) {
    const of = (s: CompareSelection) => s.zones?.find((z) => z.zone === name);
    rows.push(row(`${name} time`, (s) => of(s)?.time_s));
    rows.push(row(`${name} lowest speed`, (s) => of(s)?.min_speed));
    rows.push(row(`${name} highest speed`, (s) => of(s)?.max_speed));
  }
  return {
    columns: sels.map((s) => ({ key: `${s.driver}:${s.lap}`, label: selLabel(s), tyre: selectionTyre(s) })),
    rows,
    fallbacks: sels
      .filter((s) => !s.trace_usable || !s.trace)
      .map((s) => ({ label: selLabel(s), reason: s.fallback_reason ?? "no trace for this lap: sectors only" })),
    notes: sels.filter((s) => s.zones_note).map((s) => `${selLabel(s)}: ${s.zones_note}`),
    cutLap: r.cut_lap,
    backend: r.backend_name,
    summary: evidenceSummary(r),
  };
}

/** The table shown by default (lap time and the three sector times) and the rest, kept behind "More detail". */
export const SIMPLE_ROWS = ["Lap time", "Sector 1", "Sector 2", "Sector 3"];

/** The group a detail row sits in, for the grouped labels of the matrix (display only). */
export function rowGroup(label: string): string {
  if (label === "Compound" || label === "Tyre age") return "Tyres";
  if (label.startsWith("Coasting")) return "Coasting";
  if (/ (time|lowest speed|highest speed)$/.test(label)) return "Zones";
  return "Speed traps";
}

export function splitComparePanel(panel: ComparePanel): { simple: MatrixPanel; detail: MatrixPanel } {
  const simpleRows = SIMPLE_ROWS.map((l) => panel.rows.find((r) => r.label === l)).filter((r): r is NonNullable<typeof r> => !!r);
  return {
    simple: { columns: panel.columns, rows: simpleRows },
    detail: { columns: panel.columns, rows: panel.rows.filter((r) => !SIMPLE_ROWS.includes(r.label)) },
  };
}

// ---- the traces ----

const DASHES = ["solid", "dash", "dot", "dashdot"] as const;

/** The style of each selection: the driver's colour, and a dash that changes for a second lap of the same driver. */
export function selectionStyles(
  r: CompareResponse,
  colours?: Record<string, string>,
): { color: string; dash: (typeof DASHES)[number]; opacity: number }[] {
  const col = colours ?? driverColours(r.selections.map((s) => s.driver));
  const seen = new Map<string, number>();
  return r.selections.map((s) => {
    const k = seen.get(s.driver) ?? 0;
    seen.set(s.driver, k + 1);
    return { color: col[s.driver] ?? PALETTE.mid, dash: DASHES[k % DASHES.length], opacity: k === 0 ? 1 : 0.6 };
  });
}

/** Sector times of each selection side by side: the one chart shown by default. Values are the API's own.
 * A dot plot, not bars: the sectors differ by tenths of a second, and bars from zero would hide that. The small
 * sideways shift of each lap's dots is only so that dots with nearly equal times do not sit on top of each other. */
export function buildSectorChart(r: CompareResponse, colours?: Record<string, string>): ChartSpec {
  const styles = selectionStyles(r, colours);
  const data: Partial<PlotData>[] = [];
  const tagged: unknown[] = [];
  const n = r.selections.length;
  r.selections.forEach((s, i) => {
    const secs = [s.sectors?.s1, s.sectors?.s2, s.sectors?.s3];
    tagged.push(secs);
    const shift = (i - (n - 1) / 2) * 0.14;
    data.push({
      type: "scatter",
      mode: "markers",
      name: selLabelTyre(s),
      x: [1 + shift, 2 + shift, 3 + shift],
      y: secs.map((l) => (l ? (figValue(l) as number | null) : null)),
      marker: { color: styles[i].color, size: 13, opacity: styles[i].opacity, symbol: i % 2 === 0 ? "circle" : "diamond", line: { color: PALETTE.ink, width: 1 } },
      hovertemplate: `${selLabel(s)}: %{y} s<extra></extra>`,
    } as Partial<PlotData>);
  });
  const layout = plainLayout("Sector", "Sector time (s)");
  layout.xaxis = { ...layout.xaxis, tickmode: "array", tickvals: [1, 2, 3], ticktext: ["Sector 1", "Sector 2", "Sector 3"], range: [0.5, 3.5] };
  return { id: "sectors", title: "Sector times side by side (lower is faster; the axis does not start at zero)", data, layout, lapSource: "x", ...evidenceSummary(tagged) };
}

function lineChart(
  id: ChartSpec["id"],
  title: string,
  r: CompareResponse,
  yKey: string,
  yTitle: string,
  colours?: Record<string, string>,
): ChartSpec {
  const styles = selectionStyles(r, colours);
  const data: Partial<PlotData>[] = [];
  const tagged: unknown[] = [];
  r.selections.forEach((s, i) => {
    const x = s.trace?.distance_m;
    const y = s.trace?.[yKey];
    if (!s.trace_usable || !x || !y) return;
    const st = styles[i];
    tagged.push(x, y);
    data.push({
      type: "scatter",
      mode: "lines",
      name: selLabelTyre(s),
      x: [...x.values] as number[],
      y: [...y.values] as number[],
      line: { color: st.color, dash: st.dash, width: 2.5 },
      hovertemplate: `${selLabel(s)}: %{y} ${y.unit} at %{x:.0f} m<extra></extra>`,
    } as Partial<PlotData>);
  });
  const layout: Partial<Layout> = plainLayout("Distance along the lap (m, inferred)", yTitle);
  return { id, title, data, layout, lapSource: "x", ...evidenceSummary(tagged) };
}

/** Speed and elapsed time against distance for each selection that has a usable trace, and the time in
 * each zone. Every point is a value the API returned; no difference between laps is computed here. */
export function buildCompareCharts(r: CompareResponse, colours?: Record<string, string>): ChartSpec[] {
  const styles = selectionStyles(r, colours);
  const speed = lineChart("speed", "Speed along the lap", r, "speed_kmh", "Speed (km/h)", colours);
  const elapsed = lineChart("elapsed", "Elapsed time along the lap", r, "t_lap_s", "Time since lap start (s)", colours);

  const zoneData: Partial<PlotData>[] = [];
  const zoneFigs: unknown[] = [];
  r.selections.forEach((s, i) => {
    if (!s.trace_usable || !s.zones) return;
    const st = styles[i];
    zoneFigs.push(s.zones.map((z) => z.time_s));
    zoneData.push({
      type: "bar",
      name: selLabelTyre(s),
      x: s.zones.map((z) => z.zone),
      y: s.zones.map((z) => (figValue(z.time_s) as number | null) ?? null),
      marker: { color: st.color, opacity: st.opacity },
      hovertemplate: `${selLabel(s)} in %{x}: %{y} s<extra></extra>`,
    } as Partial<PlotData>);
  });
  const zoneLayout = plainLayout("Zone", "Time in zone (s)");
  zoneLayout.barmode = "group";
  const zones: ChartSpec = {
    id: "zones",
    title: "Time in each zone",
    data: zoneData,
    layout: zoneLayout,
    lapSource: "x",
    ...evidenceSummary(zoneFigs),
  };
  return [speed, elapsed, zones];
}
