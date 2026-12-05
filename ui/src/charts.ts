// Pure functions that turn API payloads into things to draw. No React, no network, no arithmetic on
// race numbers: every value comes from the API with its evidence label (invariant 1), and nothing
// after the knowledge cut is plotted even if a payload carried it (invariant 3, defence in depth).

import type { Layout, PlotData } from "plotly.js";
import { driverColours, stateDriverCodes } from "./palette";
import type {
  Action,
  DecisionAuditResult,
  Evidence,
  Figure,
  MaybeLabelled,
  Mode,
  RaceEntry,
  RaceState,
  VerdictCode,
  AnteJudgement,
  WhatIfResult,
} from "./types";

// ---- palette: greys and one accent on the near-black page (D78); no team colours, no logos, no F1 branding (invariant 12) ----
// The names keep their old roles (ink = text, light = hairlines, paper = plot area); the values are the dark theme's.

export const PALETTE = {
  ink: "#f4f4f4",
  dark: "#c6c6c6",
  mid: "#8a8f98",
  grey: "#6c727c",
  light: "rgba(255,255,255,0.14)",
  paper: "#05070c",
  accent: "#5fe3d4",
  /** The knowledge-cut marker on lap-axis charts (raspberry: time). */
  cut: "#e0405f",
  /** The model's own line (satin green): the what-if alternative. */
  model: "#5fc795",
  /** A measured emphasis line (periwinkle). */
  measured: "#93a6ff",
} as const;

/** The standard tyre-compound colours (a compound is not a team: invariant 12 allows them). Soft red,
 * medium yellow, hard white; intermediate green and wet blue never occur in a dry race and are defined
 * only so that no compound is ever drawn in an arbitrary colour. */
export const COMPOUND_COLOUR: Record<string, string> = {
  SOFT: "#e03131",
  MEDIUM: "#fcc419",
  HARD: "#ffffff",
  INTERMEDIATE: "#40c057",
  WET: "#4dabf7",
};
/** Every compound-coloured mark is drawn over or with this dark outline, so white shows on a light page and on a dark one. */
export const COMPOUND_OUTLINE = "#23272b";
export const COMPOUND_ORDER = ["SOFT", "MEDIUM", "HARD"];

