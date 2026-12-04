/**
 * Parc Fermé W3 root-cause diagnostics (2026-12-03). OFF unless a flag is given: with every flag off, race-export.ts writes what it
 * wrote before, and no flag below is written into manifest.json.
 *
 *   --diag-tick-log on         one CSV row per car per field update (120 Hz: the finest tick the World exposes without editing its
 *                              files; the 2 kHz physics and 500 Hz controllers are inside each update) for the first
 *                              --diag-tick-until-s seconds of racing (default 25)
 *   --diag-events on           the event log for the whole race: every field incident of each update (contacts, damage
 *                              registrations, spins, retirements), control-mode changes, damage-state changes, off-track entries/exits
 *   --diag-stop-s S            end the race at race time S (outputs are partial; for the tick log)
 *   --diag-solo CODE           after the start, mark every other car removed and retired (CODE drives alone; all starts are drawn first)
 *   --diag-no-car-contact on   the World's resolveContacts is replaced by a no-op on its prototype, in this process only (no World file edited)
 *
 * Everything goes under <out-dir>/diag/. The recorder is read-only: it reads the field, its cars and their sims after each update
 * and writes only its own files. Quantities are MODELLED (a World run). The road half-width is taken as the track sample's width / 2
 * and the raw width is logged beside it, so the convention can be checked.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { aiLineOffsetM } from '../../src/lib/sim/speed-profile';

export interface DiagOptions {
  tickLog: boolean;
  tickUntilS: number;
  events: boolean;
  stopAtS: number | null;
  solo: string | null;
  noCarContact: boolean;
}

const onOff = (name: string, v: string | undefined): boolean => {
  if (v === undefined || v === 'off') return false;
  if (v === 'on') return true;
  throw new Error(`--${name} ${v} is not on or off`);
};

const positive = (name: string, v: string | undefined): number | null => {
  if (v === undefined) return null;
  const n = Number(v);
  if (!Number.isFinite(n) || n <= 0) throw new Error(`--${name} ${v} is not a positive number`);
  return n;
};

/** The diagnostic options, or null when every diagnostic flag is off (the normal race) */
export function parseDiagOptions(a: Record<string, string | undefined>): DiagOptions | null {
  const tickLog = onOff('diag-tick-log', a['diag-tick-log']);
  const events = onOff('diag-events', a['diag-events']);
  const noCarContact = onOff('diag-no-car-contact', a['diag-no-car-contact']);
  const tickUntil = positive('diag-tick-until-s', a['diag-tick-until-s']);
  const stopAtS = positive('diag-stop-s', a['diag-stop-s']);
  const solo = a['diag-solo'] ?? null;
  if (solo !== null && !/^[A-Z0-9]{2,4}$/.test(solo)) throw new Error(`--diag-solo ${solo} is not a driver code`);
  if (!tickLog && !events && !noCarContact && stopAtS === null && solo === null && tickUntil === null) return null;
  return { tickLog, tickUntilS: tickUntil ?? 25, events, stopAtS, solo, noCarContact };
}

/** The fields of the World's sim this recorder reads (all public in the pinned World; bracket access keeps the types loose) */
interface DiagSim {
  sMeters: number;
  lateralOffsetM: number;
  vxMs: number;
  vyMs: number;
  yawRateRadS: number;
  worldPosition: { x: number; z: number };
  worldQuaternion: { x: number; y: number; z: number; w: number };
  telemetry: { steering: number; throttle: number; brake: number; f12026?: { wallImpact?: { atMs: number } } };
  racingLineId?: 'f1' | 'gt3';
  aiLineBiasM?: number;
  aiSpeedCapMs?: number;
  aiTargetSpeedMs?: ArrayLike<number> | null;
  aiBaseSpeedProfile?: () => ArrayLike<number>;
}
interface DiagCar {
  code: string;
  sim: DiagSim;
  ai: DiagSim | null;
  control: { mode: string } | null;
  damage: {
    front: number;
    rear: number;
    left: number;
    right: number;
    suspension: number[];
    punctured: boolean[];
    terminal: boolean;
    overall: number;
  };
  retired: boolean;
  removed: boolean;
  contact: boolean;
  biasM?: number;
}
interface DiagTrack {
  totalLengthM: number;
  getSampleAtDistance(s: number): { width: number; tangent: { x: number; z: number }; racingLineOffset: number; racingLineOffsetGt3?: number };
}
interface DiagField {
  timeS: number;
  phase: string;
  incidents: readonly unknown[];
}

