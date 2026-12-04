// What-If Workbench (plan tab 4). Pure functions: the bounds and the request of the form, and the
// projected traces of a result. The projections are the API's own modelled values (`MODELLED`); the UI
// draws exactly the points returned and computes none.

import type { PlotData } from "plotly.js";
import {
  COMPOUND_ORDER,
  PALETTE,
  SERIES_STYLE,
  evidenceSummary,
  plainLayout,
  type ChartSpec,
} from "./charts";
import type { WhatIfRequest, WhatIfResult } from "./types";

export const DEFAULT_RUNS = 500;
export const MIN_RUNS = 1;
export const MAX_RUNS = 2000;
export const MAX_STOPS = 3;
export const COMPOUNDS = COMPOUND_ORDER;

export interface WhatIfForm {
  /** The alternative's stop lap; null lets the model choose. */
  altPitLap: number | null;
  /** SOFT, MEDIUM or HARD; null lets the model choose. */
  compound: string | null;
  /** Further stops in the alternative; null lets the model choose. */
  stops: number | null;
  nRuns: number;
}

export interface WhatIfBounds {
  ok: boolean;
  /** Why the cut cannot be used, or null. */
  reason: string | null;
  /** The earliest and latest lap an alternative stop can be asked for. */
  minPit: number;
  maxPit: number;
}

/** The cut is the dashboard's cut, from lap 1 to the lap before the last (the API refuses anything else). */
export function whatIfBounds(cut: number, total: number): WhatIfBounds {
  const last = total - 1;
  if (cut < 1) {
    return { ok: false, reason: `The race has not started: a what-if needs a cut from lap 1 to lap ${last}.`, minPit: 0, maxPit: 0 };
  }
  if (cut > last) {
    return {
      ok: false,
      reason: `No lap is left to change at the cut after lap ${cut}: a what-if needs a cut from lap 1 to lap ${last}. Move the lap slider back.`,
      minPit: 0,
      maxPit: 0,
    };
  }
  return { ok: true, reason: null, minPit: cut + 1, maxPit: total };
}

export interface WhatIfRequestResult {
  body: WhatIfRequest | null;
  problems: string[];
}

export function whatIfRequest(
  raceId: string,
  driver: string | null,
  cut: number,
  total: number,
  form: WhatIfForm,
): WhatIfRequestResult {
  const problems: string[] = [];
  const b = whatIfBounds(cut, total);
  if (!driver) problems.push("Pin a driver in the timing tower first.");
  if (!b.ok && b.reason) problems.push(b.reason);
  if (!Number.isInteger(form.nRuns) || form.nRuns < MIN_RUNS || form.nRuns > MAX_RUNS) {
    problems.push(`Runs must be a whole number from ${MIN_RUNS} to ${MAX_RUNS}.`);
  }
  if (form.altPitLap !== null && b.ok && (!Number.isInteger(form.altPitLap) || form.altPitLap < b.minPit || form.altPitLap > b.maxPit)) {
    problems.push(`The alternative's stop lap must be from ${b.minPit} to ${b.maxPit} (after the cut).`);
  }
  if (form.compound !== null && !COMPOUNDS.includes(form.compound)) {
    problems.push(`The compound must be one of ${COMPOUNDS.join(", ")}.`);
  }
  if (form.stops !== null && (!Number.isInteger(form.stops) || form.stops < 0 || form.stops > MAX_STOPS)) {
    problems.push(`Further stops must be a whole number from 0 to ${MAX_STOPS}.`);
  }
  if (form.stops === 0 && (form.altPitLap !== null || form.compound !== null)) {
    problems.push("With no further stop there is no stop lap or compound: set them to automatic or choose at least one stop.");
  }
  if (problems.length > 0 || !driver) return { body: null, problems };
  const body: WhatIfRequest = { race_id: raceId, driver, cut_lap: cut, n_runs: form.nRuns };
  if (form.altPitLap !== null) body.alt_pit_lap = form.altPitLap;
  if (form.compound !== null) body.alt_compound = form.compound;
  if (form.stops !== null) body.alt_stops = form.stops;
  return { body, problems: [] };
}

/** The projected gap and position of the baseline and the alternative, lap by lap, exactly as returned. */
export function buildWhatIfCharts(r: WhatIfResult): ChartSpec[] {
  const trace = r.status === "ok" ? r.projected_lap_trace : null;
  if (!trace || trace.length === 0) return [];
  const make = (id: "whatif-gap" | "whatif-position", title: string, key: "gap_to_leader_s" | "position", yTitle: string): ChartSpec => {
    const data: Partial<PlotData>[] = (["baseline", "alt"] as const).map((scenario, i) => {
      const pts = trace.filter((p) => p.scenario === scenario);
      const style = SERIES_STYLE[i === 0 ? 2 : 0];
      return {
        type: "scatter",
        mode: "lines",
        name: scenario === "alt" ? "Alternative" : "Baseline",
        x: pts.map((p) => p.lap),
        y: pts.map((p) => {
          const v = p[key]?.value;
          return typeof v === "number" ? v : null;
        }),
        connectgaps: false,
        line: { color: scenario === "alt" ? PALETTE.accent : PALETTE.dark, dash: style.dash, width: 2 },
        hovertemplate: `${scenario === "alt" ? "Alternative" : "Baseline"} lap %{x}: %{y}<extra></extra>`,
      } as Partial<PlotData>;
    });
    const layout = plainLayout("Lap (projected, after the cut)", yTitle);
    if (key === "position") layout.yaxis = { ...layout.yaxis, autorange: "reversed" };
    return { id, title, data, layout, lapSource: "x", ...evidenceSummary(trace) };
  };
  return [
    make("whatif-gap", "Projected gap to the leader", "gap_to_leader_s", "Gap to leader (s)"),
    make("whatif-position", "Projected position", "position", "Position"),
  ];
}