function compoundNames(names: Iterable<string>): string[] {
  return [...names].sort((a, b) => {
    const ia = COMPOUND_ORDER.indexOf(a);
    const ib = COMPOUND_ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
}

export const EVIDENCE_ORDER: Evidence[] = ["MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED"];

// ---- figures ----

export type Datum = number | string | null;

/** The value of a `{label, figure}` pair, or null when the API sent none. */
export function figValue(l: MaybeLabelled | undefined): number | string | null {
  return l ? l.figure.value : null;
}

export function numValue(l: MaybeLabelled | undefined): number | null {
  const v = figValue(l);
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** Whether a lap is inside the knowledge cut. The one place that decides it for every chart. */
export function visibleLap(lap: number, cut: number): boolean {
  return lap <= cut;
}

const INTEGER_UNITS = new Set(["place", "lap", "laps", "stops", "stint"]);
const SUFFIX: Record<string, string> = { s: " s", points: " points", m: " m", degC: " °C", "%": " %", mbar: " mbar", "m/s": " m/s", deg: "°" };
const DECIMALS: Record<string, number> = { points: 2, probability: 3, s: 3 };

/** Display rounding only; the value is the API's. */
export function formatFigure(f: Figure | null | undefined): string {
  if (!f) return "n/a";
  const v = f.value;
  if (typeof v !== "number") return String(v);
  if (!Number.isFinite(v)) return "n/a";
  const text = INTEGER_UNITS.has(f.unit)
    ? String(Math.round(v))
    : String(Number(v.toFixed(DECIMALS[f.unit] ?? 3)));
  return text + (SUFFIX[f.unit] ?? "");
}

// ---- evidence summary (what the footer shows) ----

export interface EvidenceSummary {
  evidence: Evidence[];
  modes: Mode[];
  caveats: string[];
}

/** The evidence labels, modes and distinct caveats found anywhere in `payload`. */
export function evidenceSummary(payload: unknown): EvidenceSummary {
  const evidence = new Set<string>();
  const modes = new Set<string>();
  const caveats: string[] = [];
  const seen = new Set<string>();
  const addCaveat = (c: unknown) => {
    if (typeof c === "string" && c.length > 0 && !seen.has(c)) {
      seen.add(c);
      caveats.push(c);
    }
  };
  const walk = (o: unknown): void => {
    if (Array.isArray(o)) {
      o.forEach(walk);
    } else if (o && typeof o === "object") {
      const rec = o as Record<string, unknown>;
      if (typeof rec.evidence === "string") {
        evidence.add(rec.evidence);
        if (typeof rec.mode === "string") modes.add(rec.mode);
      }
      addCaveat(rec.caveat);
      if (Array.isArray(rec.caveats)) rec.caveats.forEach(addCaveat);
      for (const v of Object.values(rec)) walk(v);
    }
  };
  walk(payload);
  return {
    evidence: EVIDENCE_ORDER.filter((e) => evidence.has(e)),
    modes: (["ex_ante", "ex_post"] as Mode[]).filter((m) => modes.has(m)),
    caveats,
  };
}

// ---- charts ----

export type ChartId =
  | "gap"
  | "stints"
  | "pace"
  | "speed"
  | "elapsed"
  | "zones"
  | "sectors"
  | "whatif-gap"
  | "whatif-position";

export interface ChartSpec {
  id: ChartId;
  title: string;
  data: Partial<PlotData>[];
  layout: Partial<Layout>;
  /** Where the laps a chart plots are found: `x` (a lap axis) or `customdata` (x is tyre age). */
  lapSource: "x" | "customdata";
  evidence: Evidence[];
  modes: Mode[];
  caveats: string[];
}

function totalLaps(state: RaceState): number {
  return numValue(state.race_laps) ?? 0;
}

/** Driver codes in the timing tower's order (the API's), then any other driver seen. */
function driverOrder(state: RaceState, extra: string[]): string[] {
  const out: string[] = [];
  for (const r of state.timing_tower.rows) if (!out.includes(r.driver)) out.push(r.driver);
  for (const d of extra) if (!out.includes(d)) out.push(d);
  return out;
}

const CHART_FONT = '"Share Tech Mono", ui-monospace, Menlo, Consolas, monospace';

const AXIS_STYLE = {
  gridcolor: "rgba(255,255,255,0.07)",
  zeroline: false,
  linecolor: PALETTE.light,
  ticks: "outside",
  ticklen: 3,
  tickcolor: PALETTE.light,
  tickfont: { size: 11, color: PALETTE.mid },
} as const;

/** The one base layout every chart starts from (race charts, map, compare, what-if): same font, page-matching
 * transparent paper, one plot colour, grid, axis lines, legend place and hover label. Builders add only data-specific parts. */
export function chartBase(): Partial<Layout> {
  return {
    autosize: true,
    margin: { l: 56, r: 12, t: 8, b: 44 },
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: PALETTE.paper,
    font: { family: CHART_FONT, size: 11, color: PALETTE.dark },
    xaxis: { ...AXIS_STYLE, title: { text: "" } },
    yaxis: { ...AXIS_STYLE, title: { text: "" } },
    legend: { orientation: "h", y: -0.25, font: { size: 11, color: PALETTE.ink } },
    hoverlabel: { bgcolor: "#0b1015", bordercolor: PALETTE.grey, font: { family: CHART_FONT, size: 11, color: PALETTE.ink } },
  };
}

function baseLayout(state: RaceState, yTitle: string): Partial<Layout> {
  const cut = state.cut_lap;
  const total = totalLaps(state);
  const b = chartBase();
  const layout: Partial<Layout> = {
    ...b,
    xaxis: { ...b.xaxis, title: { text: "Lap" }, range: [1, total] },
    yaxis: { ...b.yaxis, title: { text: yTitle } },
    shapes: [],
    annotations: [],
  };
  if (cut < total) {
    // the laps after the cut: greyed and empty
    layout.shapes = [
      {
        type: "rect",
        xref: "x",
        yref: "paper",
        x0: cut,
        x1: total,
        y0: 0,
        y1: 1,
        fillcolor: PALETTE.light,
        opacity: 0.5,
        line: { width: 0 },
        layer: "below",
      },
      { type: "line", xref: "x", yref: "paper", x0: cut, x1: cut, y0: 0, y1: 1, line: { color: PALETTE.cut, width: 1.5 } },
    ];
    layout.annotations = [
      {
        xref: "x",
        yref: "paper",
        x: (cut + total) / 2,
        y: 0.5,
        text: cut < 1 ? "race not started" : "after the cut: not known",
        showarrow: false,
        font: { color: PALETTE.mid, size: 12 },
      },
    ];
  }
  return layout;
}

/** A plain two-axis layout for the charts that are not against the race's laps (compare, what-if). */
export function plainLayout(xTitle: string, yTitle: string): Partial<Layout> {
  const b = chartBase();
  return { ...b, xaxis: { ...b.xaxis, title: { text: xTitle } }, yaxis: { ...b.yaxis, title: { text: yTitle } } };
}

/** Neutral line styles for up to four series: told apart by shade and dash, never by team colour. */
export const SERIES_STYLE: { color: string; dash: "solid" | "dash" | "dot" | "dashdot" }[] = [
  { color: PALETTE.accent, dash: "solid" },
  { color: PALETTE.ink, dash: "dash" },
  { color: PALETTE.mid, dash: "dot" },
  { color: PALETTE.grey, dash: "dashdot" },
];

/** While a lap animates, the line's last point (lap N) is drawn partway from its lap N-1 point: a straight
 * display line between two adjacent API points, never past lap N. With no lap N-1 reading to grow from (or
 * no lap N reading), the point waits until the lap is done. The x and y of every other point are the API's. */
export function growGapTip(
  s: { x: number[]; y: (number | null)[] },
  cut: number,
  frac: number | null,
): { x: number[]; y: (number | null)[]; tip: number | null } {
  if (frac === null || frac >= 1) return { ...s, tip: null };
  const f = Math.max(0, frac);
  const n = s.x.indexOf(cut);
  if (n < 0 || s.y[n] === null) return { ...s, tip: null };
  const p = n - 1;
  if (p < 0 || s.x[p] !== cut - 1 || s.y[p] === null) {
    return { x: s.x.slice(0, n), y: s.y.slice(0, n), tip: null }; // waits for the lap to finish
  }
  const x = s.x.slice(0, n + 1);
  const y = s.y.slice(0, n + 1);
  x[n] = s.x[p] + f * (s.x[n] - s.x[p]);
  y[n] = (s.y[p] as number) + f * ((s.y[n] as number) - (s.y[p] as number));
  return { x, y, tip: p };
}

// ---- track status and weather (the race state's `track_status` and `weather`, drawn as the API sent them) ----

/** Track-status codes as the timing feed names them. Labels only: no number is computed here. */
const STATUS_NAME: Record<string, string> = {
  "1": "GREEN",
  "2": "YELLOW",
  "4": "SC",
  "5": "RED FLAG",
  "6": "VSC",
  "7": "VSC ENDING",
};
/** Most severe first: a code string such as "16" (yellow and VSC seen together) shows as its most severe part. */
const STATUS_PRIORITY = ["5", "4", "6", "7", "2", "1", "3"];

/** Neutral band fills (invariant 12: no team colours). */
export const BAND_FILL: Record<StatusBandKind, string> = {
  SC: "rgba(138,143,152,0.30)",
  VSC: "rgba(108,114,124,0.24)",
  RED: "rgba(244,244,244,0.20)",
};

export type StatusBandKind = "SC" | "VSC" | "RED";

/** The status code the API sent at the cut (the leader's lap at the cut), or null when it sent none. */
export function statusCode(state: RaceState): string | null {
  const v = state.track_status?.code?.figure?.value;
  if (v === undefined || v === null || v === "") return null;
  return String(v);
}

/** A shaded band over the laps under SC, VSC or red flag. The API sends one status for the cut lap only, so a band
 * can cover only that lap: it spans the interval (cut-1, cut] and never reaches past the cut (invariant 3).
 * Empty when there is no cut, no code, or only green or yellow. */
export function statusBands(state: RaceState): { x0: number; x1: number; kind: StatusBandKind; meaning: string }[] {
  const cut = state.cut_lap;
  if (cut < 1) return [];
  const kindOf = (code: string | null): StatusBandKind | null => {
    if (code === null) return null;
    if (code.includes("5")) return "RED";
    if (code.includes("4")) return "SC";
    if (code.includes("6") || code.includes("7")) return "VSC";
    return null;
  };
  const nameOf = (k: StatusBandKind) => STATUS_NAME[k === "RED" ? "5" : k === "SC" ? "4" : "6"];
  const history = state.track_status?.history;
  if (history) {
    const bands: { x0: number; x1: number; kind: StatusBandKind; meaning: string }[] = [];
    const laps = history.filter((h) => h.lap >= 1 && h.lap <= cut).sort((a, b) => a.lap - b.lap);
    for (const h of laps) {
      const kind = kindOf(h.code);
      if (kind === null) continue;
      const last = bands[bands.length - 1];
      if (last && last.kind === kind && last.x1 === h.lap - 1) last.x1 = h.lap;
      else bands.push({ x0: h.lap - 1, x1: h.lap, kind, meaning: h.meaning.join("; ") || nameOf(kind) });
    }
    return bands;
  }
  const kind = kindOf(statusCode(state));
  if (kind === null) return [];
  const meaning = (state.track_status.meaning ?? []).join("; ") || nameOf(kind);
  return [{ x0: cut - 1, x1: cut, kind, meaning }];
}

/** The compact status chip for the race header: the most severe status at the cut, its meaning as the title, and
 * the evidence of the value it came from. Null evidence when the API sent no code (shown as "—"). */
export function statusChip(state: RaceState): { text: string; title: string; evidence: Evidence | undefined } | null {
  const code = statusCode(state);
  if (code === null) {
    return { text: "—", title: state.track_status?.note ?? "no track status at the cut", evidence: undefined };
  }
  const first = STATUS_PRIORITY.find((c) => code.includes(c));
  const text = first === undefined ? code : (STATUS_NAME[first] ?? `CODE ${first}`);
  const title = (state.track_status.meaning ?? []).join("; ") || text;
  return { text, title, evidence: state.track_status.code?.figure.evidence };
}

export interface WeatherPart {
  label: string;
  text: string;
  evidence: Evidence | undefined;
  mode: Mode | undefined;
}

const WEATHER_PARTS: [key: string, label: string][] = [
  ["air_temp_c", "Air"],
  ["track_temp_c", "Track"],
];

function unitText(unit: string): string {
  return unit === "degC" ? "°C" : unit;
}

/** Air and track temperature at the cut, as sent. A missing value is "—" with no evidence tag. */
export function weatherLine(state: RaceState): WeatherPart[] {
  return WEATHER_PARTS.map(([key, label]) => {
    const l = state.weather?.[key] as MaybeLabelled | undefined;
    const f = l?.figure;
    if (!f || f.value === null || f.value === undefined) {
      return { label, text: "—", evidence: undefined, mode: undefined };
    }
    return { label, text: `${f.value} ${unitText(f.unit)}`, evidence: f.evidence, mode: f.mode };
  });
}

/** The weather as one line of text, e.g. "Air 24.1 °C · Track 38.0 °C". */
export function weatherText(state: RaceState): string {
  return weatherLine(state)
    .map((p) => `${p.label} ${p.text}`)
    .join(" · ");
}

function buildGapChart(state: RaceState, pinned: string | null, frac: number | null = null): ChartSpec {
  const cut = state.cut_lap;
  const colours = driverColours(stateDriverCodes(state));
  const series = new Map<string, { x: number[]; y: (number | null)[] }>();
  for (const p of state.gap_trace) {
    if (!visibleLap(p.lap, cut) || p.lap < 1) continue;
    for (const g of p.gaps) {
      const s = series.get(g.driver) ?? { x: [], y: [] };
      s.x.push(p.lap);
      s.y.push(numValue(g.gap_to_leader)); // a missing gap stays a gap in the line
      series.set(g.driver, s);
    }
  }
  const order = driverOrder(state, [...series.keys()]).filter((d) => series.has(d));
  const rank = (d: string) => (d === pinned ? 1 : 0); // the pinned car is drawn last, on top
  const data: Partial<PlotData>[] = [...order]
    .sort((a, b) => rank(a) - rank(b))
    .map((d) => {
      const full = series.get(d)!;
      const grown = growGapTip(full, cut, frac);
      const s = grown;
      const isPinned = d === pinned;
      const colour = colours[d] ?? PALETTE.grey;
      // the driver's code at the line's last point, so a line can be told without hovering
      const text = s.x.map((_, i) => (i === s.x.length - 1 ? d : ""));
      // While a lap animates the tip is a display point: its tooltip reads the API's lap N-1 value, not a made-up one.
      const animating = frac !== null && frac < 1;
      const hovertext = s.x.map((_, i) => {
        const j = i === s.x.length - 1 && grown.tip !== null ? grown.tip : i; // the arrays are prefixes of the API's
        const v = full.y[j];
        return v === null || v === undefined ? "" : `${d} lap ${full.x[j]}: ${v.toFixed(3)} s`;
      });
      return {
        type: "scatter",
        mode: s.x.length === 1 ? "text+lines+markers" : "text+lines", // a lone point (lap 1) must still show
        marker: { size: 4, color: colour },
        name: d,
        x: s.x,
        y: s.y,
        text,
        textposition: "middle right",
        textfont: { size: isPinned ? 12 : 9, color: colour },
        cliponaxis: false,
        connectgaps: false,
        opacity: pinned === null || isPinned ? 1 : 0.8,
        line: { color: colour, width: isPinned ? 3.5 : 1.4 },
        ...(animating
          ? { hovertext, hovertemplate: "%{hovertext}<extra></extra>" }
          : { hovertemplate: `${d} lap %{x}: %{y:.3f} s<extra></extra>` }),
      } as Partial<PlotData>;
    });
  const layout = baseLayout(state, "Gap to leader (s), leader at the top");
  layout.margin = { l: 56, r: 40, t: 22, b: 40 };
  layout.showlegend = false; // one labelled line per car
  // the leader's 0 s is the top of the chart (the axis pads it so its line is not on the edge); a car falling behind hangs lower
  layout.yaxis = { ...layout.yaxis, autorange: "reversed" };
  layout.annotations = [
    ...(layout.annotations ?? []),
    { xref: "paper", yref: "y", x: 0, y: 0, xanchor: "left", yanchor: "bottom", text: "leader (0 s)", showarrow: false, font: { size: 10, color: PALETTE.mid } },
  ];
  // neutralisation bands, only at or before the cut (statusBands never returns a lap after it)
  for (const b of statusBands(state)) {
    layout.shapes = [
      ...(layout.shapes ?? []),
      { type: "rect", xref: "x", yref: "paper", x0: b.x0, x1: b.x1, y0: 0, y1: 1, fillcolor: BAND_FILL[b.kind], line: { width: 0 }, layer: "below" },
    ];
    layout.annotations = [
      ...(layout.annotations ?? []),
      {
        xref: "x",
        yref: "paper",
        x: b.x1,
        y: 1,
        xanchor: "right",
        yanchor: "top",
        text: b.kind,
        hovertext: `${b.kind} at lap ${b.x1}: ${b.meaning}`,
        showarrow: false,
        font: { size: 10, color: PALETTE.ink },
      },
    ];
  }
  return {
    id: "gap",
    title: "Gap to leader, lap by lap (leader on top)",
    data,
    layout,
    lapSource: "x",
    ...evidenceSummary(state.gap_trace),
  };
}

function buildStintChart(state: RaceState): ChartSpec {
  const cut = state.cut_lap;
  const byCompound = new Map<string, { x: (number | null)[]; y: (string | null)[] }>();
  const all: { x: (number | null)[]; y: (string | null)[] } = { x: [], y: [] };
  for (const d of state.stints) {
    for (const s of d.stints) {
      const first = numValue(s.first_lap);
      const lastRaw = numValue(s.last_lap_at_cut);
      if (first === null || lastRaw === null || !visibleLap(first, cut) || first < 1) continue;
      const last = Math.min(lastRaw, cut); // never past the cut, whatever the payload said
      const compound = String(figValue(s.compound) ?? "UNKNOWN");
      const t = byCompound.get(compound) ?? { x: [], y: [] };
      t.x.push(first, last, null);
      t.y.push(d.driver, d.driver, null);
      byCompound.set(compound, t);
      all.x.push(first, last, null);
      all.y.push(d.driver, d.driver, null);
    }
  }
  const names = compoundNames(byCompound.keys());
  // a dark layer under every bar (square end caps included) is the outline: it keeps a white bar visible
  const outline = {
    type: "scatter",
    mode: "lines+markers",
    name: "outline",
    showlegend: false,
    x: all.x,
    y: all.y,
    connectgaps: false,
    line: { color: COMPOUND_OUTLINE, width: 12 },
    marker: { symbol: "square", size: 12, color: COMPOUND_OUTLINE },
    hoverinfo: "skip",
  } as Partial<PlotData>;
  const bars: Partial<PlotData>[] = names.map((c) => ({
    type: "scatter",
    mode: "lines+markers",
    name: c,
    x: byCompound.get(c)!.x,
    y: byCompound.get(c)!.y,
    connectgaps: false,
    line: { color: COMPOUND_COLOUR[c] ?? PALETTE.mid, width: 10 },
    marker: { symbol: "square", size: 10, color: COMPOUND_COLOUR[c] ?? PALETTE.mid, line: { color: COMPOUND_OUTLINE, width: 1 } }, // the border also outlines the legend key
    hovertemplate: `${c}: lap %{x}<extra></extra>`,
  })) as Partial<PlotData>[];
  const layout = baseLayout(state, "");
  layout.xaxis = { ...layout.xaxis, range: [0, totalLaps(state)] };
  layout.yaxis = {
    ...layout.yaxis,
    type: "category",
    categoryorder: "array",
    categoryarray: driverOrder(state, state.stints.map((d) => d.driver)).reverse(),
    dtick: 1, // every car is named, not every other one
  };
  return {
    id: "stints",
    title: "Stints and compounds",
    data: [outline, ...bars],
    layout,
    lapSource: "x",
    ...evidenceSummary(state.stints),
  };
}

const capitalised = (c: string) => c.charAt(0) + c.slice(1).toLowerCase();

/** Lap time against tyre age as small multiples: one panel per compound present, the same lap-time axis in
 * every panel, one line per stint. Points are filled with the compound's colour; the selected car's stints are
 * thick and in its own colour, labelled at their last point. Plain 2D on purpose (see ui/CHARTS_NOTES.md). */
function buildPaceChart(state: RaceState, pinned: string | null): ChartSpec {
  const cut = state.cut_lap;
  const colours = driverColours(stateDriverCodes(state));
  type Pts = { x: (number | null)[]; y: (number | null)[]; laps: (number | null)[]; who: string[] };
  const empty = (): Pts => ({ x: [], y: [], laps: [], who: [] });
  const others = new Map<string, Pts>();
  const pins = new Map<string, Pts>();
  for (const d of state.pace_by_tyre_age) {
    for (const s of d.stints) {
      const compound = String(figValue(s.compound) ?? "UNKNOWN");
      const target = d.driver === pinned ? pins : others;
      const stint = empty();
      for (const pt of s.points) {
        const lap = numValue(pt.lap);
        const age = numValue(pt.tyre_age);
        const time = numValue(pt.lap_time);
        if (lap === null || age === null || time === null || !visibleLap(lap, cut) || lap < 1) continue;
        stint.x.push(age);
        stint.y.push(time);
        stint.laps.push(lap);
        stint.who.push(d.driver);
      }
      if (stint.x.length === 0) continue;
      // a break after each stint, so the line stops where the stint does
      stint.x.push(null);
      stint.y.push(null);
      stint.laps.push(null);
      stint.who.push("");
      const bucket = target.get(compound) ?? empty();
      bucket.x.push(...stint.x);
      bucket.y.push(...stint.y);
      bucket.laps.push(...stint.laps);
      bucket.who.push(...stint.who);
      target.set(compound, bucket);
    }
  }
  const names = compoundNames(new Set([...others.keys(), ...pins.keys()]));
  const n = Math.max(1, names.length);
  const gap = 0.05;
  const width = (1 - gap * (n - 1)) / n;
  const axisOf = (i: number) => (i === 0 ? "" : String(i + 1));
  const data: Partial<PlotData>[] = [];
  const hover = "%{text} lap %{customdata}: %{y:.3f} s at tyre age %{x}<extra></extra>";
  names.forEach((c, i) => {
    const fill = COMPOUND_COLOUR[c] ?? PALETTE.mid;
    const o = others.get(c);
    if (o) {
      data.push({
        type: "scatter",
        mode: "lines+markers",
        name: c,
        showlegend: false,
        xaxis: `x${axisOf(i)}`,
        yaxis: `y${axisOf(i)}`,
        x: o.x,
        y: o.y,
        customdata: o.laps,
        text: o.who,
        connectgaps: false,
        line: { color: PALETTE.grey, width: 1 },
        marker: { color: fill, size: 5, opacity: 0.85, line: { color: COMPOUND_OUTLINE, width: 0.6 } },
        hovertemplate: hover,
      } as Partial<PlotData>);
    }
  });
  names.forEach((c, i) => {
    const p = pins.get(c);
    if (!p) return;
    const last = p.x.map((_, k) => p.x[k] !== null && p.x[k + 1] === null);
    data.push({
      type: "scatter",
      mode: "text+lines+markers",
      name: `${pinned}`,
      showlegend: false,
      xaxis: `x${axisOf(i)}`,
      yaxis: `y${axisOf(i)}`,
      x: p.x,
      y: p.y,
      customdata: p.laps,
      text: p.who.map((w, k) => (last[k] ? w : "")),
      textposition: "top center",
      textfont: { size: 11, color: colours[pinned ?? ""] ?? PALETTE.ink },
      cliponaxis: false,
      connectgaps: false,
      line: { color: colours[pinned ?? ""] ?? PALETTE.ink, width: 3 },
      marker: { color: COMPOUND_COLOUR[c] ?? PALETTE.mid, size: 8, line: { color: COMPOUND_OUTLINE, width: 1.5 } },
      hovertemplate: hover,
    } as Partial<PlotData>);
  });
  const layout = baseLayout(state, "Lap time (s)");
  layout.shapes = [];
  layout.showlegend = false;
  layout.margin = { l: 56, r: 12, t: 26, b: 44 };
  const lay = layout as Record<string, unknown>;
  for (let i = 0; i < n; i++) {
    const domain = [i * (width + gap), i * (width + gap) + width];
    lay[`xaxis${axisOf(i)}`] = {
      ...layout.xaxis,
      title: { text: "Tyre age (laps)" },
      domain,
      anchor: `y${axisOf(i)}`,
    };
    lay[`yaxis${axisOf(i)}`] =
      i === 0
        ? { ...layout.yaxis, title: { text: "Lap time (s)" }, anchor: "x" }
        : { ...layout.yaxis, matches: "y", anchor: `x${axisOf(i)}`, showticklabels: false };
  }
  layout.annotations = names.map((c, i) => ({
    xref: "paper",
    yref: "paper",
    x: i * (width + gap) + width / 2,
    y: 1.02,
    xanchor: "center",
    yanchor: "bottom",
    text: capitalised(c),
    showarrow: false,
    font: { size: 12, color: PALETTE.ink },
  }));
  return {
    id: "pace",
    title: "Pace against tyre age, one panel per compound",
    data,
    layout,
    lapSource: "customdata",
    ...evidenceSummary(state.pace_by_tyre_age),
  };
}

/** The lap-bearing charts of a race state: gap at the cut, gap by lap, stints, pace. Laps after the cut are never plotted. */
export function buildCharts(state: RaceState, pinned: string | null = null, frac: number | null = null): ChartSpec[] {
  return [buildGapChart(state, pinned, frac), buildStintChart(state), buildPaceChart(state, pinned)];
}

/** The latest lap actually plotted in a chart (0 when it plots nothing). Reads the plotted arrays. */
export function maxLapPlotted(fig: ChartSpec): number {
  let max = 0;
  for (const t of fig.data) {
    const laps = (fig.lapSource === "x" ? t.x : t.customdata) as Datum[] | undefined;
    const ys = t.y as Datum[] | undefined;
    if (!laps || !ys) continue;
    laps.forEach((lap, i) => {
      if (typeof lap === "number" && ys[i] !== null && ys[i] !== undefined && lap > max) max = lap;
    });
  }
  return max;
}

// ---- track map ----

export interface MapCar {
  driver: string;
  x: number;
  y: number;
}
export interface TrackMap {
  outline: [number, number][];
  /** The two end points of a straight segment that joins the outline's last sample back to its first,
   * or null when the ends are already adjacent. Drawing only: no sample is added or moved. */
  closing: [[number, number], [number, number]] | null;
  cars: MapCar[];
  message: string | null;
  caveat: string | null;
}

export const NOT_STARTED = "race not started";

/** The outline is one lap's position samples, so its last sample is usually a little short of its first.
 * When the ends are further apart than this many typical steps between samples, they are joined by one
 * straight segment for display. */
export const CLOSE_AFTER_STEPS = 2.5;

export function closingSegment(outline: [number, number][]): [[number, number], [number, number]] | null {
  if (outline.length < 3) return null;
  const steps: number[] = [];
  for (let i = 1; i < outline.length; i++) {
    const d = Math.hypot(outline[i][0] - outline[i - 1][0], outline[i][1] - outline[i - 1][1]);
    if (d > 0) steps.push(d); // a repeated sample is no step
  }
  if (steps.length === 0) return null;
  steps.sort((a, b) => a - b);
  const typical = steps[Math.floor(steps.length / 2)];
  const first = outline[0];
  const last = outline[outline.length - 1];
  const apart = Math.hypot(first[0] - last[0], first[1] - last[1]);
  return apart > CLOSE_AFTER_STEPS * typical ? [last, first] : null;
}

export function trackMap(state: RaceState): TrackMap {
  const block = state.track_outline;
  if (state.cut_lap < 1) {
    return { outline: [], closing: null, cars: [], message: block?.message ?? NOT_STARTED, caveat: null };
  }
  const outline = (block.outline.values ?? []).filter((p) => p.length >= 2).map((p) => [p[0], p[1]] as [number, number]);
  const cars: MapCar[] = [];
  for (const c of block.cars ?? []) {
    const x = numValue(c.x_m);
    const y = numValue(c.y_m);
    if (x !== null && y !== null) cars.push({ driver: c.driver, x, y });
  }
  return { outline, closing: closingSegment(outline), cars, message: block.message, caveat: block.outline.caveat };
}

/** The fixed axis ranges of a race's map, in the map's own metres. */
export interface MapRange {
  x: [number, number];
  y: [number, number];
}

const RANGE_PAD = 0.06;

/** The range that holds the outline and the cars, with a margin. Given the range already in use it returns
 * that very object while everything still fits, and otherwise only grows it: the axes never move between
 * laps. Null when there is nothing to hold (cut 0). Display only; no number is shown from it. */
export function mapRange(prev: MapRange | null, outline: [number, number][], cars: { x: number; y: number }[]): MapRange | null {
  const pts: [number, number][] = [...outline, ...cars.map((c) => [c.x, c.y] as [number, number])];
  if (pts.length === 0) return prev;
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const lo = [Math.min(...xs), Math.min(...ys)];
  const hi = [Math.max(...xs), Math.max(...ys)];
  if (prev && lo[0] >= prev.x[0] && hi[0] <= prev.x[1] && lo[1] >= prev.y[0] && hi[1] <= prev.y[1]) return prev;
  const padX = (hi[0] - lo[0]) * RANGE_PAD || 1;
  const padY = (hi[1] - lo[1]) * RANGE_PAD || 1;
  const next: MapRange = { x: [lo[0] - padX, hi[0] + padX], y: [lo[1] - padY, hi[1] + padY] };
  if (!prev) return next;
  return {
    x: [Math.min(prev.x[0], next.x[0]), Math.max(prev.x[1], next.x[1])],
    y: [Math.min(prev.y[0], next.y[0]), Math.max(prev.y[1], next.y[1])],
  };
}

export interface MapFigure {
  data: Partial<PlotData>[];
  layout: Partial<Layout>;
}

/** Plotly spec for the map: equal axis scale, an outline line, each car's trail (when given), dots in each driver's colour with their three-letter codes. */
export function buildMapFigure(
  map: TrackMap,
  pinned: string | null,
  colours: Record<string, string> = {},
  trails: Partial<PlotData>[] = [],
  range: MapRange | null = null,
): MapFigure {
  const colourOf = (d: string) => colours[d] ?? PALETTE.dark;
  const data: Partial<PlotData>[] = [
    {
      type: "scatter",
      mode: "lines",
      name: "outline",
      x: map.outline.map((p) => p[0]),
      y: map.outline.map((p) => p[1]),
      line: { color: PALETTE.grey, width: 6 },
      hoverinfo: "skip",
    },
    {
      type: "scatter",
      mode: "lines",
      name: "closing segment",
      x: map.closing ? map.closing.map((p) => p[0]) : [],
      y: map.closing ? map.closing.map((p) => p[1]) : [],
      line: { color: PALETTE.grey, width: 6, dash: "dot" },
      hoverinfo: "skip",
    },
    ...trails, // the cars' measured samples (src/trail.ts), under the dots
    {
      type: "scatter",
      mode: "markers+text",
      name: "cars",
      x: map.cars.map((c) => c.x),
      y: map.cars.map((c) => c.y),
      text: map.cars.map((c) => c.driver),
      textposition: "top center",
      textfont: { size: 10, color: map.cars.map((c) => colourOf(c.driver)) },
      marker: {
        size: map.cars.map((c) => (c.driver === pinned ? 14 : 9)),
        color: map.cars.map((c) => colourOf(c.driver)),
        line: { color: map.cars.map((c) => (c.driver === pinned ? PALETTE.ink : "#030507")), width: map.cars.map((c) => (c.driver === pinned ? 2.5 : 1)) },
      },
      hovertemplate: "%{text}<extra></extra>",
    },
  ] as Partial<PlotData>[];
  const layout: Partial<Layout> = {
    ...chartBase(),
    margin: { l: 8, r: 8, t: 8, b: 8 },
    showlegend: false,
    uirevision: "map", // one revision for every lap: Plotly keeps the view and only swaps the data
    xaxis: range
      ? { visible: false, constrain: "domain", autorange: false, range: [...range.x] }
      : { visible: false, constrain: "domain" },
    yaxis: range
      ? { visible: false, scaleanchor: "x", scaleratio: 1, autorange: false, range: [...range.y] }
      : { visible: false, scaleanchor: "x", scaleratio: 1 },
    annotations: map.message
      ? [{ xref: "paper", yref: "paper", x: 0.5, y: 0.5, text: map.message, showarrow: false, font: { size: 16, color: PALETTE.mid } }]
      : [],
  };
  return { data, layout };
}

// ---- timing tower ----

export interface Cell {
  key: string;
  label: string;
  text: string;
  unit?: string;
  evidence?: Evidence;
  mode?: Mode;
  caveat?: string | null;
  source?: string;
}

export interface TowerRowView {
  driver: string;
  kind: "timed" | "not_yet_timed" | "quali";
  status: string;
  cells: Cell[];
  /** Set for a car that is on the road but has no timed lap yet. */
  text?: string;
}

export interface Column {
  key: string;
  header: string;
  /** One plain sentence for the header tooltip. */
  help: string;
}

export const RACE_COLUMNS: Column[] = [
  { key: "order", header: "Pos", help: "Running order at the cut: laps completed first, then the time the last lap ended. The ordering rule is assumed." },
  { key: "gap_to_leader", header: "Gap", help: "Time behind the leader at the end of the car's last lap, in seconds." },
  { key: "last_lap_time", header: "Last lap", help: "Time of the car's most recent completed lap." },
  { key: "compound", header: "Tyre", help: "The tyre compound the car was on at its last lap: soft, medium or hard." },
  { key: "tyre_age", header: "Age", help: "Laps run on this set of tyres. Where the timing feed has a gap it is filled in from the stint." },
  { key: "pit_stops", header: "Stops", help: "Pit stops made so far, counted from the laps seen up to the cut." },
];
export const QUALI_COLUMNS: Column[] = [
  { key: "order", header: "Pos", help: "Ranked by best qualifying lap. This is not the starting grid: penalties are not in the data." },
  { key: "best_lap_time", header: "Best quali lap", help: "The car's fastest timed qualifying lap." },
];

export function cellOf(key: string, l: MaybeLabelled | undefined): Cell {
  if (!l) return { key, label: key, text: "n/a" };
  const f = l.figure;
  return {
    key,
    label: l.label,
    text: formatFigure(f),
    unit: f.unit,
    evidence: f.evidence,
    mode: f.mode,
    caveat: f.caveat,
    source: f.source,
  };
}

export function notYetTimedRows(state: RaceState): { driver: string; text: string }[] {
  return state.not_yet_timed.map((driver) => ({ driver, text: `on lap ${state.cut_lap}` }));
}

/** The tower as rows of labelled cells. At cut 0 it is the qualifying classification, as the API
 * labels it; at cut 1 the cars with no timed lap yet follow the leader as "on lap 1". */
export function towerRows(state: RaceState): TowerRowView[] {
  const quali = state.timing_tower.kind === "qualifying_classification" || state.cut_lap === 0;
  const columns = quali ? QUALI_COLUMNS : RACE_COLUMNS;
  const rows: TowerRowView[] = state.timing_tower.rows.map((r) => ({
    driver: r.driver,
    kind: quali ? "quali" : "timed",
    status: r.status ?? "",
    cells: columns.map((c) => cellOf(c.key, (r as unknown as Record<string, MaybeLabelled>)[c.key])),
  }));
  if (!quali) {
    for (const n of notYetTimedRows(state)) {
      rows.push({ driver: n.driver, kind: "not_yet_timed", status: "running", cells: [], text: n.text });
    }
  }
  return rows;
}

// ---- race picker ----

export interface RacePick {
  raceId: string;
  season: number;
  name: string;
  openable: boolean;
  code: RaceEntry["refusal_code"];
  reason: string | null;
  note: string | null;
}

/** Refused races stay in the list with their refusal code and are not openable. */
export function racePicker(races: RaceEntry[]): RacePick[] {
  return races.map((r) => ({
    raceId: r.race_id,
    season: r.season,
    name: r.name,
    openable: r.openable && r.eligibility === "ok",
    code: r.refusal_code,
    reason: r.reason,
    note: r.note,
  }));
}

export function seasonsOf(picks: RacePick[]): number[] {
  return [...new Set(picks.map((p) => p.season))].sort((a, b) => a - b);
}

// ---- panels (what-if, audit) ----

export const VERDICT_WORDING: Record<VerdictCode, string> = {
  good_call: "Good call",
  unlucky: "Unlucky",
  lucky: "Lucky",
  mistake: "Mistake",
  too_close_to_call: "Too close to call",
  pending_hindsight: "Pending hindsight",
};

/** The ex_ante half of a decision audit in plain words, as the model's judgement from what was known then. */
export const ANTE_WORDING: Record<AnteJudgement, string> = {
  sound: "Sound with what was known at the time",
  poor: "Poor with what was known at the time",
  between: "Too close to call with what was known at the time",
};
export const HINDSIGHT_NEEDED =
  "Whether it was good, unlucky, lucky or a mistake also needs hindsight, which is only shown when you view the race at the flag.";

export interface PanelRow {
  label: string;
  figure: Figure | null;
}

export interface PanelAction {
  label: string;
  text: string;
  /** Pit laps and compounds are not Figures in the API; they carry the response's own label. */
  evidence?: Evidence;
}

export interface Panel {
  title: string;
  status: "ok" | "unavailable";
  reason: string | null;
  /** The model's own distinguishability flag (what-if), null when none was given. */
  distinguishable: boolean | null;
  /** The what-if badge, worded as the model's judgement; null when there is no judgement to show. */
  badge: string | null;
  priorsDominant: string[];
  priorSources: { name: string; source: string }[];
  inventoryUnverified: boolean;
  verdict?: string;
  verdictCode?: VerdictCode;
  /** A plain line under the verdict, e.g. why a verdict before the flag is only half. */
  verdictNote?: string;
  rows: PanelRow[];
  actions: PanelAction[];
  notes: string[];
  caveats: string[];
  evidenceLabels: Evidence[];
  backend: string;
  cutLap: number;
}

export function actionText(a: Action | null | undefined): string {
  if (!a) return "n/a";
  if (a.pit_laps.length === 0) return "no further stop";
  return a.pit_laps.map((lap, i) => `pit on lap ${lap} onto ${a.compounds[i] ?? "?"}`).join(", then ");
}

function ciRows(ci: Figure[] | null, name: string): PanelRow[] {
  if (!ci || ci.length === 0) return [];
  return ci.map((f, i) => ({ label: `${name} (${i === 0 ? "lower" : "upper"} end of 90% interval)`, figure: f }));
}

function distRows(dist: Record<string, Figure> | null, name: string): PanelRow[] {
  if (!dist) return [];
  return Object.keys(dist)
    .sort((a, b) => Number(a) - Number(b)) // by finishing position, the key
    .map((k) => ({ label: `${name}: finishes P${k}`, figure: dist[k] }));
}

export function whatIfPanel(r: WhatIfResult): Panel {
  const rows: PanelRow[] = [
    { label: "Expected points, baseline", figure: r.baseline_exp_pts },
    { label: "Expected points, alternative", figure: r.alt_exp_pts },
    { label: "Alternative minus baseline", figure: r.delta_pts },
    ...ciRows(r.ci_90, "Difference"),
    { label: "Chance the alternative scores more", figure: r.p_alt_better },
    { label: "Monte Carlo standard error", figure: r.mc_se },
    { label: "Parameter standard error", figure: r.param_se },
    ...distRows(r.position_dist_baseline, "Baseline"),
    ...distRows(r.position_dist_alt, "Alternative"),
  ].filter((row) => row.figure !== null && row.figure !== undefined);
  const label = r.evidence_labels[0];
  const ok = r.status === "ok";
  const flag = r.distinguishable ?? null;
  return {
    title: "What-if",
    status: r.status,
    reason: r.reason,
    distinguishable: flag,
    badge:
      ok && flag !== null
        ? flag
          ? "Model's judgement: the alternative is distinguishable from the baseline at this number of runs."
          : "Model's judgement: the alternative is not distinguishable from the baseline at this number of runs."
        : null,
    priorsDominant: r.priors_dominant ?? [],
    priorSources: Object.entries(r.prior_sources ?? {}).map(([name, source]) => ({ name, source })),
    inventoryUnverified: r.inventory_unverified === true,
    rows,
    actions: ok
      ? [
          { label: "Baseline plan", text: actionText(r.baseline_action), evidence: label },
          { label: "Alternative plan", text: actionText(r.alt_action), evidence: label },
        ]
      : [],
    notes: [
      r.inventory_unverified ? "Tyre-set inventory is unverified." : "",
      r.priors_dominant.length ? `Priors dominate: ${r.priors_dominant.join(", ")}.` : "",
    ].filter(Boolean),
    caveats: r.caveats,
    evidenceLabels: r.evidence_labels,
    backend: r.backend_name,
    cutLap: r.cut_lap,
  };
}

export function auditPanel(r: DecisionAuditResult): Panel {
  const rows: PanelRow[] = [
    { label: "Regret, ex ante", figure: r.ex_ante_regret_pts },
    { label: "Regret, ex post", figure: r.ex_post_regret_pts },
    { label: "Chance of a poor call, ex ante", figure: r.p_poor_ex_ante },
    { label: "Chance of a poor call, ex post", figure: r.p_poor_ex_post },
    ...ciRows(r.ci_90, "Ex-ante regret"),
  ].filter((row) => row.figure !== null && row.figure !== undefined);
  const label = r.evidence_labels[0];
  // Before the flag the verdict is pending_hindsight, but the ex_ante half still answers "was it sound?".
  const pendingAnte = r.status === "ok" && r.verdict === "pending_hindsight" ? r.ex_ante_judgement ?? null : null;
  return {
    title: "Decision audit",
    status: r.status,
    reason: r.reason,
    distinguishable: null,
    badge: null,
    priorsDominant: r.priors_dominant ?? [],
    priorSources: Object.entries(r.prior_sources ?? {}).map(([name, source]) => ({ name, source })),
    inventoryUnverified: r.inventory_unverified === true,
    verdict: pendingAnte ? ANTE_WORDING[pendingAnte] : r.verdict ? VERDICT_WORDING[r.verdict] : undefined,
    verdictCode: r.verdict ?? undefined,
    verdictNote: pendingAnte ? HINDSIGHT_NEEDED : undefined,
    rows,
    actions:
      r.status === "ok"
        ? [
            { label: "Model's recommended action", text: actionText(r.recommended_action), evidence: label },
            { label: "Action taken", text: actionText(r.actual_action), evidence: label },
          ]
        : [],
    notes: [r.inventory_unverified ? "Tyre-set inventory is unverified." : ""].filter(Boolean),
    caveats: r.caveats,
    evidenceLabels: r.evidence_labels,
    backend: r.backend_name,
    cutLap: r.cut_lap,
  };
}

/** The tyre a compared lap was on, from the API's own compound and tyre-age figures. */
export interface ColumnTyre {
  /** The compound name (SOFT, MEDIUM, ...), or null when the API sent none. */
  compound: string | null;
  /** One plain phrase, for a column header and a legend, e.g. "MEDIUM, 12 laps old". */
  text: string;
  /** The compound and age as separate phrases, each with the cell it came from (null when not sent). */
  compoundText: string;
  ageText: string;
  compoundCell: Cell | null;
  ageCell: Cell | null;
  /** The cells that were sent, compound first, each with its own evidence tag. */
  cells: Cell[];
}
export interface MatrixColumn {
  key: string;
  label: string;
  tyre?: ColumnTyre;
}

/** A table with one column per selection (compare laps): a null cell is a value the API did not send. */
export interface MatrixPanel {
  columns: MatrixColumn[];
  rows: { label: string; cells: (Cell | null)[] }[];
}

/** Every number of a panel as a cell. Each cell has `.evidence`; a figure the API sent without one
 * comes out with `evidence` undefined, which the tests (and the UI) treat as a defect. Takes the
 * what-if and audit panels and the compare table alike. */
export function tableCells(panel: Panel | MatrixPanel): Cell[] {
  if ("columns" in panel) return panel.rows.flatMap((r) => r.cells.filter((c): c is Cell => c !== null));
  return rowCells(panel.rows);
}

/** Panel rows as cells (a row without a figure is left out; the API sends none for it). */
export function rowCells(rows: PanelRow[]): Cell[] {
  return rows
    .filter((r): r is { label: string; figure: Figure } => r.figure !== null)
    .map((r) => ({
      key: r.label,
      label: r.label,
      text: formatFigure(r.figure),
      unit: r.figure.unit,
      evidence: r.figure.evidence,
      mode: r.figure.mode,
      caveat: r.figure.caveat,
      source: r.figure.source,
    }));
}

// ---- weekend so far ----

export interface WeekendCell extends Cell {
  session: string;
  status: string;
  reason: string | null;
}

export function weekendCells(state: RaceState): WeekendCell[] {
  const out: WeekendCell[] = [];
  for (const s of state.weekend_coverage?.sessions ?? []) {
    if (s.status !== "ok") {
      out.push({ key: s.session, label: s.session, text: "excluded", session: s.session, status: s.status, reason: s.reason });
      continue;
    }
    const add = (key: string, l: MaybeLabelled | undefined) => {
      if (l) out.push({ ...cellOf(key, l), session: s.session, status: s.status, reason: null });
    };
    add("timed_laps", s.timed_laps);
    for (const [compound, l] of Object.entries(s.long_runs ?? {})) add(compound, l);
  }
  return out;
}