const TICK_HEADER = [
  't_s', 'code', 'mode', 's_m', 'lat_m', 'road_width_m', 'half_width_m', 'edge_right_m', 'edge_left_m', 'off_road',
  'speed_mps', 'vy_mps', 'slip_rad', 'yaw_rad', 'track_yaw_rad', 'head_err_rad', 'yaw_rate_radps',
  'steer', 'throttle', 'brake', 'line_offset_m', 'bias_m', 'target_offset_m', 'speed_cap_mps', 'target_speed_mps',
  'x_m', 'z_m', 'wall_atms', 'contact', 'damage_overall', 'front', 'rear', 'left', 'right',
].join(',');

const r = (v: number, d = 4): number => (Number.isFinite(v) ? Math.round(v * 10 ** d) / 10 ** d : NaN);
const wrap = (a: number): number => Math.atan2(Math.sin(a), Math.cos(a));

export class W3RootCauseDiag {
  private readonly ticks: string[] = [];
  private readonly events: Record<string, unknown>[] = [];
  private readonly lastMode = new Map<string, string>();
  private readonly lastDamage = new Map<string, string>();
  private readonly offRoad = new Map<string, boolean>();
  private readonly baseSpeed = new Map<string, ArrayLike<number>>();

  constructor(
    readonly opts: DiagOptions,
    private readonly track: DiagTrack,
    private readonly lapM: number
  ) {}

  /** True once the race time has reached the --diag-stop-s stop (never when no stop was asked) */
  stopReached(timeS: number): boolean {
    return this.opts.stopAtS !== null && timeS >= this.opts.stopAtS;
  }

