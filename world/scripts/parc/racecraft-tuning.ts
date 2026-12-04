/**
 * Parc Fermé W3C: the optional AI racecraft tuning (`--racecraft on`; off by default, and with it off the World races with its own
 * DEFAULT_RACECRAFT and every output is byte-identical to before).
 *
 * The World's AiOpponentField already takes `AiFieldOptions.racecraft` (a Partial<RacecraftParams>, merged over DEFAULT_RACECRAFT when the
 * field is built; ai-opponents.ts), so the following distance and the overtake willingness are set from here and no file of world/src is
 * edited. The values are ASSUMED (config/world/racecraft_defaults.json): nobody has fitted them to real racing. Only the knobs that name
 * following distance or overtake willingness are accepted; the planner and spacing knobs are refused so they cannot slip in.
 */
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

export const RACECRAFT_JSON = join(resolve(__dirname, '..', '..', '..'), 'config', 'world', 'racecraft_defaults.json');
/** The RacecraftParams this tuning may set, with what each does (the World's own docs, ai-opponents.ts RacecraftParams) */
export const RACECRAFT_KNOBS = ['reactGapS', 'pullOutBaseM', 'pullOutClosingS', 'attackPush', 'followRelAccel', 'followFadeM', 'defendLookM', 'defendClosingMs'] as const;
export type RacecraftKnob = (typeof RACECRAFT_KNOBS)[number];

export function loadRacecraftTuning(path = RACECRAFT_JSON): Partial<Record<RacecraftKnob, number>> {
  const doc = JSON.parse(readFileSync(path, 'utf8')) as { schema?: string; defaults?: Record<string, number>; entries?: Record<string, { status?: string }> };
  if (doc.schema !== 'parc.racecraft-defaults/1' || !doc.defaults || !doc.entries) throw new Error(`${path}: not a racecraft defaults file`);
  const out: Partial<Record<RacecraftKnob, number>> = {};
  for (const [k, v] of Object.entries(doc.defaults)) {
    if (!(RACECRAFT_KNOBS as readonly string[]).includes(k)) throw new Error(`${path}: ${k} is not a following-distance or overtake-willingness knob`);
    if (typeof v !== 'number' || !Number.isFinite(v) || v <= 0) throw new Error(`${path}: ${k} must be a positive number`);
    if (doc.entries[k]?.status !== 'ASSUMED') throw new Error(`${path}: ${k} must be labelled ASSUMED with a source`);
    out[k as RacecraftKnob] = v;
  }
  return out;
}
