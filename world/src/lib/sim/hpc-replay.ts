import type { ReplayFrame } from "./lap-types";
import { isVehicleModelId } from "@/lib/cars/vehicle-models";

export interface HpcReplaySession {
  source_run_id: string;
  race_id: string;
  track_id: string;
  vehicle_id: import("@/types/f1").VehicleModelId;
  driver_code: string;
  lap_number: number;
  lap_time_s: number;
  sample_interval_s: number;
  source: string;
  evidence_class: "MODELLED";
  provenance_caveat: string;
  world_commit: string;
  available_channels: string[];
  limitations: string[];
}

export interface HpcReplayBundle {
  schema: "parc.world.hpc_replay/1";
  replay_id: string;
  session: HpcReplaySession;
  frames: Array<{
    t_s: number;
    distance_m: number;
    position_m: [number, number, number];
    quaternion_xyzw: [number, number, number, number];
    speed_mps?: number;
    throttle_fraction?: number;
    brake_fraction?: number;
    steering_input?: number;
    gear?: number;
    engine_rpm?: number;
  }>;
}

const finite = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

/** Validate the untrusted API payload and convert its SI World trace to the game's replay buffer. */
export function parseHpcReplayBundle(raw: unknown): { bundle: HpcReplayBundle; frames: ReplayFrame[] } {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("Replay bundle must be an object");
  const bundle = raw as HpcReplayBundle;
  const s = bundle.session;
  if (bundle.schema !== "parc.world.hpc_replay/1" || typeof bundle.replay_id !== "string" || !s) {
    throw new Error("Unsupported World replay bundle");
  }
  if (s.evidence_class !== "MODELLED" || s.source !== "World W6 HPC simulation replay" || !s.source_run_id || !s.world_commit || !isVehicleModelId(s.vehicle_id)) {
    throw new Error("Replay provenance is missing or is not labelled MODELLED");
  }
  if (!s.track_id || !s.race_id || !/^[A-Z0-9]{3}$/.test(s.driver_code) || !Number.isInteger(s.lap_number) ||
      !finite(s.lap_time_s) || s.lap_time_s <= 0 || !finite(s.sample_interval_s) || s.sample_interval_s <= 0) {
    throw new Error("Replay session metadata is invalid");
  }
  if (!Array.isArray(bundle.frames) || bundle.frames.length < 2 || !Array.isArray(s.available_channels)) {
    throw new Error("Replay bundle does not contain enough frames or channel metadata");
  }
  const channels = new Set(s.available_channels);
  for (const channel of ["position_m", "yaw_rad"]) {
    if (!channels.has(channel)) throw new Error(`Replay source omits required channel ${channel}`);
  }
  const optionalChannels = ["speed_mps", "throttle_fraction", "brake_fraction", "steering_input", "gear", "engine_rpm"] as const;
  let last = -Infinity;
  const frames = bundle.frames.map((frame, index) => {
    if (!finite(frame.t_s) || frame.t_s <= last || !Array.isArray(frame.position_m) || frame.position_m.length !== 3 ||
        !frame.position_m.every(finite) || !Array.isArray(frame.quaternion_xyzw) || frame.quaternion_xyzw.length !== 4 ||
        !frame.quaternion_xyzw.every(finite) || Math.hypot(...frame.quaternion_xyzw) < 0.5 ||
        !finite(frame.distance_m) ||
        // Lap timing may start just after the trace's distance origin, so the
        // first sample can legitimately have a small negative lap-relative distance.
        (channels.has("speed_mps") && (!finite(frame.speed_mps) || frame.speed_mps < 0)) ||
        (channels.has("throttle_fraction") && (!finite(frame.throttle_fraction) || frame.throttle_fraction < 0 || frame.throttle_fraction > 1)) ||
        (channels.has("brake_fraction") && (!finite(frame.brake_fraction) || frame.brake_fraction < 0 || frame.brake_fraction > 1)) ||
        (channels.has("steering_input") && !finite(frame.steering_input)) ||
        (channels.has("gear") && (!finite(frame.gear) || !Number.isInteger(frame.gear) || frame.gear < 0)) ||
        (channels.has("engine_rpm") && (!finite(frame.engine_rpm) || frame.engine_rpm < 0)) ||
        optionalChannels.some((channel) => !channels.has(channel) && finite(frame[channel]))) {
      throw new Error(`Invalid replay frame ${index}`);
    }
    last = frame.t_s;
    return {
      t: frame.t_s,
      cars: [{
        id: "player",
        x: frame.position_m[0], y: frame.position_m[1], z: frame.position_m[2],
        qx: frame.quaternion_xyzw[0], qy: frame.quaternion_xyzw[1], qz: frame.quaternion_xyzw[2], qw: frame.quaternion_xyzw[3],
        speedKmh: (frame.speed_mps ?? 0) * 3.6,
        throttle: frame.throttle_fraction ?? 0, brake: frame.brake_fraction ?? 0, steer: frame.steering_input ?? 0,
        gear: frame.gear ?? 0, rpm: frame.engine_rpm ?? 0,
      }],
    };
  });
  if (!finite(s.lap_time_s) || Math.abs(last - bundle.frames[0].t_s - s.lap_time_s) > Math.max(1, 2 * s.sample_interval_s)) {
    throw new Error("Replay frame duration does not match the World lap record");
  }
  return { bundle, frames };
}

export function sampleHpcReplay(bundle: HpcReplayBundle, timeS: number): HpcReplayBundle["frames"][number] {
  let lo = 0;
  let hi = bundle.frames.length - 1;
  const t = Math.max(bundle.frames[0].t_s, Math.min(bundle.frames[hi].t_s, timeS));
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (bundle.frames[mid].t_s <= t) lo = mid;
    else hi = mid;
  }
  const a = bundle.frames[lo];
  const b = bundle.frames[hi];
  if (a === b) return a;
  const f = (t - a.t_s) / (b.t_s - a.t_s);
  const mix = (x: number, y: number) => x + (y - x) * f;
  const mixOptional = (x: number | undefined, y: number | undefined) =>
    x === undefined || y === undefined ? undefined : x + (y - x) * f;
  return {
    ...a,
    t_s: t,
    distance_m: mix(a.distance_m, b.distance_m),
    speed_mps: mixOptional(a.speed_mps, b.speed_mps),
    throttle_fraction: mixOptional(a.throttle_fraction, b.throttle_fraction),
    brake_fraction: mixOptional(a.brake_fraction, b.brake_fraction),
    steering_input: mixOptional(a.steering_input, b.steering_input),
    gear: f < 0.5 ? a.gear : b.gear,
    engine_rpm: mixOptional(a.engine_rpm, b.engine_rpm),
    position_m: a.position_m.map((v, i) => mix(v, b.position_m[i])) as [number, number, number],
    quaternion_xyzw: a.quaternion_xyzw,
  };
}
