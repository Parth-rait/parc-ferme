// Driver colours (invariant 12): a neutral categorical palette handed out by sorted driver code. It is
// deliberately not a team palette: nothing here knows which team a driver is in, and teammates get
// whatever the alphabet gives them. The list was first tuned for a light page (Okabe-Ito colour-blind-safe
// colours and CIELAB spread); the dashboard now sits on near-black (#030507), so the entries that were too
// dark to read there (contrast under 4.5:1) were re-picked: every entry now has at least 4.5:1 against the
// page, and the twenty stay at least 29 CIELAB units apart. Twenty colours cannot all be colour-blind-safe,
// so every line and every car also has a direct label. Deterministic: no random choice at run time.

import type { RaceState } from "./types";

export const DRIVER_PALETTE: readonly string[] = [
  "#D4B884",
  "#D55E00",
  "#009E73",
  "#CC79A7",
  "#E69F00",
  "#56B4E9",
  "#F80039",
  "#1B8CFC",
  "#E600E6",
  "#00BF00",
  "#2DCFD3",
  "#81991F",
  "#6DD16A",
  "#C0B2FB",
  "#E6008A",
  "#B367E6",
  "#E67467",
  "#A87027",
  "#6E8350",
  "#FE6BDB",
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
