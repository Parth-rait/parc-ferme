/**
 * Parc Fermé: the rejoin-safety report of the repair stops (`repair_report.json`, written with `--pit-repair on`).
 * Pure functions over what the exporter already holds: the pit records (with each repair's damage before and after and the
 * check at release), the race's penalty log, a 10 Hz in-memory proximity series, and the lap records. Every threshold is
 * ASSUMED, in config/world/pit_repair_defaults.json. The report measures; it changes nothing in the race.
 */
import type { LapRecord, PitRepairTuning } from './pit-repair';
import type { PitStopRecord } from './pit-stop';

export interface ProximitySeries {
  /** field time of each sample (s) */
  t: number[];
  /** per car (index as `codes`): cumulative race distance (m), world x and z (m), and 1 when the car is on the track and running */
  dist: number[][];
  x: number[][];
  z: number[][];
  active: number[][];
}
export interface PenaltyRow { at_s: number; kind: string; text: string; detail?: string }

export interface ReportInput {
  tuning: PitRepairTuning;
  raceLaps: number;
  trackLengthM: number;
  codes: string[];
  records: readonly PitStopRecord[];
  penalties: readonly PenaltyRow[];
  series: ProximitySeries;
  lapsOf: (code: string) => readonly LapRecord[];
  referenceLapS: number | null;
  legality: Record<string, unknown>;
  skipped: readonly unknown[];
  raceEndS: number;
}

const median = (a: number[]): number | null => {
  if (a.length === 0) return null;
  const s = [...a].sort((x, y) => x - y);
  return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
};
/** A cumulative-distance difference wrapped to the road gap (-L/2, L/2]: a lapped car close behind is close on the road */
const wrapGap = (d: number, L: number): number => d - L * Math.round(d / L);
const mean = (a: number[]): number | null => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
const round = (v: number | null, d = 3): number | null => (v === null ? null : Math.round(v * 10 ** d) / 10 ** d);

/** Contacts of `code` in the World's penalty log ("X · 5 s penalty", detail "Causing a collision with Y") within [from, to] */
function penaltyContacts(code: string, pen: readonly PenaltyRow[], from: number, to: number): { at_s: number; offender: string; victim: string }[] {
  const out: { at_s: number; offender: string; victim: string }[] = [];
  for (const p of pen) {
    if (p.kind !== 'penalty' || p.at_s < from || p.at_s > to) continue;
    const m = /^(\S+) · /.exec(p.text);
    const v = /Causing a collision with (\S+)/.exec(p.detail ?? '');
    if (!m || !v) continue;
    if (m[1] === code || v[1] === code) out.push({ at_s: p.at_s, offender: m[1], victim: v[1] });
  }
  return out;
}

/** Near contacts from the proximity series in [from, to]: another running car within the longitudinal and lateral gaps of the report tuning */
function nearContacts(inp: ReportInput, k: number, from: number, to: number): { car: string; first_t_s: number; min_gap_m: number }[] {
  const { series: S, tuning: T, codes } = inp;
  const found = new Map<number, { first: number; min: number }>();
  for (let i = 0; i < S.t.length; i++) {
    if (S.t[i] < from || S.t[i] > to || !S.active[k][i]) continue;
    for (let j = 0; j < codes.length; j++) {
      if (j === k || !S.active[j][i]) continue;
      const dl = wrapGap(S.dist[k][i] - S.dist[j][i], inp.trackLengthM);
      const e = Math.hypot(S.x[k][i] - S.x[j][i], S.z[k][i] - S.z[j][i]);
      const lat = Math.sqrt(Math.max(0, e * e - dl * dl));
      if (Math.abs(dl) <= T.reportNearContactLongM && lat <= T.reportNearContactLatM) {
        const f = found.get(j);
        if (!f) found.set(j, { first: S.t[i], min: e });
        else f.min = Math.min(f.min, e);
      }
    }
  }
  return [...found].map(([j, f]) => ({ car: codes[j], first_t_s: round(f.first) as number, min_gap_m: round(f.min) as number }));
}

