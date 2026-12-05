// The Auditor conversation thread: pure helpers, tested without a browser.

export const THREAD_CAP = 30;

/** Append an entry, oldest first; past the cap the oldest entries are dropped. */
export function appendEntry<T>(list: readonly T[], e: T, cap: number = THREAD_CAP): T[] {
  const next = [...list, e];
  return next.length > cap ? next.slice(next.length - cap) : next;
}

/** The line shown above an answer: the question asked, or the judged decision. */
export function entryLabel(e: { question?: string; judge?: { noun: string; lap: number } }): string {
  if (e.judge) return `Judge ${e.judge.noun} at lap ${e.judge.lap}`;
  return e.question ?? "";
}

/** The muted tag on an entry: where it was read. */
export function lapTag(read: { cut: number; driver: string | null }): string {
  return `asked at lap ${read.cut}${read.driver ? `, ${read.driver}` : ""}`;
}

/** Enter sends; Shift+Enter (and IME composition) does not. */
export function sendsOnKey(e: { key: string; shiftKey: boolean; isComposing?: boolean }): boolean {
  return e.key === "Enter" && !e.shiftKey && !e.isComposing;
}