  /** Called after every field update while the field is not in its lights phase. Read only. */
  onStep(field: DiagField, cars: DiagCar[]): void {
    const t = field.timeS;
    if (this.opts.events) {
      for (const inc of field.incidents) this.events.push({ kind: 'incident', t_s: r(t), ...(inc as object) });
    }
    for (const c of cars) {
      if (c.removed || !c.ai) continue;
      const sim = c.sim;
      const s = sim.sMeters;
      const sample = this.track.getSampleAtDistance(s);
      const hw = sample.width / 2;
      const lat = sim.lateralOffsetM;
      const q = sim.worldQuaternion;
      const fx = 2 * (q.x * q.z + q.w * q.y);
      const fz = 1 - 2 * (q.x * q.x + q.y * q.y);
      const yaw = Math.atan2(fx, fz);
      const trackYaw = Math.atan2(sample.tangent.x, sample.tangent.z);
      const headErr = wrap(yaw - trackYaw);
      const slip = Math.atan2(sim.vyMs, Math.max(0.1, Math.abs(sim.vxMs)));
      const mode = c.control?.mode ?? 'none';
      const off = Math.abs(lat) > hw;

      if (this.opts.tickLog && field.phase === 'racing' && t <= this.opts.tickUntilS) {
        const line = aiLineOffsetM(sample as never, sim.racingLineId ?? 'f1');
        const bias = sim.aiLineBiasM ?? 0;
        const wrapped = ((s % this.lapM) + this.lapM) % this.lapM;
        let target = NaN;
        if (sim.aiTargetSpeedMs) {
          const n = sim.aiTargetSpeedMs.length;
          target = sim.aiTargetSpeedMs[Math.floor((wrapped / this.lapM) * n) % n];
        } else if (sim.aiBaseSpeedProfile) {
          let base = this.baseSpeed.get(c.code);
          if (!base) {
            base = sim.aiBaseSpeedProfile();
            this.baseSpeed.set(c.code, base);
          }
          target = base[Math.floor(wrapped / 5) % base.length];
        }
        this.ticks.push(
          [
            r(t, 6), c.code, mode, r(s, 3), r(lat, 3), r(sample.width, 3), r(hw, 3), r(hw - lat, 3), r(hw + lat, 3), off ? 1 : 0,
            r(sim.vxMs), r(sim.vyMs), r(slip), r(yaw), r(trackYaw), r(headErr), r(sim.yawRateRadS),
            r(sim.telemetry.steering), r(sim.telemetry.throttle), r(sim.telemetry.brake), r(line, 3), r(bias, 3), r(line + bias, 3),
            sim.aiSpeedCapMs !== undefined && Number.isFinite(sim.aiSpeedCapMs) ? r(sim.aiSpeedCapMs) : 'inf', r(target),
            r(sim.worldPosition.x, 3), r(sim.worldPosition.z, 3), sim.telemetry.f12026?.wallImpact?.atMs ?? '', c.contact ? 1 : 0,
            r(c.damage.overall), r(c.damage.front), r(c.damage.rear), r(c.damage.left), r(c.damage.right),
          ].join(',')
        );
      }

      if (this.opts.events) {
        if (this.lastMode.get(c.code) !== mode) {
          if (this.lastMode.has(c.code)) {
            this.events.push({ kind: 'mode', t_s: r(t, 4), code: c.code, from: this.lastMode.get(c.code), to: mode, speed_mps: r(sim.vxMs), lat_m: r(lat), head_err_rad: r(headErr), slip_rad: r(slip), yaw_rate_radps: r(sim.yawRateRadS), damage_overall: r(c.damage.overall) });
          }
          this.lastMode.set(c.code, mode);
        }
        const dmg = JSON.stringify([c.damage.front, c.damage.rear, c.damage.left, c.damage.right, c.damage.suspension, c.damage.punctured, c.damage.terminal]);
        if (this.lastDamage.get(c.code) !== dmg) {
          if (this.lastDamage.has(c.code)) {
            this.events.push({ kind: 'damage_state', t_s: r(t, 4), code: c.code, front: r(c.damage.front), rear: r(c.damage.rear), left: r(c.damage.left), right: r(c.damage.right), suspension: c.damage.suspension.map((v) => r(v)), punctured: c.damage.punctured, terminal: c.damage.terminal, overall: r(c.damage.overall), speed_mps: r(sim.vxMs), lat_m: r(lat) });
          }
          this.lastDamage.set(c.code, dmg);
        }
        if (this.offRoad.get(c.code) !== off) {
          if (this.offRoad.has(c.code)) {
            this.events.push({ kind: 'off_road', t_s: r(t, 4), code: c.code, state: off ? 'enter' : 'exit', lat_m: r(lat), half_width_m: r(hw), s_m: r(s, 2), speed_mps: r(sim.vxMs) });
          }
          this.offRoad.set(c.code, off);
        }
      }
    }
  }

  /** Writes <out-dir>/diag/. Never touches race.json, laps.json, traces/ or manifest.json. */
  write(outDir: string): void {
    const dir = join(outDir, 'diag');
    mkdirSync(dir, { recursive: true });
    writeFileSync(
      join(dir, 'diag_options.json'),
      JSON.stringify(
        {
          schema: 'parc.w3-root-cause-diag/1',
          label: 'MODELLED',
          read_only: true,
          note: 'Diagnostic output of a World run (W3 root-cause round, 2026-12-03). Sampled at the 120 Hz field update; the 2 kHz physics and 500 Hz controllers are not sampled. half_width_m = track sample width / 2; raw width is logged.',
          options: this.opts,
        },
        null,
        1
      ) + '\n'
    );
    if (this.opts.tickLog) writeFileSync(join(dir, 'tick_log.csv'), TICK_HEADER + '\n' + this.ticks.join('\n') + '\n');
    if (this.opts.events) writeFileSync(join(dir, 'events.jsonl'), this.events.map((e) => JSON.stringify(e)).join('\n') + '\n');
  }
}