/** Passes on the car's track position from `from` until it has covered `laps` laps (or the race ends): by it, and on it */
function passes(inp: ReportInput, k: number, from: number): { made: { car: string; t_s: number }[]; suffered: { car: string; t_s: number }[]; until_s: number } {
  const { series: S, trackLengthM: L, codes } = inp;
  const made: { car: string; t_s: number }[] = [];
  const suffered: { car: string; t_s: number }[] = [];
  let i0 = S.t.findIndex((t) => t >= from);
  if (i0 < 0) return { made, suffered, until_s: from };
  const startDist = S.dist[k][i0];
  let until = S.t[i0];
  for (let i = i0 + 1; i < S.t.length; i++) {
    if (!S.active[k][i] || S.dist[k][i] > startDist + inp.tuning.reportPassWindowLaps * L) break;
    until = S.t[i];
    for (let j = 0; j < codes.length; j++) {
      if (j === k || !S.active[j][i] || !S.active[j][i - 1] || !S.active[k][i - 1]) continue;
      const a = wrapGap(S.dist[k][i - 1] - S.dist[j][i - 1], L);
      const b = wrapGap(S.dist[k][i] - S.dist[j][i], L);
      if (Math.abs(a - b) > L / 2) continue; // the wrap point, not a pass
      if (a < 0 && b >= 0) made.push({ car: codes[j], t_s: round(S.t[i]) as number });
      else if (a > 0 && b <= 0) suffered.push({ car: codes[j], t_s: round(S.t[i]) as number });
    }
  }
  return { made, suffered, until_s: round(until) as number };
}

