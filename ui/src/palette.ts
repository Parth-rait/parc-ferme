// Driver colours (invariant 12): a neutral categorical palette handed out by sorted driver code. It is
// deliberately not a team palette: nothing here knows which team a driver is in, and teammates get
// whatever the alphabet gives them. The first eight are the Okabe-Ito colour-blind-safe set (minus
// black and yellow); the rest were picked to be as far apart as possible in CIELAB on a light
// background. Twenty colours cannot all be colour-blind-safe, so every line also has a direct label.

import type { RaceState } from "./types";

export const DRIVER_PALETTE: readonly string[] = [
  "#0072B2",
  "#D55E00",
  "#009E73",
  "#CC79A7",
  "#E69F00",
  "#56B4E9",
  "#332288",
  "#882255",
  "#E600E6",
  "#00BF00",
  "#735A34",
  "#81991F",
  "#E60045",
  "#652EE6",
  "#E6008A",
  "#B367E6",
  "#E67467",
  "#346C73",
  "#007317",
  "#0073E6",
];

/** Colour for each driver code: the code's place in the sorted list picks the palette entry. Deterministic. */
export function driverColours(codes: Iterable<string>): Record<string, string> {
  const sorted = [...new Set(codes)].sort();
  const out: Record<string, string> = {};
  sorted.forEach((c, i) => {
    out[c] = DRIVER_PALETTE[i % DRIVER_PALETTE.length];
  });
  return out;
}

/** Every driver code named anywhere in a race state, so a colour does not move as the lap changes. */
export function stateDriverCodes(state: RaceState): string[] {
  const out = new Set<string>();
  for (const r of state.timing_tower.rows) out.add(r.driver);
  for (const d of state.not_yet_timed) out.add(d);
  for (const s of state.stints) out.add(s.driver);
  for (const p of state.gap_trace) for (const g of p.gaps) out.add(g.driver);
  return [...out];
}
