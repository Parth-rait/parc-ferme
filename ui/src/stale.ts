// The staleness rule: a result read at one cut, driver or decision lap is never shown as current for
// another. Pure, so it is tested without a browser.

export interface ReadKey {
  raceId: string;
  /** The lap the result was read at (what was sent as the cut or view lap). */
  cut: number;
  driver: string | null;
  /** null for a result that has no decision lap (a free question). */
  decisionLap: number | null;
}

export function isStale(result: ReadKey, now: ReadKey): boolean {
  return (
    result.raceId !== now.raceId ||
    result.cut !== now.cut ||
    result.driver !== now.driver ||
    (result.decisionLap !== null && result.decisionLap !== now.decisionLap)
  );
}