export function buildRepairReport(inp: ReportInput): Record<string, unknown> {
  const T = inp.tuning;
  const L = inp.trackLengthM;
  const repairs = inp.records.filter((r) => r.reason !== undefined);
  const stops = repairs.map((r) => {
    const k = inp.codes.indexOf(r.car);
    const ev = r.events ?? [];
    const rep = ev.find((e) => e.kind === 'repair');
    const tyre = ev.find((e) => e.kind === 'tyre_change');
    const w = T.reportContactWindowS;
    const before = { from_s: round(r.t_entry_s - w) as number, to_s: round(r.t_entry_s) as number };
    const after = { from_s: round(r.t_release_s) as number, to_s: round(r.t_release_s + w) as number };
    const pen = (win: { from_s: number; to_s: number }) => penaltyContacts(r.car, inp.penalties, win.from_s, win.to_s);
    // the car's own clean pace: median of its clean laps before the stop lap (lap 2 on), else the field's reference lap
    const own = inp.lapsOf(r.car).filter((l) => l.clean && l.lap >= 2 && l.lap < r.lap_entry).map((l) => l.timeS);
    const ownPace = median(own);
    const pace = ownPace ?? inp.referenceLapS;
    const dist = r.exit_progress_m - r.entry_progress_m;
    const cleanTime = pace === null ? null : (pace * dist) / L;
    const laterLaps = inp.lapsOf(r.car).filter((l) => l.clean && l.lap > r.lap_entry).slice(0, 2);
    const ref = inp.referenceLapS;
    const slowAfter = ref !== null && laterLaps.length >= 2 && laterLaps.every((l) => l.timeS > ref * (1 + T.slowFraction));
    const pas = passes(inp, k, r.t_release_s);
    return {
      car: r.car,
      lap_entry: r.lap_entry,
      reason: r.reason,
      t_entry_s: round(r.t_entry_s),
      t_release_s: round(r.t_release_s),
      tyre_policy: T.repairTyres,
      tyre_changed: r.tyre_changed ?? false,
      tyre_change_reason: r.tyre_change_reason ?? null,
      set_out: r.set_out,
      set_in: r.set_in,
      stationary_s: round(r.stationary_s),
      contacts: {
        window_s: w,
        before_entry: { ...before, penalty_log: pen(before), near_contacts: nearContacts(inp, k, before.from_s, before.to_s) },
        after_rejoin: { ...after, penalty_log: pen(after), near_contacts: nearContacts(inp, k, after.from_s, after.to_s) },
        note: 'penalty_log: contacts the World penalised (race.json race_control; unpenalised contacts are not in it). near_contacts: trace proximity (another running car within the report gaps), not necessarily a contact',
      },
      merge_guard: { hold_s: round(r.merge_hold_s), hold_reasons: r.hold_reasons, activated: r.hold_reasons.length > 0, hold_capped: r.hold_capped },
      rejoin: rep && rep.kind === 'repair' ? { at_release: rep.rejoin, unsafe: rep.rejoin.unsafe } : null,
      passes_within_window: { window_laps: T.reportPassWindowLaps, until_s: pas.until_s, made_by_car: pas.made, made_on_car: pas.suffered, note: 'order changes of the road gap between the car and each other running car, lappings included (a lapped car passing the repaired car, or the repaired car passing a car it is a lap up on, counts); a side-by-side swap can count more than once' },
      time_lost: {
        stop_time_s: round(r.pit_time_s),
        clean_pace_lap_s: round(pace),
        clean_pace_source: ownPace !== null ? 'own median clean lap before the stop (lap 2 on)' : pace !== null ? 'field reference lap (median of clean laps 2 to 4)' : 'unavailable',
        interval_m: round(dist, 1),
        clean_time_over_interval_s: round(cleanTime),
        time_lost_s: cleanTime === null ? null : round(r.pit_time_s - cleanTime),
        loss_vs_counterfactual_s: round(r.loss.total_s),
        counterfactual: r.counterfactual.method,
        laps_after_stop: laterLaps.map((l) => ({ lap: l.lap, time_s: round(l.timeS) })),
        still_slow_after_stop: slowAfter,
        retrigger: 'none: the repair limit is one per car per race (ASSUMED max_repairs_per_car)',
      },
      damage_before: rep && rep.kind === 'repair' ? rep.damage_before : null,
      damage_after: rep && rep.kind === 'repair' ? rep.damage_after : null,
      parts_restored: rep && rep.kind === 'repair' ? rep.parts_restored : null,
      unrepairable: rep && rep.kind === 'repair' ? rep.unrepairable : null,
      tyre_legality: { findings: inp.legality[r.car] ?? null, tyre_change_event: tyre ?? null },
    };
  });
  const holds = (rs: readonly PitStopRecord[]) => {
    const act = rs.filter((r) => r.hold_reasons.length > 0); // a one-frame release delay (about 0.008 s) with no blocking reason is not a guard activation
    return { stops: rs.length, activations: act.length, mean_hold_s: round(mean(act.map((r) => r.merge_hold_s))), max_hold_s: round(act.length ? Math.max(...act.map((r) => r.merge_hold_s)) : null) };
  };
  const all = (k: 'before_entry' | 'after_rejoin', key: 'penalty_log' | 'near_contacts') => stops.reduce((n, x) => n + x.contacts[k][key].length, 0);
  return {
    schema: 'parc.repair-report/1',
    label: 'MODELLED (World race); every threshold is ASSUMED, config/world/pit_repair_defaults.json',
    tyre_policy: T.repairTyres,
    thresholds: { contact_window_s: T.reportContactWindowS, unsafe_gap_s: T.reportUnsafeGapS, unsafe_gap_m: T.reportUnsafeGapM, near_contact_long_m: T.reportNearContactLongM, near_contact_lat_m: T.reportNearContactLatM, pass_window_laps: T.reportPassWindowLaps, max_repairs_per_car: T.maxRepairsPerCar },
    field_reference_lap_s: round(inp.referenceLapS),
    repair_stops: stops.length,
    skipped_stops: inp.skipped,
    summary: {
      unsafe_rejoins: stops.filter((x) => x.rejoin?.unsafe).length,
      penalty_contacts_before_entry: all('before_entry', 'penalty_log'),
      penalty_contacts_after_rejoin: all('after_rejoin', 'penalty_log'),
      near_contacts_before_entry: all('before_entry', 'near_contacts'),
      near_contacts_after_rejoin: all('after_rejoin', 'near_contacts'),
      merge_guard_repair_stops: holds(repairs),
      merge_guard_all_stops: holds(inp.records),
      mean_time_lost_s: round(mean(stops.map((x) => x.time_lost.time_lost_s).filter((v): v is number => v !== null))),
      still_slow_after_stop: stops.filter((x) => x.time_lost.still_slow_after_stop).map((x) => x.car),
      passes_made_by_repaired_cars: stops.reduce((n, x) => n + x.passes_within_window.made_by_car.length, 0),
      passes_made_on_repaired_cars: stops.reduce((n, x) => n + x.passes_within_window.made_on_car.length, 0),
    },
    stops,
  };
}
