/**
 * Parc Fermé W1-b: the same deterministic headless race as race-canonical.ts, written as a REPLAY export directory.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/race-export.ts \
 *     [--track rwanda_official_short] [--car f12026-car] [--laps 5] [--cars 5] [--seed 1] [--damage off|reduced|full] \
 *     --out-dir <new or empty directory> [--trace-hz 120] [--trace-format objects|arrays] [--request-hash sha256:<hex>]
 *
 * Writes (JSON, no Parquet; Python converts later):
 *   manifest.json            inputs, world commit, seed, timestep, exporter id and version, schema_version, conventions_version,
 *                            provenance, the conventions this exporter used, and `availability` for every table and column
 *   race.json                the race-canonical document, byte for byte (its sha256 is the read-only proof)
 *   laps.json grid.json intervals.json race_control.json weather.json pits.json   one JSON array of rows each
 *   traces/<driver>.json     one JSON array per driver, one row per sampled field step
 *
 * READ-ONLY: the sampler runs after each `field.update(DT)` and only reads existing state (`sim.telemetry`, getters of the
 * cars, `field.timeS`, the private `cars` and `yellowS` fields by bracket access). It calls no method that changes state,
 * and race.json is hashed against race-canonical's by verify-race-export.ts.
 *
 * race-canonical.ts runs at the top level and exports nothing, so the few lines of glue (makeTemplate, drivers, the loop)
 * are repeated here, as race-canonical.ts repeats race-headless.ts's. verify-race-export.ts fails if they drift.
 *
 * The exports hold no wall-clock, host name or path. Stdout ends with one line per written file: `sha256:<hex>  <relpath>`.
 */
import { createHash } from 'node:crypto';
import { closeSync, existsSync, mkdirSync, openSync, readdirSync, readFileSync, renameSync, writeFileSync, writeSync, fstatSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { DEFAULT_TRACK_ID, getActiveTrackData, setActiveTrack, type BuiltTrackData, type RawTrackJson } from '../../src/lib/track-data';
import { vehicleModelSpec } from '../../src/lib/cars/vehicle-models';
import { lc26OnRigidBody } from '../../src/lib/cars/lc26-engine';
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { loadRulesProfile } from './rules-profile';
// Optional per-car speed caps against crashes in a dense field (off by default; nothing here runs without --traffic-safety on)
import { composeRaceEventsHooks, createTrafficSafety, loadTrafficSafetyTuning } from './traffic-safety';
// W3C: the lapped-car blue flag (off by default) and the AI racecraft tuning (off by default)
import { createBlueFlag, loadBlueFlagTuning, BLUE_FLAG_JSON } from './blue-flag';
import { loadRacecraftTuning, RACECRAFT_JSON } from './racecraft-tuning';
// W3 root-cause diagnostics (2026-12-03): every flag off by default; read-only except --diag-no-car-contact and --diag-solo (see the module)
import { parseDiagOptions, W3RootCauseDiag, type DiagOptions } from './diag-w3rc';
// W3 stream 1 (race control): the hook, the defaults and the export rows; nothing here runs with --race-events off
import { createRaceEventsHook, loadScTuning } from './race-events-hook';
// W3 stream 2 (abstract pit stops, tyre sets): nothing here runs without --pit-plan
import { REPAIR_TYRES, loadPitRepairTuning, type RepairTyres } from './pit-repair';
import { buildRepairReport, type ProximitySeries } from './repair-report';
import { PitController, derivePitConfig, loadPitDefaults, PIT_DEFAULTS_JSON, worldPitCars, type CarPlan, type PitCarView } from './pit-stop';
import { PitPlanRefusal, legalityAfterRace, validatePlan, type RawPlan } from './pit-plan';
import { buildPitsJson } from './export-pits';
import { tyreRulesFromDefaults } from './tyre-sets';
import { generateRandomEvents, loadRaceControlDefaults, DEFAULTS_JSON } from './race-control';
import { raceControlRows, trackStatePerLap } from './export-race-control';
import type { RaceEvent, RaceControlRun } from './race-control-types';
import { VehiclePhysics } from '../../src/lib/sim/f12026-car/VehiclePhysics';
import { createAmgGt3Sim } from '../../src/lib/sim/gt3/AmgGt3Sim';
import { createSuzukiLianaSim } from '../../src/lib/sim/road/SuzukiLianaSim';
import { createMtr496rSim } from '../../src/lib/sim/proto/Mtr496rSim';
import { AI_DRIVERS, AiOpponentField, type AiDriverDef } from '../../src/lib/sim/ai-opponents';
import type { SimulatorCar } from '../../src/lib/sim/simulator-car';
import { TrackEnvironment } from '../../src/lib/sim/track-environment';
import { DEFAULT_SESSION_CONDITIONS } from '../../src/lib/sim/weather';
import { loadGlbGeometry } from '../lib/glb-geometry';

// ====================================================================================================================
// Versions and the column lists. EVERYTHING the schema builder needs to change lives in this block.
// ====================================================================================================================

const EXPORTER_ID = 'parc.world-race-export';
const EXPORTER_VERSION = '0.2.0';
const SCHEMA_VERSION = '1.0';
/** 0.x is a draft until the World-Lab conventions (LLD 5.5) are accepted */
const CONVENTIONS_VERSION = '0.1';
/** Version 0.2: the energy counters are counted at the DC bus (rules-on exports); the 0.1 exports count at the store side */
const RULES_CONVENTIONS_VERSION = '0.2';
const RACE_CANONICAL_SCHEMA = 'parc.race-canonical/1';
const PROVENANCE = {
  label: 'MODELLED',
  origin: 'world',
  caveat:
    'Output of the LibreCorsa-derived World simulator (fictional AI drivers, clear weather, no pit lane, no safety car); it is a model, never evidence about real cars or races.',
} as const;

type Status = 'available' | 'unavailable_in_world' | 'not_yet_exported';
type Cell = number | string | boolean | null;
interface ColumnDef {
  name: string;
  status: Status;
  /** The column in words (what it measures, sign, reference). The manifest's `unit` is the CONTRACT's unit for the column, read from contracts/jsonschema/v1, never chosen here. */
  definition: string;
  /** Required for every non-available column: one line saying why */
  reason?: string;
  /** Where the value is read (file:line under world/); for available columns */
  source?: string;
  /** If an available column can hold null: what a null means (the manifest declares null_policy nulls_allowed) */
  nulls?: string;
}
const A = (name: string, definition: string, source: string, nulls?: string): ColumnDef => ({ name, status: 'available', definition, source, ...(nulls ? { nulls } : {}) });
const U = (name: string, definition: string, reason: string): ColumnDef => ({ name, status: 'unavailable_in_world', definition, reason });
const N = (name: string, definition: string, reason: string): ColumnDef => ({ name, status: 'not_yet_exported', definition, reason });

const CORNERS = ['fl', 'fr', 'rl', 'rr'] as const; // telemetry arrays are FL, FR, RL, RR (F12026CarSim.ts:2490 over VehiclePhysics.ts:1282 `isLeft = i % 2 === 0`)
const SIM = 'src/lib/sim/f12026-car/F12026CarSim.ts';

// The column lists below follow contracts/jsonschema/v1/*_row.schema.json (the contract's names and order). A column the
// World cannot provide is declared and is null in every row, never 0. `definition` says what the column is; the manifest's
// `unit` for it is the contract's, read from the schema at run time (readContractColumns), so the two cannot drift.

/** laps */
const LAPS_COLUMNS: ColumnDef[] = [
  A('race_id', 'string', 'derived: hash of the inputs'),
  A('driver_id', 'string', 'src/lib/sim/ai-opponents.ts:92-113 (the driver code)'),
  A('lap_number', 'int, 1-based', 'LapClock.lapsDone + 1, src/lib/sim/race-session.ts:256-316'),
  A('lap_time_s', 's; the World integer-millisecond lap time over 1000', 'AiCarStats.lapTimesMs[k] / 1000, src/lib/sim/ai-opponents.ts:2046 (integer ms, as race.json)'),
  A('sector_1_s', 's', 'race-time of telemetry.currentSector changes, src/types/f1.ts:446 (this exporter times them)', 'the World sector index did not advance within the lap'),
  A('sector_2_s', 's', 'as sector_1_s', 'the World sector index did not advance within the lap'),
  A('sector_3_s', 's (ends at the line crossing)', 'as sector_1_s', 'the World sector index did not advance within the lap'),
  A('compound_id', 'string', `sim.tireCompound, ${SIM}:1262`),
  U('tyre_set_id', 'string', 'The World has one tyre state per car and no set inventory (WORLD_INTERFACE_MAP section 3).'),
  U('tyre_age_laps', 'laps', 'The World keeps no tyre age counter and no stops; a laps-on-the-set value would be a convention, not a World measurement.'),
  A('fuel_mass_kg', 'kg, at lap start', `telemetry.fuelKg (2 decimals), ${SIM}:2571`),
  A('energy_start_mj', 'MJ, at lap start; the energy store content', `sim.ersEnergyJ / 1e6, ${SIM}:1162`),
  A('energy_end_mj', 'MJ, at lap end; the energy store content', `sim.ersEnergyJ / 1e6, ${SIM}:1162`),
  A('position', 'int; the running position the World computes when the car crosses', 'AiCarStats.lapPositions[k], src/lib/sim/ai-opponents.ts:2047'),
  N('track_state', 'string', 'No race-control state machine exists; a yellow hazard zone is readable (race_control table) but how a lap with a state change is labelled is a W1 convention still open (LLD 5.5).'),
  U('pit_in', 'bool', 'The pinned World has no pit lane.'),
  U('pit_out', 'bool', 'The pinned World has no pit lane.'),
  A('damage_state_hash', 'sha256 hex of the car damage state at lap end', 'CarDamage fields (front, rear, left, right, suspension, punctured, terminal, level), src/lib/sim/car-damage.ts:90-137'),
  A('weather_state_id', 'string; key into the weather table', 'configured state id, see weather table'),
  U('stint_number', 'int, 1-based', 'The World has no pit stops and no stint counter; a stint number would be a convention, not World state.'),
  A('is_wet', 'bool; the configured weather preset is not clear (the World runs the fixed clear preset)', 'derived from the configured preset, src/lib/sim/weather.ts:118-123'),
  A('lap_end_elapsed_s', 's from lights out; race time at the line crossing', 'field.timeS at the crossing, src/lib/sim/ai-opponents.ts (raceTimeS)'),
  A('fuel_end_kg', 'kg, at lap end', `telemetry.fuelKg, ${SIM}:2571`),
];

const INTERVALS_COLUMNS: ColumnDef[] = [
  A('race_id', 'string', 'derived'),
  A('driver_id', 'string', 'driver code'),
  A('lap_number', 'int', 'as laps'),
  A('position', 'int; rank by crossing time of this lap line (ties: roster order); laps.position is the World-recorded one', 'derived from field.timeS at the crossings'),
  A('gap_ahead_s', 's; crossing time minus the crossing time of the car ranked one place higher on the same lap line', 'derived from field.timeS at the crossings', 'null for the car that crosses the lap line first'),
  A('gap_leader_s', 's; crossing time minus the first crossing of the same lap line (leader: 0)', 'derived from field.timeS at the crossings'),
  A('elapsed_time_s', 's from lights out', 'field.timeS at the crossing'),
];

const GRID_COLUMNS: ColumnDef[] = [
  A('race_id', 'string', 'derived'),
  A('driver_id', 'string', 'driver code'),
  A('grid_position', 'int, 1 = pole', 'AiFieldReport.cars[].gridPos, src/lib/sim/ai-opponents.ts:2101'),
  U('team_id', 'string', 'The World rosters fictional drivers with a colour and no team identity.'),
  A('starting_compound_id', 'string; the compound fitted at lights out', `sim.tireCompound, ${SIM}:1262`),
  U('starting_tyre_set_id', 'string', 'The World has no tyre set inventory.'),
  A('start_distance_m', 'm; race distance at lights out, negative = behind the timing line', 'LapClock.startDistM, src/lib/sim/race-session.ts:256-316'),
  A('start_lateral_offset_m', 'm, + right of the centreline', 'sim.lateralOffsetM, src/lib/sim/simulator-car.ts:97'),
];

const RACE_CONTROL_COLUMNS: ColumnDef[] = [
  A('race_id', 'string', 'derived'),
  A('event_index', 'int; order in this table (time, then log before sampled)', 'counter'),
  A('elapsed_time_s', 's from lights out', 'AiFieldReport.raceControl[].atS, src/lib/sim/ai-opponents.ts:2114; sampled rows: field.timeS'),
  N('lap_number', 'int', 'The World log carries race time, not lap; mapping a time to a lap is a convention still open (LLD 5.5).'),
  U('state', 'string', 'The World has no safety car, VSC, red flag or flag state machine (src/lib/sim/overtaking-rules.ts:13).'),
  A('source', "string: 'world_log' (the World's own message list) or 'sampled_internal_state' (read from the private yellowS by this exporter)", 'derived'),
  A('kind', 'string; the World message kind, or yellow_hazard_zone_start / yellow_hazard_zone_end', 'AiFieldReport.raceControl[].kind, src/lib/sim/ai-opponents.ts:2114'),
  A('text', 'string; the World message text, or a note for sampled rows', 'AiFieldReport.raceControl[].text, src/lib/sim/ai-opponents.ts:2114'),
  A('detail', 'string; the World message detail', 'AiFieldReport.raceControl[].detail, src/lib/sim/ai-opponents.ts:2114', 'the World message has no detail line, or the row is sampled'),
  A('lap_distance_m', 'm; lap distance of the first hazard, sampled rows only', 'yellowS, src/lib/sim/ai-opponents.ts:1854-1864', 'only rows sampled from the yellow hazard list carry a lap distance'),
];

const WEATHER_COLUMNS: ColumnDef[] = [
  A('race_id', 'string', 'derived'),
  A('weather_state_id', 'string', 'derived: wx-0'),
  A('elapsed_time_s', 's; the state holds from lights out (the clock is frozen)', 'constant: the state is read once at lights out'),
  A('lap_number', 'int; the state holds from lap 1', 'constant: the state is read once at lights out'),
  A('weather', 'string; configured preset', 'SessionConditions.weather, src/lib/sim/weather.ts:118-123'),
  A('time_of_day', 'string; configured', 'SessionConditions.timeOfDay, src/lib/sim/weather.ts:118-123'),
  A('time_scale', 'x; configured clock speed-up, 0 = frozen', 'SessionConditions.timeScale, src/lib/sim/weather.ts:118-123'),
  A('weather_seed', 'int; configured', 'SessionConditions.seed, src/lib/sim/weather.ts:118-123'),
  A('air_temperature_c', 'degC; observed at lights out', 'env.weather.ambientC, src/lib/sim/weather.ts:558'),
  A('track_temperature_c', 'degC; observed at lights out', 'env.weather.trackTempC, src/lib/sim/weather.ts:559'),
  A('humidity_fraction', '0..1 = env.weather.humidityPct / 100', 'env.weather.humidityPct, src/lib/sim/weather.ts:561'),
  A('wind_speed_mps', 'm/s = env.weather.windSpeedKmh / 3.6', 'env.weather.windSpeedKmh, src/lib/sim/weather.ts:563'),
  A('wind_direction_rad', 'rad = env.weather.windDirectionDeg x pi / 180; the reference axis is the World own', 'env.weather.windDirectionDeg, src/lib/sim/weather.ts:564'),
  A('rain_intensity_fraction', '0..1, env.weather.rainIntensity', 'env.weather.rainIntensity, src/lib/sim/weather.ts:556'),
  A('cloud_cover_fraction', '0..1, env.weather.cloudCover', 'env.weather.cloudCover, src/lib/sim/weather.ts:556'),
  A('observed_changed_during_race', 'bool; true if any observed field differs between lights out and the end of the race', 'derived'),
];

const NO_PIT = 'The pinned World has no pit lane, pit stops or tyre sets; the table is empty.';
const PITS_COLUMNS: ColumnDef[] = [
  'race_id string',
  'driver_id string',
  'stop_number int',
  'lap_number int',
  'pit_entry_time_s s',
  'pit_exit_time_s s',
  'pit_lane_s s',
  'stationary_s s',
  'pit_loss_s s',
  'compound_before_id string',
  'compound_after_id string',
  'tyre_set_id_before string',
  'tyre_set_id_after string',
  'track_state_at_entry string',
].map((d) => U(d.split(' ')[0], d.split(' ')[1], NO_PIT));

// ---- Unit conversions, each applied once, here. The World reports psi, percent, mm and km/h; the contract is SI.
/** Pa per psi (exact by definition of the pound-force and the inch) */
const PA_PER_PSI = 6894.757293168;
const MM_PER_M = 1000;
const KMH_PER_MPS = 3.6;
const WORLD_G = 9.81; // the World's own constant, F12026CarSim.ts:95; telemetry stores accelerations as a / 9.81

// ---- Trace sampling statements, one per kind of column
const SAMPLING_STATE =
  'Field-update sample: read after a field update (120 Hz, one sample every steps_per_sample updates) of state that the 2 kHz force loop and the 500 Hz controllers updated. It cannot reconstruct the 2 kHz or 500 Hz history between samples.';
const SAMPLING_FILTERED = `${SAMPLING_STATE} The value is already low-passed by the World (20 Hz).`;
const SAMPLING_COUNTER =
  'Energy counter: read at every 120 Hz field update (all of them, not only the sampled ones) and written at the sample. The store-side counters change at 2 kHz sub-steps; a sample cannot reconstruct that history.';
const SAMPLING_KEY = 'Key of the sample row: not a measured quantity.';

/** What of VehiclePhysics.WheelState (src/lib/sim/f12026-car/VehiclePhysics.ts:441-457) the exporter reads */
type WheelView = readonly { surfaceTempC: number; coreTempC: number; wear: number }[];
interface EnergyAcc {
  /** The World per-lap counters in J (null if the car has none) */
  lapDeployJ: number | null;
  lapHarvestJ: number | null;
  /** Session cumulative store-side energy in J, accumulated by this exporter from counter deltas */
  sessDeployJ: number | null;
  sessHarvestJ: number | null;
  /** Largest DC-bus power (W) over the field updates since the last emitted sample (rules-on runs only) */
  busPeakDeployW: number;
  busPeakHarvestW: number;
}
interface TraceCtx {
  sim: SimulatorCar;
  tel: SimulatorCar['telemetry'];
  elapsedS: number;
  lapNumber: number;
  lapDistanceM: number;
  cumDistanceM: number;
  sampleIndex: number;
  raceId: string;
  driverId: string;
  /** Orientation of the body from worldQuaternion: yaw, pitch, roll (rad); computed once per sample */
  att: { yaw: number; pitch: number; roll: number };
  energy: EnergyAcc;
  /** The vehicle's per-wheel state (unrounded), FL FR RL RR; null for a car sim without one */
  wheels: WheelView | null;
}
interface TraceColumn extends ColumnDef {
  get: (c: TraceCtx) => Cell;
  sampling: string;
}
const T = (def: ColumnDef, get: (c: TraceCtx) => Cell, sampling = SAMPLING_STATE): TraceColumn => ({ ...def, get, sampling });
const TEL = 'src/types/f1.ts';

/** The fixed trace columns, in the contract's order (contracts/jsonschema/v1/trace_row.schema.json); `channels` is separate */
const TRACE_COLUMNS: TraceColumn[] = [
  T(A('race_id', 'string', 'derived'), (c) => c.raceId, SAMPLING_KEY),
  T(A('driver_id', 'string', 'driver code'), (c) => c.driverId, SAMPLING_KEY),
  T(A('sample_index', 'int, 0-based per driver', 'counter'), (c) => c.sampleIndex, SAMPLING_KEY),
  T(A('elapsed_time_s', 's from lights out', 'field.timeS, src/lib/sim/ai-opponents.ts (get timeS)'), (c) => c.elapsedS),
  T(A('lap_number', 'int, 1-based', 'LapClock.lapsDone + 1'), (c) => c.lapNumber),
  T(A('distance_m', 'm along the reference line from the timing line, resets at each crossing; negative on the grid in lap 1', 'LapClock.distM - lapsDone * L, src/lib/sim/race-session.ts:256-316'), (c) => c.lapDistanceM),
  T(A('cumulative_distance_m', 'm, race distance from the timing line, never reset; negative on the grid', 'LapClock.distM, src/lib/sim/race-session.ts:256-316'), (c) => c.cumDistanceM),
  T(A('speed_mps', 'm/s, signed along the car forward axis (slightly negative while the World holds a car on the grid)', `telemetry.speedMs, ${TEL}:333`), (c) => c.tel.speedMs),
  T(A('x_m', 'm, World frame (Three.js, y up)', `sim.worldPosition.x, ${SIM}:2328`), (c) => c.sim.worldPosition.x),
  T(A('y_m', 'm, World frame, up', `sim.worldPosition.y, ${SIM}:2328`), (c) => c.sim.worldPosition.y),
  T(A('z_m', 'm, World frame', `sim.worldPosition.z, ${SIM}:2328`), (c) => c.sim.worldPosition.z),
  T(A('yaw_rad', 'rad, atan2(forward.x, forward.z)', `sim.worldQuaternion, ${SIM}:2329`), (c) => c.att.yaw),
  T(A('roll_rad', 'rad, + = right side down', `sim.worldQuaternion, ${SIM}:2329 (sim.rollRad is a constant 0, ${SIM}:756)`), (c) => c.att.roll),
  T(A('pitch_rad', 'rad, + = nose up', `sim.worldQuaternion, ${SIM}:2329 (sim.pitchRad is a constant 0, ${SIM}:755)`), (c) => c.att.pitch),
  T(A('longitudinal_accel_mps2', 'm/s^2, + forward', `telemetry.longitudinalG * 9.81, ${SIM}:2534`), (c) => c.tel.longitudinalG * WORLD_G),
  T(A('lateral_accel_mps2', 'm/s^2, + toward the car right', `telemetry.lateralG * 9.81, ${SIM}:2535`), (c) => c.tel.lateralG * WORLD_G),
  T(A('vertical_accel_mps2', 'm/s^2, specific force along the body up axis (9.81 at rest), not coordinate acceleration', `telemetry.chassisVerticalG * 9.81, ${SIM}:2537`, 'the World telemetry has no chassis vertical value for the car'), (c) => (c.tel.chassisVerticalG === undefined ? null : c.tel.chassisVerticalG * WORLD_G), SAMPLING_FILTERED),
  T(A('throttle_fraction', '0..1', `telemetry.throttle, ${SIM}:2530`), (c) => c.tel.throttle),
  T(A('brake_fraction', '0..1', `telemetry.brake, ${SIM}:2531`), (c) => c.tel.brake),
  T(A('steering_input', '-1..1, + = right; the autopilot steering command over full lock', `telemetry.steering, ${SIM}:2533`), (c) => c.tel.steering),
  T(A('gear', 'int, -1 R, 0 N, 1..8', `telemetry.gear, ${SIM}:2529`), (c) => c.tel.gear),
  T(A('engine_rpm', 'rpm, integer', `telemetry.rpm, ${SIM}:2528`), (c) => c.tel.rpm),
  T(A('mguk_power_kw', 'kW signed as the World records it: + deploy, - harvest', `telemetry.mgukPowerKw, ${SIM}:2552`), (c) => c.tel.mgukPowerKw),
  T(A('ers_deploy_kw', 'kW >= 0, = max(mguk_power_kw, 0) (the split rule, applied by this exporter)', 'split rule applied to telemetry.mgukPowerKw'), (c) => Math.max(0, c.tel.mgukPowerKw)),
  T(A('ers_harvest_kw', 'kW >= 0, = max(-mguk_power_kw, 0) (the split rule, applied by this exporter)', 'split rule applied to telemetry.mgukPowerKw'), (c) => Math.max(0, -c.tel.mgukPowerKw)),
  T(A('energy_store_mj', 'MJ, the energy store content', `sim.ersEnergyJ / 1e6, ${SIM}:1162`), (c) => c.sim.ersEnergyJ / 1e6),
  T(A('aero_mode', 'string, X_MODE | Z_MODE', `telemetry.activeAeroMode, ${SIM}:2541`), (c) => c.tel.activeAeroMode),
];

/** A typed resource channel (contracts/jsonschema/v1/resource_channel.schema.json) with how to read it */
interface ChannelDef {
  name: string;
  scope: 'vehicle' | 'tyre';
  wheel: (typeof CORNERS)[number] | null;
  zone: string | null;
  unit: string;
  sign: string;
  definition: string;
  timeBasis: 'instantaneous' | 'mean_over_sample_interval' | 'max_over_sample_interval' | 'cumulative_since_start' | 'per_lap';
  sampling: string;
  validity: { min: number | null; max: number | null; condition: string | null };
  source: string;
  /** Unavailable channels are declared and null */
  unavailable?: { status: Status; reason: string };
  get: (c: TraceCtx) => number | null;
}
const WHEEL_NAME: Record<(typeof CORNERS)[number], string> = { fl: 'front-left', fr: 'front-right', rl: 'rear-left', rr: 'rear-right' };
const tyreChannels = (
  base: string,
  unit: string,
  what: (w: string) => string,
  source: string,
  get: (c: TraceCtx, i: number) => number | null,
  validity: ChannelDef['validity'] = { min: null, max: null, condition: null },
  zones: (string | null)[] = [null]
): ChannelDef[] =>
  CORNERS.flatMap((w, i) =>
    zones.map((zone, zi) => ({
      name: zones.length === 1 ? `${base}_${w}` : `${base}_${w}_${zi + 1}`,
      scope: 'tyre' as const,
      wheel: w,
      zone,
      unit,
      sign: 'not signed',
      definition: `${what(WHEEL_NAME[w])}${zone === null ? '' : `, ${zone}`}`,
      timeBasis: 'instantaneous' as const,
      sampling: SAMPLING_STATE,
      validity,
      source,
      get: (c: TraceCtx) => get(c, zi === 0 && zones.length === 1 ? i : i * 3 + zi),
    }))
  );
const ERS_NO_COUNTERS = 'This car has no store-side energy counters (only the F12026 car sim exposes VehiclePhysics.lapDeployJ and lapHarvestJ).';
const counter = (name: string, what: string, timeBasis: ChannelDef['timeBasis'], pick: (e: EnergyAcc) => number | null): ChannelDef => ({
  name,
  scope: 'vehicle',
  wheel: null,
  zone: null,
  unit: 'MJ',
  sign: 'not signed; a non-negative energy counted on the store side of the MGU-K',
  definition: what,
  timeBasis,
  sampling: SAMPLING_COUNTER,
  validity: { min: 0, max: null, condition: null },
  source: 'VehiclePhysics.lapDeployJ / lapHarvestJ, src/lib/sim/f12026-car/VehiclePhysics.ts:974-975 and :3423-3439',
  get: (c) => {
    const v = pick(c.energy);
    return v === null ? null : v / 1e6;
  },
});

const CHANNELS: ChannelDef[] = [
  {
    name: 'fuel_mass_kg',
    scope: 'vehicle',
    wheel: null,
    zone: null,
    unit: 'kg',
    sign: 'not signed',
    definition: 'Fuel mass in the tank (2 decimals as the World reports it).',
    timeBasis: 'instantaneous',
    sampling: SAMPLING_STATE,
    validity: { min: 0, max: null, condition: null },
    source: `telemetry.fuelKg, ${SIM}:2571`,
    get: (c) => c.tel.fuelKg,
  },
  {
    name: 'lateral_offset_m',
    scope: 'vehicle',
    wheel: null,
    zone: null,
    unit: 'm',
    sign: '+ right of the centreline',
    definition: 'Lateral offset of the car from the track centreline.',
    timeBasis: 'instantaneous',
    sampling: SAMPLING_STATE,
    validity: { min: null, max: null, condition: null },
    source: 'sim.lateralOffsetM, src/lib/sim/simulator-car.ts:97',
    get: (c) => c.sim.lateralOffsetM,
  },
  counter('lap_deploy_mj', 'Energy drawn from the store by deployment since the last timing-line reset (the World lapDeployJ); resets at the timing line.', 'per_lap', (e) => e.lapDeployJ),
  counter('lap_harvest_mj', 'Energy put into the store by harvest since the last timing-line reset (the World lapHarvestJ); resets at the timing line.', 'per_lap', (e) => e.lapHarvestJ),
  counter('session_deploy_mj', 'Cumulative store-side deployed energy since lights out: the sum of positive steps of lap_deploy_mj, accumulated by this exporter at every field update, taking a drop of the counter as the reset at the line. Excludes what was drawn between the last update before and the line itself (at most one 1/120 s step), so it is a lower bound across a line crossing.', 'cumulative_since_start', (e) => e.sessDeployJ),
  counter('session_harvest_mj', 'Cumulative store-side harvested energy since lights out, accumulated like session_deploy_mj (same lower-bound note).', 'cumulative_since_start', (e) => e.sessHarvestJ),
  ...tyreChannels('tyre_temp_c', 'degC', (w) => `Tyre temperature of the ${w} tyre as the World telemetry reports it: round(0.6 x surface temperature + 0.4 x core temperature), whole degrees (F12026CarSim.ts:2580). See tyre_surface_temp_c_* and tyre_core_temp_c_* for the unrounded values.`, `telemetry.tireTempsC, ${SIM}:2580`, (c, i) => c.tel.tireTempsC[i], undefined, ['blended']),
  ...tyreChannels(
    'tyre_band_temp_c',
    'degC',
    (w) => `Tread-band surface temperature of the ${w} tyre as the World telemetry reports it: the band temperature rounded to whole degrees (F12026CarSim.ts:2582-2586)`,
    `telemetry.tireBandTempsC, ${SIM}:2582-2586`,
    (c, i) => c.tel.tireBandTempsC?.[Math.floor(i / 3)]?.[i % 3] ?? null,
    undefined,
    ['band 1 (left seen from behind)', 'band 2 (middle)', 'band 3 (right)']
  ),
  ...tyreChannels('tyre_pressure_pa', 'Pa', (w) => `Gauge pressure of the ${w} tyre = telemetry psi x ${PA_PER_PSI} Pa/psi (the World reports psi gauge with 1 decimal)`, `telemetry.tirePressuresPsi, ${SIM}:2591`, (c, i) => (c.tel.tirePressuresPsi?.[i] === undefined ? null : c.tel.tirePressuresPsi[i] * PA_PER_PSI), { min: 0, max: null, condition: null }),
  ...tyreChannels('tyre_wear_fraction', '1', (w) => `Wear of the ${w} tyre as the World telemetry reports it: round(wear x 100) percent, divided by 100 here, so quantised to 0.01 (F12026CarSim.ts:2581). See tyre_wear_unrounded_fraction_* for the unrounded value.`, `telemetry.tireWearPct, ${SIM}:2581`, (c, i) => c.tel.tireWearPct[i] / 100, { min: 0, max: 1, condition: null }),
  // The vehicle's own wheel state, unrounded (read-only; VehiclePhysics.ts WheelState surfaceTempC, coreTempC, wear)
  ...tyreChannels('tyre_surface_temp_c', 'degC', (w) => `Surface temperature of the ${w} tyre: the tread-band temperatures weighted by their contact shares, unrounded (VehiclePhysics.ts:3719)`, 'WheelState.surfaceTempC, src/lib/sim/f12026-car/VehiclePhysics.ts:441 (updated at :3719)', (c, i) => c.wheels?.[i]?.surfaceTempC ?? null, undefined, ['surface']),
  ...tyreChannels('tyre_core_temp_c', 'degC', (w) => `Core (carcass) temperature of the ${w} tyre: the mean of the three band core temperatures, unrounded (VehiclePhysics.ts:3720)`, 'WheelState.coreTempC, src/lib/sim/f12026-car/VehiclePhysics.ts:443 (updated at :3720)', (c, i) => c.wheels?.[i]?.coreTempC ?? null, undefined, ['core']),
  ...tyreChannels('tyre_wear_unrounded_fraction', '1', (w) => `Wear of the ${w} tyre, 0 new to 1 worn out, unrounded (VehiclePhysics.ts:3727-3732)`, 'WheelState.wear, src/lib/sim/f12026-car/VehiclePhysics.ts:457 (updated at :3732)', (c, i) => c.wheels?.[i]?.wear ?? null, { min: 0, max: 1, condition: null }),
  ...tyreChannels('wheel_load_n', 'N', (w) => `Vertical load on the ${w} wheel (integer newtons)`, `telemetry.wheelLoadsN, ${SIM}:2576`, (c, i) => c.tel.wheelLoadsN[i]),
  ...tyreChannels('suspension_travel_m', 'm', (w) => `Suspension travel at the ${w} corner, + = compression = telemetry mm / ${MM_PER_M}`, `telemetry.suspensionTravelMm, ${SIM}:2578`, (c, i) => c.tel.suspensionTravelMm[i] / MM_PER_M),
];

// ====================================================================================================================
// Canonical JSON (the same form as race-canonical.ts: keys sorted recursively, no whitespace). Needed so race.json is
// byte-identical to race-canonical's.
// ====================================================================================================================

function canonicalJson(value: unknown, path = '$'): string {
  if (value === null) return 'null';
  switch (typeof value) {
    case 'string':
    case 'boolean':
      return JSON.stringify(value);
    case 'number':
      if (!Number.isFinite(value)) throw new Error(`canonical JSON: ${path} is ${value}; JSON cannot hold it`);
      return JSON.stringify(value);
    case 'object': {
      if (Array.isArray(value)) return `[${value.map((v, i) => canonicalJson(v === undefined ? null : v, `${path}[${i}]`)).join(',')}]`;
      const o = value as Record<string, unknown>;
      const parts: string[] = [];
      for (const k of Object.keys(o).sort()) {
        if (o[k] === undefined) continue;
        parts.push(`${JSON.stringify(k)}:${canonicalJson(o[k], `${path}.${k}`)}`);
      }
      return `{${parts.join(',')}}`;
    }
    default:
      throw new Error(`canonical JSON: ${path} is a ${typeof value}`);
  }
}

// ====================================================================================================================
// Arguments
// ====================================================================================================================

const CAR_KINDS = ['lc26', 'f12026-car', 'amg-gt3', 'liana', 'mtr-496r', 'lc-lmdh', 'nissan-r33-jgtc', 'nissan-r32-jtcc'] as const;
type CarKind = (typeof CAR_KINDS)[number];
const DAMAGE_LEVELS = ['off', 'reduced', 'full'] as const;
type Damage = (typeof DAMAGE_LEVELS)[number];
const ALLOWED = ['track', 'car', 'laps', 'cars', 'seed', 'damage', 'out-dir', 'trace-hz', 'trace-format', 'request-hash', 'double-read', 'rules-profile', 'bus-peak-reset', 'race-events', 'race-events-file', 'pit-plan', 'test-stall', 'progress-laps', 'traffic-safety', 'field', 'wreck-recovery', 'pit-repair', 'repair-tyres', 'blue-flags', 'racecraft', 'racecraft-file', 'diag-tick-log', 'diag-tick-until-s', 'diag-events', 'diag-stop-s', 'diag-solo', 'diag-no-car-contact'] as const;

function fail(message: string): never {
  console.error(`race-export: ${message}`);
  console.error(`usage: race-export.ts [--track ID] [--car ${CAR_KINDS.join('|')}] [--laps N] [--cars N] [--seed S] [--damage ${DAMAGE_LEVELS.join('|')}] --out-dir DIR [--trace-hz HZ] [--trace-format objects|arrays] [--request-hash sha256:HEX] [--rules-profile off|rules_2026_v1] [--race-events off|scripted|random] [--race-events-file EVENTS.json (with scripted)] [--pit-plan FILE] [--traffic-safety on|off] [--field FILE] [--wreck-recovery on|off] [--pit-repair on|off (needs --pit-plan)] [--repair-tyres repair_only|repair_plus_tyres (needs --pit-repair on; default repair_only)] [--blue-flags on|off] [--racecraft on|off] [--racecraft-file FILE (needs --racecraft on; replaces config/world/racecraft_defaults.json)]`);
  process.exit(2);
}

function parseArgs(argv: string[]): Record<(typeof ALLOWED)[number], string | undefined> {
  const out: Record<string, string | undefined> = {};
  for (let i = 0; i < argv.length; i += 2) {
    const token = argv[i];
    const name = token.startsWith('--') ? token.slice(2) : '';
    if (!(ALLOWED as readonly string[]).includes(name)) fail(`unknown argument ${token}`);
    if (name in out) fail(`--${name} given twice`);
    const v = argv[i + 1];
    if (v === undefined || v.startsWith('--')) fail(`--${name} needs a value`);
    out[name] = v;
  }
  return out as Record<(typeof ALLOWED)[number], string | undefined>;
}

const callerCwd = process.cwd();
const a = parseArgs(process.argv.slice(2));
if (!a['out-dir']) fail('--out-dir is required');
const outDir = resolve(callerCwd, a['out-dir']);
if (existsSync(outDir) && readdirSync(outDir).length > 0) fail(`--out-dir ${a['out-dir']} is not empty (this exporter never overwrites or deletes)`);

const trackId = a.track ?? DEFAULT_TRACK_ID;
if (!/^[a-z0-9_]+$/.test(trackId)) fail(`--track ${trackId} is not a track id`);
const carKind = (a.car ?? 'lc26') as CarKind;
if (!(CAR_KINDS as readonly string[]).includes(carKind)) fail(`unknown --car ${carKind}`);
const damage = (a.damage ?? 'reduced') as Damage;
if (!(DAMAGE_LEVELS as readonly string[]).includes(damage)) fail(`unknown --damage ${damage}`);
const intArg = (name: string, v: string | undefined, fallback: number, min: number, max: number): number => {
  if (v === undefined) return fallback;
  if (!/^\d+$/.test(v)) fail(`--${name} ${v} is not a non-negative integer`);
  const n = Number(v);
  if (n < min || n > max) fail(`--${name} ${v} is outside ${min}..${max}`);
  return n;
};
const laps = intArg('laps', a.laps, 5, 1, 1000);
const nCars = Math.max(1, Math.min(12, intArg('cars', a.cars, 5, 1, 1_000_000)));
const seed = intArg('seed', a.seed, 1, 0, 2 ** 32 - 1);

const FIELD_HZ = 120; // 1 / DT below: the rate at which the field update runs
const traceHzRequested = a['trace-hz'] === undefined ? FIELD_HZ : Number(a['trace-hz']);
if (!Number.isFinite(traceHzRequested) || traceHzRequested <= 0 || traceHzRequested > FIELD_HZ) fail(`--trace-hz ${a['trace-hz']} is outside (0, ${FIELD_HZ}]`);
/** Physics steps (field updates) between trace samples */
const STEPS_PER_SAMPLE = Math.max(1, Math.round(FIELD_HZ / traceHzRequested));
const traceHzActual = FIELD_HZ / STEPS_PER_SAMPLE;
const traceFormat = (a['trace-format'] ?? 'arrays') as 'objects' | 'arrays';
if (traceFormat !== 'objects' && traceFormat !== 'arrays') fail(`--trace-format ${a['trace-format']} is not objects or arrays`);
const requestHash = a['request-hash'] ?? null;
if (requestHash !== null && !/^sha256:[0-9a-f]{64}$/.test(requestHash)) fail(`--request-hash ${requestHash} is not sha256:<64 hex>`);
/** Test hook (verify-race-export.ts): read every sampled value and the private field views a second time in each frame, and fail if the two reads differ. Changes no output. */
const doubleRead = a['double-read'] === '1';
if (a['double-read'] !== undefined && a['double-read'] !== '1') fail(`--double-read ${a['double-read']} is not 1`);

/**
 * `off` is today's World (stock profile, no hook, store-side counters, race hashes identical to race-canonical).
 * `rules_2026_v1` is the derived profile of rules-profile.ts with the W2 hooks installed on every car: counters at the DC bus.
 */
const rulesProfileName = a['rules-profile'] ?? 'off';
if (rulesProfileName !== 'off' && rulesProfileName !== 'rules_2026_v1') fail(`--rules-profile ${rulesProfileName} is not off or rules_2026_v1`);
const rulesOn = rulesProfileName === 'rules_2026_v1';
if (rulesOn && carKind !== 'f12026-car') fail('--rules-profile rules_2026_v1 needs --car f12026-car (only that car has the ERS hooks)');
/** Test hook: with `0` the DC-bus peak read-out is never reset; the race must be identical either way (the reset writes only an audit field) */
const busPeakReset = a['bus-peak-reset'] !== '0';
if (a['bus-peak-reset'] !== undefined && a['bus-peak-reset'] !== '0' && a['bus-peak-reset'] !== '1') fail(`--bus-peak-reset ${a['bus-peak-reset']} is not 0 or 1`);

const WORLD_ROOT = resolve(__dirname, '..', '..');
process.chdir(WORLD_ROOT);
const rulesProfile = rulesOn ? loadRulesProfile() : null;
const trackFile = `public/tracks/${trackId}/track_data.json`;
if (!existsSync(trackFile)) fail(`no track ${trackId} (${trackFile} is missing)`);

// Fixed by race-headless's defaults (the same as race-canonical.ts)
const SKILL = 70;
const weather = 'clear' as const;
const gridOrder = 'pace' as const;
const DT = 1 / 120;

// ====================================================================================================================
// The race (race-canonical.ts's glue, with the read-only sampler added after each field.update)
// ====================================================================================================================

setActiveTrack(trackId, JSON.parse(readFileSync(trackFile, 'utf8')) as RawTrackJson);
const track: BuiltTrackData = getActiveTrackData(1200);
const root = carKind === 'lc26' && !lc26OnRigidBody() ? null : loadGlbGeometry(`public${track.meshUrl}`);

function makeTemplate(): SimulatorCar {
  if (carKind === 'amg-gt3') return createAmgGt3Sim(track, root);
  if (carKind === 'liana') return createSuzukiLianaSim(track, root);
  if (carKind === 'mtr-496r') return createMtr496rSim(track, root);
  if (carKind === 'f12026-car') return new F12026CarSim(track, root, rulesProfile?.profile);
  if (carKind !== 'lc26') return vehicleModelSpec(carKind).createSim(track, root);
  return vehicleModelSpec('lc26').createSim(track, root);
}

/**
 * `--field FILE` (default: none): the drivers of a field file (config/world/field_2026.json, schema parc.world-field-json/1) in grid order replace the
 * 5 upstream drivers plus the made-up ones below. Without the flag `drivers` is unchanged and every output is byte-identical.
 */
const fieldArg = a['field'];
let fieldDrivers: AiDriverDef[] | null = null;
let fieldSha = '';
if (fieldArg !== undefined) {
  const fieldPath = resolve(__dirname, '..', '..', '..', fieldArg);
  if (!existsSync(fieldPath)) fail(`--field ${fieldArg} does not exist`);
  const fieldBytes = readFileSync(fieldPath);
  fieldSha = createHash('sha256').update(fieldBytes).digest('hex');
  const doc = JSON.parse(fieldBytes.toString('utf8')) as { schema?: string; drivers?: Array<{ code?: unknown; teamColorHex?: unknown; pace?: unknown; aggression?: unknown; consistencyBias?: unknown }> };
  if (doc.schema !== 'parc.world-field-json/1' || !Array.isArray(doc.drivers)) fail(`--field ${fieldArg} is not a parc.world-field-json/1 file`);
  const listed = doc.drivers as NonNullable<typeof doc.drivers>;
  if (listed.length < nCars) fail(`--field ${fieldArg} lists ${listed.length} drivers, --cars is ${nCars}`);
  const seen = new Set<string>();
  fieldDrivers = listed.slice(0, nCars).map((d, i) => {
    const bad = (what: string): never => fail(`--field ${fieldArg} driver ${i}: ${what}`);
    if (typeof d.code !== 'string' || !/^[A-Za-z0-9_]+$/.test(d.code) || seen.has(d.code)) bad('code is missing, not a safe file name or repeated');
    seen.add(d.code as string);
    if (typeof d.pace !== 'number' || !(d.pace > 0.5 && d.pace < 1.1)) bad('pace must be a number in (0.5, 1.1)');
    if (typeof d.aggression !== 'number' || !(d.aggression >= -1 && d.aggression <= 1)) bad('aggression must be a number in [-1, 1]');
    if (typeof d.consistencyBias !== 'number' || !(d.consistencyBias >= -0.1 && d.consistencyBias <= 0.1)) bad('consistencyBias must be a number in [-0.1, 0.1]');
    if (typeof d.teamColorHex !== 'string' || !/^#[0-9a-fA-F]{6}$/.test(d.teamColorHex)) bad('teamColorHex must be #rrggbb');
    return { code: d.code as string, teamColorHex: d.teamColorHex as string, pace: d.pace as number, aggression: d.aggression as number, consistencyBias: d.consistencyBias as number };
  });
}
/** `--traffic-safety on|off` (default off): the per-car speed caps of traffic-safety.ts on top of the World's own traffic rules */
const trafficArg = a['traffic-safety'] ?? 'off';
if (trafficArg !== 'on' && trafficArg !== 'off') fail(`--traffic-safety ${trafficArg} is not on or off`);
const trafficOn = trafficArg === 'on';
/** `--wreck-recovery on|off` (default off): a retired car the World has not taken away is removed from the track after `marshal_clear_s` (traffic_safety_defaults.json) and traffic-safety stops treating it as a hazard then */
const recoveryArg = a['wreck-recovery'] ?? 'off';
if (recoveryArg !== 'on' && recoveryArg !== 'off') fail(`--wreck-recovery ${recoveryArg} is not on or off`);
const recoveryOn = recoveryArg === 'on';
/** `--pit-repair on|off` (default off): an unscheduled abstract stop that repairs a heavily damaged, slow car (pit-repair.ts; needs --pit-plan) */
const repairArg = a['pit-repair'] ?? 'off';
if (repairArg !== 'on' && repairArg !== 'off') fail(`--pit-repair ${repairArg} is not on or off`);
if (repairArg === 'on' && a['pit-plan'] === undefined) fail('--pit-repair on needs --pit-plan');
const repairOn = repairArg === 'on';
/** `--repair-tyres repair_only|repair_plus_tyres` (default repair_only, config/world/pit_repair_defaults.json): whether a repair stop also fits a fresh set; a puncture forces a change either way */
const repairTyresArg = a['repair-tyres'];
if (repairTyresArg !== undefined && !REPAIR_TYRES.includes(repairTyresArg as RepairTyres)) fail(`--repair-tyres ${repairTyresArg} is not ${REPAIR_TYRES.join(' or ')}`);
if (repairTyresArg !== undefined && !repairOn) fail('--repair-tyres needs --pit-repair on');
const repairTuning = repairOn ? loadPitRepairTuning(undefined, repairTyresArg as RepairTyres | undefined) : null;
/** `--blue-flags on|off` (default off): a lapped car is flagged and gently held below the lapping car's speed on a straight (blue-flag.ts; config/world/blue_flag_defaults.json, ASSUMED) */
const blueArg = a['blue-flags'] ?? 'off';
if (blueArg !== 'on' && blueArg !== 'off') fail(`--blue-flags ${blueArg} is not on or off`);
const blueOn = blueArg === 'on';
const blueTuning = blueOn ? loadBlueFlagTuning() : null;
const blueSha = blueOn ? createHash('sha256').update(readFileSync(BLUE_FLAG_JSON)).digest('hex') : '';
/** `--racecraft on|off` (default off): the AI's following distance and overtake willingness, set through the World's own `AiFieldOptions.racecraft` (racecraft-tuning.ts; config/world/racecraft_defaults.json, ASSUMED). No World file is edited */
const racecraftArg = a['racecraft'] ?? 'off';
if (racecraftArg !== 'on' && racecraftArg !== 'off') fail(`--racecraft ${racecraftArg} is not on or off`);
const racecraftOn = racecraftArg === 'on';
/** `--racecraft-file FILE` (default: none, the file above): the knob file that replaces racecraft_defaults.json. Its sha256 goes in the manifest like the default's */
const racecraftFileArg = a['racecraft-file'];
if (racecraftFileArg !== undefined && !racecraftOn) fail('--racecraft-file needs --racecraft on');
const racecraftPath = racecraftFileArg === undefined ? RACECRAFT_JSON : resolve(callerCwd, racecraftFileArg);
if (racecraftFileArg !== undefined && !existsSync(racecraftPath)) fail(`--racecraft-file ${racecraftFileArg} does not exist`);
const racecraftParams = racecraftOn ? loadRacecraftTuning(racecraftPath) : null;
const racecraftSha = racecraftOn ? createHash('sha256').update(readFileSync(racecraftPath)).digest('hex') : '';
/** W3 root-cause diagnostics (diag-w3rc.ts): null unless a --diag-* flag is given */
let diagOpts: DiagOptions | null = null;
try {
  diagOpts = parseDiagOptions(a);
} catch (e) {
  fail((e as Error).message);
}

function drivers(n: number): AiDriverDef[] {
  if (fieldDrivers) return fieldDrivers.slice(0, n);
  const out = AI_DRIVERS.slice(0, n);
  const palette = ['#52e252', '#ff87bc', '#6692ff', '#ffd700', '#c0c0c0', '#00a19c', '#9b0000'];
  for (let i = out.length; i < n; i++) {
    out.push({ code: `A${String(i + 1).padStart(2, '0')}`, teamColorHex: palette[i % palette.length], pace: 0.947 - 0.007 * (i - 4), aggression: ((i * 37) % 10) / 10 - 0.5 });
  }
  return out;
}

const upstream = JSON.parse(readFileSync('UPSTREAM.json', 'utf8')) as { pinned_sha: string };
const L = track.totalLengthM;
// ---- W3 S1 race events: off (default, today's World, every output byte-identical), scripted (a fixed event list) or random (seeded stream race_control)
const raceEventsMode = a['race-events'] ?? 'off';
if (raceEventsMode !== 'off' && raceEventsMode !== 'scripted' && raceEventsMode !== 'random') fail(`--race-events ${raceEventsMode} is not off, scripted or random`);
const raceEventsOn = raceEventsMode !== 'off';
let raceEventsRun: RaceControlRun | null = null;
let raceEventsSectorEnds: number[] = [];
if (raceEventsOn) {
  const rawTrack = JSON.parse(readFileSync(trackFile, 'utf8')) as { sectors: { endS: number }[]; pitLane?: { entryS: number } };
  raceEventsSectorEnds = rawTrack.sectors.map((x) => x.endS);
  const rcDefaults = loadRaceControlDefaults();
  const base = { trackLengthM: L, raceLaps: laps, scPitEntryS: rawTrack.pitLane?.entryS ?? L - 254, detectionLineS: null, defaults: rcDefaults };
  // scripted default: one VSC at lap 2 (needs 3 laps) and one safety car at lap 4 (needs 6 laps), one hold lap each
  const scripted: RaceEvent[] = [];
  if (laps >= 3) scripted.push({ kind: 'vsc', atLap: 2, atLapFraction: 0.4, holdLaps: 1, note: 'scripted' });
  if (laps >= 6) scripted.push({ kind: 'sc', atLap: 4, atLapFraction: 0.3, holdLaps: 1, note: 'scripted' });
  let fileEvents: RaceEvent[] | null = null;
  if (a['race-events-file'] !== undefined) {
    if (raceEventsMode !== 'scripted') fail('--race-events-file needs --race-events scripted');
    const doc = JSON.parse(readFileSync(resolve(callerCwd, a['race-events-file']), 'utf8')) as { schema?: string; events?: RaceEvent[] };
    if (doc.schema !== 'parc.race-events/1' || !Array.isArray(doc.events)) fail('--race-events-file must be {"schema": "parc.race-events/1", "events": [...]}');
    fileEvents = doc.events as RaceEvent[];
  }
  raceEventsRun = { ...base, events: fileEvents ?? (raceEventsMode === 'scripted' ? scripted : generateRandomEvents(seed, base)) };
}
// ---- W3 S2 pit plan: off (default, byte-identical) or a validated plan file; an illegal plan is refused with the reason, never repaired
const pitPlanArg = a['pit-plan'];
const pitOn = pitPlanArg !== undefined;
let pitPlanSha = '';
let pitPlans: ReadonlyMap<string, CarPlan> | null = null;
const pitDefaults = pitOn ? loadPitDefaults() : null;
const pitRules = pitDefaults ? tyreRulesFromDefaults(pitDefaults as unknown as Record<string, number>) : null;
if (pitOn && pitDefaults && pitRules) {
  const planFile = resolve(callerCwd, pitPlanArg as string);
  if (!existsSync(planFile)) fail(`--pit-plan ${pitPlanArg} does not exist`);
  const planText = readFileSync(planFile, 'utf8');
  pitPlanSha = createHash('sha256').update(planText).digest('hex');
  try {
    pitPlans = validatePlan(JSON.parse(planText) as RawPlan, drivers(nCars).map((d) => d.code), pitRules, laps);
  } catch (e) {
    if (e instanceof PitPlanRefusal) fail(e.message);
    throw e;
  }
}
/** Test hook (verify-race-export.ts), CODE:SECONDS: at that race time the car is brought to a permanent halt with the World's own control (brake held, as a wrecked car), without marking it retired, so the stuck-car net must act */
const testStall = a['test-stall'] === undefined ? null : { code: (a['test-stall'] as string).split(':')[0], atS: Number((a['test-stall'] as string).split(':')[1]) };
if (testStall !== null && !(testStall.atS >= 0)) fail(`--test-stall ${a['test-stall']} is not CODE:SECONDS`);
/** Progress line to stderr every N leader laps (laps, race time, cars still running, stuck cars); changes no output file */
const progressLaps = a['progress-laps'] === undefined ? 0 : Number(a['progress-laps']);
if (!Number.isInteger(progressLaps) || progressLaps < 0) fail(`--progress-laps ${a['progress-laps']} is not a non-negative integer`);
let progressLastLap = 0;
const raceId = `w-${createHash('sha256').update(canonicalJson({ commit: upstream.pinned_sha, track: trackId, car: carKind, laps, cars: nCars, seed, damage, ...(rulesProfile ? { rules_profile: rulesProfile.id, rules_car_config_sha256: rulesProfile.configSha256 } : {}), ...(raceEventsOn ? { race_events: raceEventsMode } : {}), ...(pitOn ? { pit_plan_sha256: pitPlanSha } : {}), ...(fieldDrivers ? { field_sha256: fieldSha } : {}), ...(trafficOn ? { traffic_safety: 'on' } : {}), ...(recoveryOn ? { wreck_recovery: 'on' } : {}), ...(repairOn ? { pit_repair: 'on', repair_tyres: repairTuning?.repairTyres } : {}), ...(blueOn ? { blue_flags: 'on', blue_flag_sha256: blueSha } : {}), ...(racecraftOn ? { racecraft: 'on', racecraft_sha256: racecraftSha } : {}) })).digest('hex').slice(0, 16)}`;
const WEATHER_STATE_ID = 'wx-0';

const template = makeTemplate();
/** Only the F12026 car sim has the store-side energy counters (VehiclePhysics.lapDeployJ / lapHarvestJ) and the ERS config the manifest records */
const ersAvailable = template instanceof F12026CarSim;

// ---- Energy counting point. The counters lap_*_mj and session_*_mj mean different things in the two profiles, so the manifest declares it.
const COUNTING_POINT: 'store' | 'dc_bus' = rulesProfile ? 'dc_bus' : 'store';
if (rulesProfile) {
  const bus = rulesProfile.facts;
  const motorDeploy = bus.ers_motor_deploy_efficiency_fraction as number;
  const motorHarvest = bus.ers_motor_harvest_efficiency_fraction as number;
  for (const ch of CHANNELS) {
    if (!/^(lap|session)_(deploy|harvest)_mj$/.test(ch.name)) continue;
    const what: Record<string, string> = {
      lap_deploy_mj: 'Deploy energy counted at the DC bus since the last timing-line reset (the World lapDeployJ with the ersBus hook): the sum of P / motorDeployEfficiency x dt; resets at the timing line.',
      lap_harvest_mj: 'Recharge energy counted at the DC bus since the last timing-line reset (the World lapHarvestJ with the ersBus hook, C5.2.10): the sum of P x motorHarvestEfficiency x dt, counting the whole amount offered even when the store is full; resets at the timing line.',
      session_deploy_mj: 'Cumulative DC-bus deploy energy since lights out: the sum of positive steps of lap_deploy_mj accumulated by this exporter at every field update (a lower bound across a line crossing, as in conventions 0.1).',
      session_harvest_mj: 'Cumulative DC-bus recharge energy since lights out: the sum of positive steps of lap_harvest_mj accumulated at every field update (a lower bound across a line crossing).',
    };
    ch.definition = what[ch.name];
    ch.sign = 'not signed; a non-negative energy counted at the DC bus between the MGU-K and the store (counting point dc_bus)';
  }
  const vehicleOf = (c: TraceCtx): F12026CarSim['vehicle'] | null => (c.sim instanceof F12026CarSim ? c.sim.vehicle : null);
  const busChannel = (name: string, unit: string, sign: string, definition: string, timeBasis: ChannelDef['timeBasis'], sampling: string, source: string, get: (c: TraceCtx) => number | null, min: number | null): ChannelDef => ({
    name, scope: 'vehicle', wheel: null, zone: null, unit, sign, definition, timeBasis, sampling, validity: { min, max: null, condition: null }, source, get,
  });
  CHANNELS.push(
    busChannel('ers_dc_bus_power_kw', 'kW', '+ deploy (DC power out of the bus to the MGU-K), - harvest', 'DC-bus power at the sample instant, derived from the World shaft power telemetry.mgukPowerKw: deploy = shaft / motorDeployEfficiency, harvest = shaft x motorHarvestEfficiency (the assumed motor/store split). Judged against C5.2.7 and C5.2.8.', 'instantaneous', 'A field-update sample of a power that the 2 kHz force loop sets; it can miss the peak inside the interval (see ers_dc_bus_peak_deploy_kw).', `telemetry.mgukPowerKw (${SIM}:2552) and the rules profile split`, (c) => (c.tel.mgukPowerKw >= 0 ? c.tel.mgukPowerKw / motorDeploy : c.tel.mgukPowerKw * motorHarvest), null),
    busChannel('ers_dc_bus_peak_deploy_kw', 'kW', 'not signed', 'Largest DC-bus deploy power over the 0.5 ms force-loop sub-steps since the previous sample (the W2 hook read-out `busPeak.deployW`).', 'max_over_sample_interval', 'Read after every field update and reset there; the maximum over all field updates since the previous emitted row, so it sees the 2 kHz peaks a 10 Hz sample would miss.', 'VehiclePhysics.busPeak, src/lib/sim/f12026-car/VehiclePhysics.ts:1050 and :3490', (c) => c.energy.busPeakDeployW / 1000, 0),
    busChannel('ers_dc_bus_peak_harvest_kw', 'kW', 'not signed', 'Largest DC-bus harvest power over the force-loop sub-steps since the previous sample (`busPeak.harvestW`).', 'max_over_sample_interval', 'As ers_dc_bus_peak_deploy_kw.', 'VehiclePhysics.busPeak, src/lib/sim/f12026-car/VehiclePhysics.ts:1050 and :3497', (c) => c.energy.busPeakHarvestW / 1000, 0),
    busChannel('ers_overtake_extra_mj', 'MJ', 'not signed', 'The extra recharge allowance in force on this lap (the Overtake grant, C5.2.10 iii; counted as recharge in this profile): 0 or the World grant.', 'instantaneous', 'Read after the field update; it changes at the detection and at the line.', 'VehiclePhysics.extraDeployJ, src/lib/sim/f12026-car/VehiclePhysics.ts:1033', (c) => (vehicleOf(c)?.extraDeployJ ?? 0) / 1e6, 0),
    busChannel('ers_overtake_mode_active', '1', '1 while the PSH performance mode (the Overtake curve of C5.2.8 ii) is selected, else 0', 'Whether the Overtake cap curve applied at the sample (the hook selects it for mode PSH).', 'instantaneous', 'Read after the field update.', 'VehiclePhysics.performanceMode, src/lib/sim/f12026-car/VehiclePhysics.ts:977', (c) => (vehicleOf(c)?.performanceMode === 'PSH' ? 1 : 0), 0),
  );
}
const env = new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather });
/** Lap-position mask: true where the road is straight (|curvature| below `maxK` 1/m). One lookup per track sample; `track.samples[i].s` is the lap position */
function straightMask(maxK: number): (sM: number) => boolean {
  const n = track.samples.length;
  const flags = track.samples.map((p) => Math.abs(p.curvature) < maxK);
  return (sM) => flags[Math.min(n - 1, Math.floor((((sM % L) + L) % L) / L * n))];
}
// --diag-no-car-contact on: the World's car-to-car contact step is replaced by a no-op on its prototype (this process only)
if (diagOpts?.noCarContact) (AiOpponentField.prototype as unknown as { resolveContacts: () => void }).resolveContacts = () => {};
const field = new AiOpponentField(track, template, drivers(nCars), env, {
  skill: SKILL,
  seed,
  learning: false,
  spectate: true,
  trackId,
  gridOrder,
  damage,
  ...(racecraftParams ? { racecraft: racecraftParams } : {}),
});
field.raceLaps = laps;
field.startRace(true);
// Rules-on: the hooks go on every car after startRace (createAiPeerCar copies the profile, not hooks); a fresh C5.2.12 latch each
if (rulesProfile) for (const s of field.sims()) rulesProfile.install(s as F12026CarSim);
// W3 S1: the race-control hook (null by default); installed after startRace, read by the field before each traffic plan
const raceEventsHook = raceEventsRun ? createRaceEventsHook({ run: raceEventsRun, sectorEndsM: raceEventsSectorEnds, tuning: loadScTuning() }) : null;
const trafficTuning = trafficOn || recoveryOn ? loadTrafficSafetyTuning() : null;
const trafficHook = trafficOn && trafficTuning ? createTrafficSafety(trafficTuning, L, { wreckRecovery: recoveryOn }) : null;
// W3C blue flags: straight where the centreline curvature is below the tuning's limit (a mask over the track samples, built once)
const blueHook = blueTuning ? createBlueFlag(blueTuning, L, { mode: () => (raceEventsHook ? raceEventsHook.view().mode : 'GREEN'), straightAt: straightMask(blueTuning.straightCurvatureMaxPerM) }) : null;
let baseHook = raceEventsHook && trafficHook ? composeRaceEventsHooks(raceEventsHook, trafficHook) : (raceEventsHook ?? trafficHook);
if (blueHook) baseHook = baseHook ? composeRaceEventsHooks(baseHook, blueHook) : blueHook;
if (baseHook) field.raceEvents = baseHook;
// W3 S2: a marshal recovery must not be a free tyre set (the World's teleport resets wear); on whenever race events or pit stops are on
if (raceEventsOn || pitOn) (field as unknown as { recoveryKeepsTyres: boolean }).recoveryKeepsTyres = true;

// ---- Read-only views of existing state (bracket access to the field's private members; nothing is written)
interface FieldCarView {
  code: string;
  sim: SimulatorCar;
  clock: { distM: number; startDistM: number; lapsDone: number; finishTimeS: number | null };
  stats: { lapTimesMs: number[]; lapPositions: number[] };
  damage: { front: number; rear: number; left: number; right: number; suspension: number[]; punctured: boolean[]; terminal: boolean; level: string };
}
/**
 * THE ONE PLACE this exporter reads private members of the World. `AiOpponentField.cars` and `.yellowS` are private
 * (src/lib/sim/ai-opponents.ts) and the pinned commit (UPSTREAM.json pinned_sha 70b4bf7) has no public getter for the
 * per-car lap clock, stats and damage, nor for the yellow hazard list. Bracket access reads them without editing an
 * inherited file. This is version-specific: a different World commit may rename or restructure them, and the exporter
 * then throws here (shape check below) instead of exporting something else. Nothing is ever written through this view.
 */
function worldFieldView(f: AiOpponentField): { cars: FieldCarView[]; yellowS: readonly number[] } {
  const cars = f['cars'] as unknown as FieldCarView[];
  const yellow = f['yellowS'] as unknown as readonly number[];
  if (!Array.isArray(cars) || !Array.isArray(yellow)) throw new Error('race-export: the World field no longer has the private `cars` and `yellowS` arrays this exporter reads (pinned commit 70b4bf7); update worldFieldView');
  return { cars, yellowS: yellow };
}
/** The vehicle's per-wheel state, read only. `sim.vehicle` and `wheels` are public in the pinned World; they sit beside the private-field accessor so every read of World internals is in this block. */
function worldWheelView(sim: SimulatorCar): WheelView | null {
  return sim instanceof F12026CarSim ? sim.vehicle.wheels : null;
}
const fcars = worldFieldView(field).cars;
// --diag-solo CODE: after the start (every car's start is drawn by startRace), the other cars are removed and retired
const diag: W3RootCauseDiag | null = diagOpts ? new W3RootCauseDiag(diagOpts, track as never, L) : null;
if (diagOpts?.solo) {
  const solo = diagOpts.solo;
  if (!fcars.some((c) => c.code === solo)) fail(`--diag-solo ${solo} is not a car of this field`);
  for (const c of fcars) {
    if (c.code === solo) continue;
    (c as unknown as { removed: boolean; retired: boolean }).removed = true;
    (c as unknown as { removed: boolean; retired: boolean }).retired = true;
  }
}
const sims = field.sims();
if (sims.length !== nCars || fcars.length !== nCars) throw new Error('race-export: the field does not list one car per roster driver');
fcars.forEach((c, i) => {
  if (c.sim !== sims[i]) throw new Error('race-export: field cars and sims() disagree in order');
});

const finite = (v: number, what: string): number => {
  if (!Number.isFinite(v)) throw new Error(`race-export: ${what} is ${v}`);
  return v;
};

/** Unit vector of body axis (0 = +X left, 1 = +Y up, 2 = +Z forward) in the World frame, from the quaternion */
function bodyAxis(q: { x: number; y: number; z: number; w: number }, axis: 0 | 1 | 2): [number, number, number] {
  const v: [number, number, number] = axis === 0 ? [1, 0, 0] : axis === 1 ? [0, 1, 0] : [0, 0, 1];
  // t = 2 * cross(q.xyz, v); v' = v + w * t + cross(q.xyz, t)
  const tx = 2 * (q.y * v[2] - q.z * v[1]);
  const ty = 2 * (q.z * v[0] - q.x * v[2]);
  const tz = 2 * (q.x * v[1] - q.y * v[0]);
  return [v[0] + q.w * tx + (q.y * tz - q.z * ty), v[1] + q.w * ty + (q.z * tx - q.x * tz), v[2] + q.w * tz + (q.x * ty - q.y * tx)];
}
function attitude(q: { x: number; y: number; z: number; w: number }): { yaw: number; pitch: number; roll: number } {
  const f = bodyAxis(q, 2);
  const left = bodyAxis(q, 0);
  const clamp1 = (x: number) => Math.max(-1, Math.min(1, x));
  return { yaw: Math.atan2(f[0], f[2]), pitch: Math.asin(clamp1(f[1])), roll: Math.asin(clamp1(left[1])) };
}

// ---- Per-car capture state
interface CarCapture {
  lapsSeen: number;
  lapStartS: number;
  lapStartFuelKg: number;
  lapStartEnergyMj: number;
  prevSector: number;
  t2: number | null;
  t3: number | null;
  sampleIndex: number;
  crossS: number[];
  /** Store-side energy counters: the World's per-lap values at the previous field update, and the session sums built from their deltas */
  energy: EnergyAcc;
  fd: number;
  buf: string[];
  bufBytes: number;
  rows: number;
  tmpPath: string;
  finalPath: string;
}
/** The World's own store-side counters (VehiclePhysics.lapDeployJ / lapHarvestJ); only the F12026 car sim has them */
function ersCounters(sim: SimulatorCar): { lapDeployJ: number; lapHarvestJ: number } | null {
  if (!(sim instanceof F12026CarSim)) return null;
  return { lapDeployJ: sim.vehicle.lapDeployJ, lapHarvestJ: sim.vehicle.lapHarvestJ };
}
/**
 * Called at EVERY field update for every car (not only the sampled ones). The World resets both counters at the timing line, so a
 * fall in a counter is the reset and the new value is what was counted since it. Whatever was counted in the one field update
 * before the reset is not observable here, so the session sums are lower bounds across a line crossing (see the channel text).
 */
function accumulateEnergy(sim: SimulatorCar, e: EnergyAcc): void {
  const now = ersCounters(sim);
  if (now === null || e.lapDeployJ === null || e.lapHarvestJ === null || e.sessDeployJ === null || e.sessHarvestJ === null) return;
  e.sessDeployJ += now.lapDeployJ >= e.lapDeployJ ? now.lapDeployJ - e.lapDeployJ : now.lapDeployJ;
  e.sessHarvestJ += now.lapHarvestJ >= e.lapHarvestJ ? now.lapHarvestJ - e.lapHarvestJ : now.lapHarvestJ;
  e.lapDeployJ = now.lapDeployJ;
  e.lapHarvestJ = now.lapHarvestJ;
  const v = (sim as F12026CarSim).vehicle;
  if (v.ersBus) {
    e.busPeakDeployW = Math.max(e.busPeakDeployW, v.busPeak.deployW);
    e.busPeakHarvestW = Math.max(e.busPeakHarvestW, v.busPeak.harvestW);
    if (busPeakReset) {
      // the read-out field exists only for this audit and nothing in the physics reads it; --bus-peak-reset 0 proves the race is the same
      v.busPeak.deployW = 0;
      v.busPeak.harvestW = 0;
    }
  }
}
mkdirSync(join(outDir, 'traces'), { recursive: true });
const codeOk = (c: string) => /^[A-Za-z0-9_]+$/.test(c);
const cap: CarCapture[] = fcars.map((c) => {
  if (!codeOk(c.code)) throw new Error(`race-export: driver code ${c.code} is not a safe file name`);
  const finalPath = join(outDir, 'traces', `${c.code}.json`);
  const tmpPath = `${finalPath}.tmp`;
  const fd = openSync(tmpPath, 'wx');
  writeSync(fd, '[');
  return {
    lapsSeen: 0,
    lapStartS: 0,
    lapStartFuelKg: c.sim.telemetry.fuelKg,
    lapStartEnergyMj: c.sim.ersEnergyJ / 1e6,
    prevSector: c.sim.telemetry.currentSector,
    t2: null,
    t3: null,
    sampleIndex: 0,
    crossS: [],
    energy: ersCounters(c.sim) === null ? { lapDeployJ: null, lapHarvestJ: null, sessDeployJ: null, sessHarvestJ: null, busPeakDeployW: 0, busPeakHarvestW: 0 } : { lapDeployJ: 0, lapHarvestJ: 0, sessDeployJ: 0, sessHarvestJ: 0, busPeakDeployW: 0, busPeakHarvestW: 0 },
    fd,
    buf: [],
    bufBytes: 0,
    rows: 0,
    tmpPath,
    finalPath,
  };
});

interface LapRow extends Record<string, Cell> {}
const lapRows: LapRow[][] = fcars.map(() => []);
const sha = (s: string) => createHash('sha256').update(s).digest('hex');

function damageHash(c: FieldCarView): string {
  const d = c.damage;
  return sha(canonicalJson({ front: d.front, rear: d.rear, left: d.left, right: d.right, suspension: [...d.suspension], punctured: [...d.punctured], terminal: d.terminal, level: d.level }));
}

/** One trace row: the fixed columns in contract order, then one value per resource channel in the manifest order */
function traceRowText(c: TraceCtx): string {
  const names: string[] = [];
  const vals: Cell[] = [];
  for (const col of TRACE_COLUMNS) {
    const v = col.get(c);
    if (typeof v === 'number') finite(v, `${col.name} of ${c.driverId} at sample ${c.sampleIndex}`);
    names.push(col.name);
    vals.push(v);
  }
  for (const ch of CHANNELS) {
    const v = ch.unavailable ? null : ch.get(c);
    if (typeof v === 'number') finite(v, `${ch.name} of ${c.driverId} at sample ${c.sampleIndex}`);
    names.push(ch.name);
    vals.push(v);
  }
  if (traceFormat === 'arrays') return JSON.stringify(vals);
  return `{${names.map((n, i) => `${JSON.stringify(n)}:${JSON.stringify(vals[i])}`).join(',')}}`;
}

function pushTraceRow(k: number, text: string): void {
  const s = cap[k];
  s.buf.push(text);
  s.bufBytes += text.length;
  s.rows++;
  if (s.bufBytes > 1 << 20) flushTrace(k);
}
function flushTrace(k: number): void {
  const s = cap[k];
  if (s.buf.length === 0) return;
  // one row per line; a comma separates this chunk from the previous one
  writeSync(s.fd, (s.rows > s.buf.length ? ',\n' : '\n') + s.buf.join(',\n'));
  s.buf = [];
  s.bufBytes = 0;
}

// Weather at lights out, read once (env.update has not run yet)
const wx = env.weather;
const wxObserve = () => ({ ambient_c: wx.ambientC, track_temp_c: wx.trackTempC, humidity_pct: wx.humidityPct, wind_speed_kmh: wx.windSpeedKmh, wind_direction_deg: wx.windDirectionDeg, rain_intensity: wx.rainIntensity, cloud_cover: wx.cloudCover });
const wxStart = wxObserve();

// Grid, read once at lights out
// W3 S2: the pit controller (null without --pit-plan); the start sets go on before the grid is recorded
let pitCtl: PitController | null = null;
let pitCars: PitCarView[] = [];
if (pitOn && pitPlans && pitDefaults && pitRules) {
  pitCars = worldPitCars(field);
  const rawPit = JSON.parse(readFileSync(trackFile, 'utf8')) as { pitLane: { entryS: number; exitS: number } };
  const pitLaneKph = raceEventsHook ? raceEventsHook.view().laneSpeedKph : loadRaceControlDefaults().pitLaneSpeedLimitKph;
  pitCtl = new PitController(derivePitConfig({ totalLengthM: L, pitLane: rawPit.pitLane }, pitDefaults, pitLaneKph), { plans: pitPlans, rules: pitRules, raceLaps: laps, seed, ...(repairTuning ? { repair: repairTuning } : {}),
    exitPose: (sM: number) => {
      const sample = track.getSampleAtDistance(sM);
      return { x: sample.position.x, z: sample.position.z, yawRad: Math.atan2(sample.tangent.x, sample.tangent.z) };
    } });
  pitCtl.applyStartSets(pitCars);
}
const gridInfo = fcars.map((c) => ({ startDistM: c.clock.startDistM, startLateralM: c.sim.lateralOffsetM, compound: c.sim.tireCompound }));

const raceControlSampled: { at_s: number; kind: string; text: string; lap_distance_m: number | null }[] = [];
let hazardActive = false;

let t = 0;
let step = 0; // field updates since the first racing step
const limitS = 30 + laps * 180;
// W3 S2 safety net (found in the W3 gate run): the World ends a spectated race only when EVERY car has taken the flag, so one
// car that is wrecked (terminal damage, retired) or stuck for good would keep it running to the time limit. A car that stands
// still for more than STUCK_S of race time outside the pit lane is retired by the World's own retire path and recorded as a
// `stuck_car` finding; the race ends when every car has finished or is retired.
const STUCK_S = 120;
interface RetirableCar { retired: boolean; retiredAtS: number | null; removed: boolean; control?: { retire?: () => void } | null }
const stuckAcc = new Map<string, number>();
const retiredSeenAtS = new Map<string, number>(); // wreck recovery only
const marshalCleared: { driver_id: string; t_s: number; lap_distance_m: number; speed_mps: number }[] = []; // wreck recovery only
const stuckCars: { driver_id: string; t_s: number; lap_number: number; lap_distance_m: number; speed_mps: number; action: string }[] = [];
/** repair report only: a 10 Hz in-memory proximity series (never written; the trace files are not re-read) */
const prox: ProximitySeries | null = repairOn ? { t: [], dist: fcars.map(() => []), x: fcars.map(() => []), z: fcars.map(() => []), active: fcars.map(() => []) } : null;
const raceOver = (): boolean => fcars.every((c) => c.clock.finishTimeS !== null || (c as unknown as RetirableCar).retired);
while (field.phase !== 'finished' && t < limitS && !(field.phase !== 'lights' && raceOver()) && !diag?.stopReached(field.timeS)) {
  // W3 S2: the abstract pit stop acts on the cars before the frame (it is not a reader)
  if (testStall !== null && field.phase !== 'lights' && field.timeS >= testStall.atS) {
    const v = fcars.find((c) => c.code === testStall.code) as unknown as { control?: { retire?: () => void } | null } | undefined;
    v?.control?.retire?.();
  }
  if (pitCtl && field.phase !== 'lights') pitCtl.beforeFrame(field.timeS, pitCars, raceEventsHook ? raceEventsHook.view() : null);
  env.update(DT, field.sims());
  field.update(DT);
  t += DT;

  // ---- Sampler: reads only, after the update ----
  if (field.phase === 'lights') continue;
  // W3 root-cause diagnostics (off unless a --diag-* flag is given): reads only
  diag?.onStep(field as unknown as Parameters<W3RootCauseDiag['onStep']>[0], fcars as unknown as Parameters<W3RootCauseDiag['onStep']>[1]);
  if (progressLaps > 0) {
    const leaderLap = Math.max(...fcars.map((c) => c.clock.lapsDone)) + 1;
    if (leaderLap !== progressLastLap && (leaderLap - 1) % progressLaps === 0 && leaderLap > 1) {
      progressLastLap = leaderLap;
      const running = fcars.filter((c) => c.clock.finishTimeS === null && !(c as unknown as RetirableCar).retired).length;
      console.error(`progress: leader on lap ${Math.min(leaderLap, laps)} of ${laps}, race time ${field.timeS.toFixed(0)} s, ${running}/${fcars.length} cars running, ${stuckCars.length} stuck_car finding(s)${stuckCars.length ? ': ' + stuckCars.map((x) => x.driver_id).join(',') : ''}`);
    }
  }
  for (const car of fcars) {
    const r = car as unknown as RetirableCar;
    if (car.clock.finishTimeS !== null || r.retired || r.removed) {
      stuckAcc.delete(car.code);
      continue;
    }
    const still = Math.abs(car.sim.vxMs) < 0.5 ? (stuckAcc.get(car.code) ?? 0) + DT : 0;
    stuckAcc.set(car.code, still);
    if (still > STUCK_S) {
      stuckCars.push({ driver_id: car.code, t_s: field.timeS, lap_number: car.clock.lapsDone + 1, lap_distance_m: car.sim.sMeters, speed_mps: car.sim.vxMs, action: 'retired by the exporter safety net (stationary for more than 120 s of race time outside the pit lane)' });
      r.retired = true;
      r.retiredAtS = field.timeS;
      r.control?.retire?.();
      stuckAcc.delete(car.code);
    }
  }
  // Wreck recovery (off by default): the marshals take a retired car the World has not removed off the track after marshal_clear_s
  // (the World does it itself after 20 s only for a car with damage that has stopped; a car retired by the net above, or still rolling, would stay)
  if (recoveryOn && trafficTuning) {
    for (const car of fcars) {
      const r = car as unknown as RetirableCar;
      if (r.retired && !retiredSeenAtS.has(car.code)) retiredSeenAtS.set(car.code, r.retiredAtS ?? field.timeS);
      if (r.retired && !r.removed && field.timeS - (retiredSeenAtS.get(car.code) as number) > trafficTuning.marshalClearS) {
        r.removed = true;
        marshalCleared.push({ driver_id: car.code, t_s: field.timeS, lap_distance_m: car.sim.sMeters, speed_mps: car.sim.vxMs });
      }
    }
  }
  const elapsedS = field.timeS;
  step++;
  const hazard = worldFieldView(field).yellowS.length > 0;
  if (hazard !== hazardActive) {
    raceControlSampled.push({
      at_s: elapsedS,
      kind: hazard ? 'yellow_hazard_zone_start' : 'yellow_hazard_zone_end',
      text: hazard ? 'A hazard on or by the road puts a yellow zone on the AI field (internal state; the World posts no message for it in a spectated race)' : 'No hazard zone is active',
      lap_distance_m: hazard ? worldFieldView(field).yellowS[0] : null,
    });
    hazardActive = hazard;
  }
  if (prox && step % STEPS_PER_SAMPLE === 0) {
    prox.t.push(elapsedS);
    for (let k = 0; k < fcars.length; k++) {
      const c = fcars[k] as unknown as RetirableCar & { sim: { worldPosition: { x: number; z: number } }; clock: { distM: number; finishTimeS: number | null } };
      prox.dist[k].push(c.clock.distM);
      prox.x[k].push(c.sim.worldPosition.x);
      prox.z[k].push(c.sim.worldPosition.z);
      prox.active[k].push(!c.removed && !c.retired && c.clock.finishTimeS === null ? 1 : 0);
    }
  }
  for (let k = 0; k < fcars.length; k++) {
    const car = fcars[k];
    const sim = car.sim;
    const tel = sim.telemetry;
    const s = cap[k];
    accumulateEnergy(sim, s.energy);
    // sector boundaries (first entry to sector 2 and 3 within the lap)
    if (tel.currentSector !== s.prevSector) {
      if (tel.currentSector === 2 && s.t2 === null) s.t2 = elapsedS;
      if (tel.currentSector === 3 && s.t3 === null) s.t3 = elapsedS;
      s.prevSector = tel.currentSector;
    }
    // a line crossing the World counted this step
    const done = car.clock.lapsDone;
    if (done > s.lapsSeen) {
      const lapIdx = done - 1;
      const lapTimeMs = car.stats.lapTimesMs[lapIdx];
      const pos = car.stats.lapPositions[lapIdx];
      if (done !== s.lapsSeen + 1 || lapTimeMs === undefined || pos === undefined) throw new Error('race-export: lap bookkeeping out of step with the World');
      const sec1 = s.t2 === null ? null : s.t2 - s.lapStartS;
      const sec2 = s.t2 === null || s.t3 === null ? null : s.t3 - s.t2;
      const sec3 = s.t3 === null ? null : elapsedS - s.t3;
      const endEnergyMj = sim.ersEnergyJ / 1e6;
      lapRows[k].push({
        race_id: raceId,
        driver_id: car.code,
        lap_number: done,
        lap_time_s: lapTimeMs / 1000,
        sector_1_s: sec1,
        sector_2_s: sec2,
        sector_3_s: sec3,
        compound_id: sim.tireCompound,
        tyre_set_id: null,
        tyre_age_laps: null,
        fuel_mass_kg: s.lapStartFuelKg,
        energy_start_mj: s.lapStartEnergyMj,
        energy_end_mj: endEnergyMj,
        position: pos,
        track_state: null,
        pit_in: null,
        pit_out: null,
        damage_state_hash: damageHash(car),
        weather_state_id: WEATHER_STATE_ID,
        stint_number: null,
        is_wet: weather !== 'clear',
        lap_end_elapsed_s: elapsedS,
        fuel_end_kg: tel.fuelKg,
      });
      s.crossS.push(elapsedS);
      s.lapsSeen = done;
      s.lapStartS = elapsedS;
      s.lapStartFuelKg = tel.fuelKg;
      s.lapStartEnergyMj = endEnergyMj;
      s.t2 = null;
      s.t3 = null;
    }
    // trace sample (until the car takes the flag)
    if (step % STEPS_PER_SAMPLE === 0 && car.clock.finishTimeS === null) {
      const lapsDone = car.clock.lapsDone;
      const ctx: TraceCtx = {
        sim,
        tel,
        elapsedS,
        lapNumber: lapsDone + 1,
        lapDistanceM: car.clock.distM - lapsDone * L,
        cumDistanceM: car.clock.distM,
        sampleIndex: s.sampleIndex++,
        raceId,
        driverId: car.code,
        att: attitude(sim.worldQuaternion),
        energy: s.energy,
        wheels: worldWheelView(sim),
      };
      const text = traceRowText(ctx);
      pushTraceRow(k, text);
      s.energy.busPeakDeployW = 0;
      s.energy.busPeakHarvestW = 0;
    }
    if (doubleRead) {
      // Read everything a second time in the same frame; the reads must agree and must change nothing (the race hash proves the latter)
      const again = worldFieldView(field);
      if (again.cars !== fcars) throw new Error('race-export: the field cars array changed identity');
      const ctx2: TraceCtx = {
        sim,
        tel,
        elapsedS,
        lapNumber: car.clock.lapsDone + 1,
        lapDistanceM: car.clock.distM - car.clock.lapsDone * L,
        cumDistanceM: car.clock.distM,
        sampleIndex: s.sampleIndex,
        raceId,
        driverId: car.code,
        att: attitude(sim.worldQuaternion),
        energy: s.energy,
        wheels: worldWheelView(sim),
      };
      if (traceRowText(ctx2) !== traceRowText(ctx2)) throw new Error('race-export: two reads of the same frame differ');
    }
  }
}
if (rulesProfile) {
  for (const sim of field.sims()) if (!rulesProfile.carriesProfile(sim as F12026CarSim)) throw new Error('race-export: a field car lost the rules profile hooks or config during the race');
}
const wxEnd = wxObserve();
const report = field.report();
for (let k = 0; k < cap.length; k++) {
  flushTrace(k);
  writeSync(cap[k].fd, cap[k].rows > 0 ? '\n]\n' : ']\n');
  closeSync(cap[k].fd);
  renameSync(cap[k].tmpPath, cap[k].finalPath);
}

// ====================================================================================================================
// race.json: byte for byte what race-canonical.ts writes for the same inputs
// ====================================================================================================================

const raceDoc = {
  schema_version: RACE_CANONICAL_SCHEMA,
  world_commit: upstream.pinned_sha,
  inputs: {
    track: trackId,
    car: carKind,
    laps,
    cars: nCars,
    seed,
    damage,
    learning: false,
    tuning_id: report.tuningSources,
    skill: SKILL,
    weather,
    grid_order: gridOrder,
    lc26_on_rigid_body: lc26OnRigidBody(),
    step_s: DT,
    track_length_m: L,
  },
  final_order: [...report.cars].sort((x, y) => x.position - y.position).map((c) => c.code),
  sim_end_time_s: t,
  finished: field.phase === 'finished' || raceOver(),
  cars: report.cars.map((c, i) => {
    const sim = sims[i];
    const tel = sim.telemetry;
    const s = c.stats;
    return {
      code: c.code,
      grid_position: c.gridPos,
      position: c.position,
      retired: c.retired,
      race_time_s: c.finishTimeS,
      best_lap_ms: c.bestLapMs,
      lap_times_ms: s.lapTimesMs,
      lap_positions: s.lapPositions,
      penalty_s: c.penaltyS,
      damage: c.damage,
      incidents: {
        off_tracks: s.offTracks,
        barrier_hits: s.wallHits,
        stuck_recoveries: s.stuckRecoveries,
        contacts: s.contacts,
        mistakes: s.mistakes,
        spins: s.spins,
        marshal_recoveries: s.marshalRecoveries,
        passes: s.passes,
      },
      end_state: {
        distance_m: c.distM,
        lap_position_m: sim.sMeters,
        lateral_offset_m: sim.lateralOffsetM,
        speed_ms: tel.speedMs,
        gear: tel.gear,
        tyre_compound: sim.tireCompound,
        tyre_wear_pct: [...tel.tireWearPct],
        tyre_temp_c: [...tel.tireTempsC],
        fuel_kg: tel.fuelKg,
        battery_pct: tel.ersBatteryPercent,
        ers_energy_j: sim.ersEnergyJ,
      },
    };
  }),
  race_control: report.raceControl.map((m) => ({ kind: m.kind, text: m.text, detail: m.detail, at_s: m.atS })),
  not_tracked: ['pit_stops', 'tyre_changes'],
};

// ====================================================================================================================
// The tables
// ====================================================================================================================

const codes = fcars.map((c) => c.code);
const lapsTable: LapRow[] = lapRows.flat().sort((x, y) => (x.lap_number as number) - (y.lap_number as number) || codes.indexOf(x.driver_id as string) - codes.indexOf(y.driver_id as string));

// intervals: for each lap line, the order of crossing times
const intervalsTable: Record<string, Cell>[] = [];
const maxLap = Math.max(0, ...cap.map((s) => s.crossS.length));
for (let lap = 1; lap <= maxLap; lap++) {
  const crossed = cap.map((s, k) => ({ k, T: s.crossS[lap - 1] })).filter((x) => x.T !== undefined);
  crossed.sort((p, q) => p.T - q.T || p.k - q.k);
  crossed.forEach((x, i) => {
    intervalsTable.push({
      race_id: raceId,
      driver_id: codes[x.k],
      lap_number: lap,
      position: i + 1,
      gap_ahead_s: i === 0 ? null : x.T - crossed[i - 1].T,
      gap_leader_s: x.T - crossed[0].T,
      elapsed_time_s: x.T,
    });
  });
}

const gridTable = report.cars.map((c, k) => ({
  race_id: raceId,
  driver_id: c.code,
  grid_position: c.gridPos,
  team_id: null,
  starting_compound_id: gridInfo[k].compound,
  starting_tyre_set_id: null,
  start_distance_m: gridInfo[k].startDistM,
  start_lateral_offset_m: gridInfo[k].startLateralM,
}));

const rcRows: Record<string, Cell>[] = [
  ...report.raceControl.map((m) => ({ at_s: m.atS, source: 'world_log', kind: m.kind, text: m.text, detail: m.detail ?? null, lap_distance_m: null as number | null })),
  ...raceControlSampled.map((m) => ({ at_s: m.at_s, source: 'sampled_internal_state', kind: m.kind, text: m.text, detail: null, lap_distance_m: m.lap_distance_m })),
];
const raceControlTable = rcRows
  .map((r, i) => ({ r, i }))
  .sort((p, q) => (p.r.at_s as number) - (q.r.at_s as number) || p.i - q.i)
  .map((x, seq) => ({
    race_id: raceId,
    event_index: seq,
    elapsed_time_s: x.r.at_s,
    lap_number: null,
    state: null,
    source: x.r.source,
    kind: x.r.kind,
    text: x.r.text,
    detail: x.r.detail,
    lap_distance_m: x.r.lap_distance_m,
  }));

// ---- W3 S1: the machine's rows join the World's own (re-indexed in time order); laps get their track_state label
let raceControlOut: Record<string, Cell>[] = raceControlTable;
if (raceEventsHook) {
  const machineRows = raceControlRows(raceId, raceEventsHook.log(), L) as unknown as Record<string, Cell>[];
  raceControlOut = [...raceControlTable.map((r, i) => ({ r, i, m: 0 })), ...machineRows.map((r, i) => ({ r, i, m: 1 }))]
    .sort((p, q) => (p.r.elapsed_time_s as number) - (q.r.elapsed_time_s as number) || p.m - q.m || p.i - q.i)
    .map((x, seq) => ({ ...x.r, event_index: seq }));
  const perLap = trackStatePerLap(raceEventsHook.log(), laps);
  for (const row of lapsTable) row.track_state = perLap[(row.lap_number as number) - 1]?.track_state ?? 'green';
}
const weatherChanged = JSON.stringify(wxStart) !== JSON.stringify(wxEnd);
const weatherTable = [
  {
    race_id: raceId,
    weather_state_id: WEATHER_STATE_ID,
    elapsed_time_s: 0,
    lap_number: 1,
    weather,
    time_of_day: DEFAULT_SESSION_CONDITIONS.timeOfDay,
    time_scale: DEFAULT_SESSION_CONDITIONS.timeScale,
    weather_seed: DEFAULT_SESSION_CONDITIONS.seed,
    air_temperature_c: wxStart.ambient_c,
    track_temperature_c: wxStart.track_temp_c,
    humidity_fraction: wxStart.humidity_pct / 100,
    wind_speed_mps: wxStart.wind_speed_kmh / KMH_PER_MPS,
    wind_direction_rad: (wxStart.wind_direction_deg * Math.PI) / 180,
    rain_intensity_fraction: wxStart.rain_intensity,
    cloud_cover_fraction: wxStart.cloud_cover,
    observed_changed_during_race: weatherChanged,
  },
];
const pitsTable: Record<string, Cell>[] = [];
// W3 S2: pit rows, the tyre-set columns of laps, and the full pit document (frozen state, counterfactual, legality)
let pitsDoc: Record<string, unknown> | null = null;
if (pitCtl && pitRules) {
  const ctl = pitCtl;
  const stateName = (m: string): string => (m === 'RESTART' ? 'sc' : m.toLowerCase());
  for (const r of ctl.records) {
    pitsTable.push({
      race_id: raceId, driver_id: r.car, stop_number: r.stop_index + 1, lap_number: r.lap_entry, pit_entry_time_s: r.t_entry_s, pit_exit_time_s: r.t_release_s,
      pit_lane_s: r.lane_time_s, stationary_s: r.stationary_s, pit_loss_s: r.loss.total_s, compound_before_id: ctl.specOf(r.set_out) ?? null, compound_after_id: r.spec_in,
      tyre_set_id_before: r.set_out, tyre_set_id_after: r.set_in, track_state_at_entry: stateName(r.mode_at_entry),
    });
  }
  for (const row of lapsTable) {
    const code = row.driver_id as string;
    const lap = row.lap_number as number;
    const stops = ctl.records.filter((r) => r.car === code).sort((x, y) => x.lap_entry - y.lap_entry);
    const done = stops.filter((r) => r.lap_entry < lap);
    row.tyre_set_id = done.length ? done[done.length - 1].set_in : (pitPlans?.get(code)?.startSet ?? null);
    row.tyre_age_laps = lap - (done.length ? done[done.length - 1].lap_entry : 0);
    row.pit_in = stops.some((r) => r.lap_entry === lap);
    row.pit_out = stops.some((r) => r.lap_entry + 1 === lap);
    row.stint_number = done.length + 1;
  }
  const finishedBy = new Map(fcars.map((c) => [c.code, c.clock.finishTimeS !== null] as [string, boolean]));
  pitsDoc = buildPitsJson({
    track: trackId, cfg: ctl.cfg, controller: ctl, legality: legalityAfterRace(ctl.setHistory, finishedBy, pitRules),
    assumed: { stationary_s: 'ASSUMED 2.5 s', merge_headway_s: 'ASSUMED 1.0 s', max_merge_hold_s: 'ASSUMED 30 s, owner confirmed', service_box_lane_fraction: 'ASSUMED 0.5', tyre_sets: 'FIA B6.2.4 / B6.3.4 / B6.3.6, SOURCED_UNVERIFIED', ...(repairOn ? { damage_repair: 'ASSUMED (config/world/pit_repair_defaults.json): an unscheduled stop repairs the wings and bodywork of a heavily damaged, slow car (suspension is not repaired; a puncture forces a tyre change), stationary 10 s; tyre policy ' + (repairTuning?.repairTyres ?? '') } : {}) },
  });
  pitsDoc.defaults_file_sha256 = (JSON.parse(readFileSync(PIT_DEFAULTS_JSON, 'utf8')) as { yaml_sha256: string }).yaml_sha256;
  pitsDoc.plan_sha256 = pitPlanSha;
  pitsDoc.race_laps = laps;
}

// ====================================================================================================================
// Writing: every file once, deterministic bytes, no paths or clocks
// ====================================================================================================================

const written: { rel: string; sha: string; bytes: number; rows: number | null }[] = [];

function sha256File(path: string): { sha: string; bytes: number } {
  const h = createHash('sha256');
  const fd = openSync(path, 'r');
  try {
    const chunk = Buffer.allocUnsafe(1 << 20);
    const size = fstatSync(fd).size;
    let pos = 0;
    while (pos < size) {
      const n = require('node:fs').readSync(fd, chunk, 0, chunk.length, pos) as number;
      if (n <= 0) break;
      h.update(chunk.subarray(0, n));
      pos += n;
    }
    return { sha: h.digest('hex'), bytes: size };
  } finally {
    closeSync(fd);
  }
}
const record = (rel: string, rows: number | null) => {
  const { sha: hex, bytes } = sha256File(join(outDir, rel));
  written.push({ rel, sha: hex, bytes, rows });
};
function writeText(rel: string, text: string, rows: number | null): void {
  const path = join(outDir, rel);
  const tmp = `${path}.tmp`;
  writeFileSync(tmp, text, { flag: 'wx' });
  renameSync(tmp, path);
  record(rel, rows);
}
function checkFinite(v: unknown, path: string): void {
  if (typeof v === 'number' && !Number.isFinite(v)) throw new Error(`race-export: ${path} is ${v}`);
}
const rowsText = (cols: ColumnDef[], rows: Record<string, Cell>[], name: string): string => {
  const lines = rows.map((r, i) => {
    const o: Record<string, Cell> = {};
    for (const c of cols) {
      const v = r[c.name];
      if (v === undefined) throw new Error(`race-export: ${name} row ${i} has no ${c.name}`);
      checkFinite(v, `${name}[${i}].${c.name}`);
      if (c.status !== 'available' && v !== null) throw new Error(`race-export: ${name}.${c.name} is declared ${c.status} but holds ${v}`);
      o[c.name] = v;
    }
    return JSON.stringify(o);
  });
  return lines.length === 0 ? '[]\n' : `[\n${lines.join(',\n')}\n]\n`;
};

writeText('race.json', canonicalJson(raceDoc), null);
// W3 S1: with race events on, race_control.state and laps.track_state are available (they stay unavailable and null otherwise)
const rcColumns = raceEventsHook ? RACE_CONTROL_COLUMNS.map((c) => (c.name === 'state' ? A('state', 'string; the flag state entered: green, vsc, sc (also the restart window), chequered; null on the World\'s own rows', 'race-control machine (world/scripts/parc/race-control.ts)', 'World log and sampled rows carry no machine state') : c.name === 'lap_number' ? A('lap_number', 'int; the leader lap (1-based) of a machine row; null on the World\'s own rows', 'race-control machine', 'World log and sampled rows carry no lap number (LLD 5.5 convention still open)') : c)) : RACE_CONTROL_COLUMNS;
const PIT_LAP_COLUMNS: Record<string, ColumnDef> = {
  tyre_set_id: A('tyre_set_id', 'string; the tyre set the car ran this lap on (plan inventory H1..H2, M1..M3, S1..S8)', 'pit plan, world/scripts/parc/pit-stop.ts'),
  tyre_age_laps: A('tyre_age_laps', 'laps; 1 on the first lap of a set, counting this lap (an in-lap counts)', 'pit plan, derived from the stops'),
  pit_in: A('pit_in', 'bool; the lap ended at pit entry (C5.2.2: the lap ends at the entry line)', 'pit controller'),
  pit_out: A('pit_out', 'bool; the lap that started at the pit exit placement', 'pit controller'),
  stint_number: A('stint_number', 'int, 1-based; 1 + the stops made before this lap', 'pit controller'),
};
const lapsColumnsBase = pitOn ? LAPS_COLUMNS.map((c) => PIT_LAP_COLUMNS[c.name] ?? c) : LAPS_COLUMNS;
const pitsColumns = pitOn
  ? PITS_COLUMNS.map((c) => (c.name === 'pit_loss_s' ? A('pit_loss_s', 's; entry-to-rejoin time minus the same car time over the same s interval on a matched no-stop lap (local counterfactual)', 'pit controller (pits.json in pit_stops.json has the method)', 'no matched lap to measure against') : A(c.name, 'see pit_stops.json', 'pit controller')))
  : PITS_COLUMNS;
const lapsColumns = raceEventsHook ? lapsColumnsBase.map((c) => (c.name === 'track_state' ? A('track_state', 'string; the most restrictive race-control state in the driver\'s lap number taken as the leader lap (green < vsc < sc < chequered); LLD 5.5 proposal', 'race-control machine, trackStatePerLap') : c)) : LAPS_COLUMNS;
const tables: [string, ColumnDef[], Record<string, Cell>[]][] = [
  ['laps', lapsColumns, lapsTable],
  ['grid', GRID_COLUMNS, gridTable],
  ['intervals', INTERVALS_COLUMNS, intervalsTable],
  ['race_control', rcColumns, raceControlOut],
  ['weather', WEATHER_COLUMNS, weatherTable],
  ['pits', pitsColumns, pitsTable],
];
for (const [name, cols, rows] of tables) writeText(`${name}.json`, rowsText(cols, rows, name), rows.length);
for (const s of cap) record(relative(outDir, s.finalPath), s.rows);
// W3 S1: everything the independent race-control audit needs that the tables do not hold (the manifest takes scalars only)
if (raceEventsHook && raceEventsRun) {
  writeText(
    'race_control_params.json',
    canonicalJson({
      mode: raceEventsMode,
      events: raceEventsRun.events,
      race_laps: laps,
      sector_ends_m: raceEventsSectorEnds,
      sc_pit_entry_m: raceEventsRun.scPitEntryS,
      defaults: raceEventsRun.defaults,
      sc_tuning: loadScTuning(),
      defaults_file_sha256: (JSON.parse(readFileSync(DEFAULTS_JSON, 'utf8')) as { yaml_sha256: string }).yaml_sha256,
      deployments: raceEventsHook.deployments(),
      best_green_sector_times_s: raceEventsHook.bestGreenSectorTimesS(),
      vsc_sector_records: raceEventsHook.vscRecords(),
      sc_min_gap_m: Number.isFinite(raceEventsHook.scMinGapM()) ? raceEventsHook.scMinGapM() : null,
      // W3 S2: while a car is in the abstract pit lane its trace is frozen there; the audit can leave those samples out
      ...(pitCtl ? { pit_lane_windows: pitCtl.records.map((r) => ({ driver: r.car, entry_t_s: r.t_entry_s, release_t_s: r.t_release_s, entry_s: r.entry_s_actual_m, exit_s: r.exit_s_m })) } : {}),
      status: 'The VSC minimum sector time and the SC pace are ASSUMED priors (the FIA gives no number); the pit lane, lapped-car unlapping, Overtake-mode disabling under the SC, red flag and wet running are not modelled.',
    }) + '\n',
    null
  );
}

// W3 S2 safety net: only written when a car was retired by it (so a normal run is byte-identical)
if (stuckCars.length > 0) writeText('stuck_cars.json', canonicalJson({ schema: 'parc.stuck-cars/0', stuck_seconds: STUCK_S, findings: stuckCars }) + '\n', null);

// Wreck recovery: only written when a car was cleared (so a run with it off is byte-identical)
if (marshalCleared.length > 0) writeText('marshal_cleared.json', canonicalJson({ schema: 'parc.marshal-cleared/0', marshal_clear_s: trafficTuning?.marshalClearS ?? null, label: 'ASSUMED marshal time (config/world/traffic_safety_defaults.json); the cars are MODELLED', findings: marshalCleared }) + '\n', null);

// W3 S2: the full pit document for pit_audit.py (frozen state, lane samples, counterfactual, legality)
if (pitsDoc) writeText('pit_stops.json', canonicalJson(pitsDoc) + '\n', null);

// W3C blue flags: the signal / yield / pass / clear log
if (blueHook) writeText('blue_flag_report.json', canonicalJson(blueHook.report()) + '\n', null);

// Repair stops: the rejoin-safety report (contacts, merge guard, unsafe rejoins, passes, time lost, damage, tyre legality)
let repairReport: Record<string, unknown> | null = null;
if (pitCtl && prox && repairTuning && pitsDoc) {
  repairReport = buildRepairReport({
    tuning: repairTuning, raceLaps: laps, trackLengthM: L, codes: fcars.map((c) => c.code), records: pitCtl.records,
    penalties: (raceDoc.race_control ?? []) as { at_s: number; kind: string; text: string; detail?: string }[], series: prox,
    lapsOf: (code) => pitCtl.lapsOf(code), referenceLapS: pitCtl.referenceLapS(), legality: pitsDoc.tyre_legality as Record<string, unknown>,
    skipped: pitCtl.skipped, raceEndS: t,
  });
  writeText('repair_report.json', canonicalJson(repairReport) + '\n', null);
}

// ---- manifest (the shape contracts/jsonschema/v1/manifest.schema.json defines; no clock, host or path in it)
const CONTRACT_DIR = resolve(WORLD_ROOT, '..', 'contracts', 'jsonschema', 'v1');
const TABLE_SCHEMA: Record<string, string> = {
  laps: 'laps_row.schema.json',
  pits: 'pits_row.schema.json',
  race_control: 'race_control_row.schema.json',
  intervals: 'intervals_row.schema.json',
  grid: 'grid_row.schema.json',
  weather: 'weather_row.schema.json',
  traces: 'trace_row.schema.json',
};
/** The contract's column names, in its order, with the unit the contract fixes for each */
function readContractColumns(table: string): { name: string; unit: string }[] {
  const doc = JSON.parse(readFileSync(join(CONTRACT_DIR, TABLE_SCHEMA[table]), 'utf8')) as { properties: Record<string, { 'x-unit': string }> };
  return Object.entries(doc.properties).map(([name, p]) => ({ name, unit: p['x-unit'] }));
}
const CHANNELS_COLUMN: TraceColumn = {
  ...A('channels', 'object: the value of every declared resource channel, keyed by channel name (in the trace files the channel values follow the fixed columns, in the manifest channel order)', 'resource_channels in this manifest'),
  get: () => null,
  sampling: SAMPLING_STATE,
};
/** The manifest's declaration of every column of a table: the exporter's columns must be exactly the contract's, in its order */
function declareColumns(table: string, defs: (ColumnDef & { sampling?: string })[]): Record<string, unknown> {
  const contract = readContractColumns(table);
  if (JSON.stringify(defs.map((d) => d.name)) !== JSON.stringify(contract.map((c) => c.name))) {
    throw new Error(`race-export: the ${table} columns differ from contracts/jsonschema/v1/${TABLE_SCHEMA[table]}\n  exporter: ${defs.map((d) => d.name).join(' ')}\n  contract: ${contract.map((c) => c.name).join(' ')}`);
  }
  return Object.fromEntries(
    defs.map((d, i) => [
      d.name,
      {
        availability: { status: d.status, reason: d.status === 'available' ? null : (d.reason ?? null) },
        unit: contract[i].unit,
        null_policy: d.nulls ? 'nulls_allowed' : 'no_nulls',
        null_meaning: d.nulls ?? null,
        source: d.status === 'available' ? (d.source ?? null) : null,
        definition: d.definition,
        sampling: table === 'traces' ? (d.sampling ?? null) : null,
      },
    ])
  );
}
const channelUnavailable = (name: string): { status: Status; reason: string } | undefined =>
  !ersAvailable && /^(lap|session)_(deploy|harvest)_mj$/.test(name)
    ? { status: 'unavailable_in_world', reason: ERS_NO_COUNTERS }
    : !ersAvailable && /^tyre_(surface_temp|core_temp|wear_unrounded)/.test(name)
      ? { status: 'unavailable_in_world', reason: 'This car sim has no VehiclePhysics wheel state (only the F12026 car sim exposes WheelState).' }
      : undefined;
for (const ch of CHANNELS) ch.unavailable = channelUnavailable(ch.name);

const rowCounts: Record<string, number> = { laps: lapsTable.length, grid: gridTable.length, intervals: intervalsTable.length, race_control: raceControlOut.length, weather: weatherTable.length, pits: pitsTable.length, traces: cap.reduce((n, c) => n + c.rows, 0) };
const tableDecl = (table: string, defs: (ColumnDef & { sampling?: string })[], file: string, status: Status, text: string) => ({
  availability: { status, reason: status === 'available' ? null : text },
  note: status === 'available' ? text : null,
  file,
  row_count: rowCounts[table],
  columns: declareColumns(table, defs),
});

const sha256Text = (hex: string) => `sha256:${hex}`;
const raceSha = written.find((w) => w.rel === 'race.json')?.sha ?? '';
const unavailableHash = (reason: string) => ({ hash: null, availability: { status: 'not_yet_exported', reason } });
const worldManifestHash = sha256Text(createHash('sha256').update(readFileSync('MANIFEST.sha256')).digest('hex'));
const trackConfigHash = sha256Text(createHash('sha256').update(readFileSync(trackFile)).digest('hex'));
const ers = ersAvailable ? (template as F12026CarSim).config.ers : null;
const manifest = {
  schema_version: SCHEMA_VERSION,
  conventions_version: rulesProfile ? RULES_CONVENTIONS_VERSION : CONVENTIONS_VERSION,
  export_kind: 'replay',
  provenance: PROVENANCE,
  world_commit: upstream.pinned_sha,
  world_manifest_hash: { hash: worldManifestHash, availability: { status: 'available', reason: null } },
  config_hashes: {
    car: unavailableHash('The World car is defined in source (F12026CarConfig.ts), not in a canonical config file; a car config file arrives with W2.'),
    track: { hash: trackConfigHash, availability: { status: 'available', reason: null } },
    rules: rulesProfile
      ? { hash: rulesProfile.facts.rules_compiled_sha256 as string, availability: { status: 'available', reason: null } }
      : unavailableHash('The World does not read the dated 2026 rules bundle in a run with --rules-profile off.'),
    compound: unavailableHash('There is no compound config file yet; the compound parameters are in World source.'),
    driver_style: unavailableHash('There is no driver-style config file yet; the AI driver definitions are in World source.'),
  },
  seed,
  timestep_s: DT,
  trace_sample_interval_s: STEPS_PER_SAMPLE / FIELD_HZ,
  exporter: { id: EXPORTER_ID, version: EXPORTER_VERSION },
  run_linkage: {
    run_id: null,
    request_hash: requestHash,
    reason: requestHash === null ? 'standalone exporter run: there is no run record and no request' : 'the run id is assigned by the run store after the export, which stores this manifest under that run',
  },
  race_id: raceId,
  track_id: trackId,
  tables: {
    laps: tableDecl('laps', lapsColumns, 'laps.json', 'available', 'One row per driver and lap the World counted.'),
    pits: pitOn ? tableDecl('pits', pitsColumns, 'pits.json', 'available', 'One row per abstract pit stop (a labelled spatial discontinuity; physics frozen in transit, see pit_stops.json).') : tableDecl('pits', PITS_COLUMNS, 'pits.json', 'unavailable_in_world', 'The pinned World has no pit lane, pit stops or tyre sets; the table is empty.'),
    race_control: tableDecl('race_control', rcColumns, 'race_control.json', 'available', 'Partial: only penalties and retirements are logged in a spectated race; yellow hazard transitions are sampled; no safety car, VSC or red flag exists in the World.'),
    intervals: tableDecl('intervals', INTERVALS_COLUMNS, 'intervals.json', 'available', 'Derived from line-crossing times; the World status() timer is not used.'),
    grid: tableDecl('grid', GRID_COLUMNS, 'grid.json', 'available', 'One row per starter.'),
    weather: tableDecl('weather', WEATHER_COLUMNS, 'weather.json', 'available', 'Configured state (clear, frozen clock) with the environment read at lights out; no observed series.'),
    traces: tableDecl('traces', [...TRACE_COLUMNS, CHANNELS_COLUMN], 'traces/{driver_id}.json', 'available', 'Field-update samples (120 Hz or a divisor of it); the 2 kHz force loop and 500 Hz controllers are not exported.'),
  },
  resource_channels: CHANNELS.map((ch) => ({
    name: ch.name,
    scope: ch.scope,
    wheel: ch.wheel,
    zone: ch.zone,
    unit: ch.unit,
    sign_convention: ch.sign,
    physical_definition: ch.definition,
    time_basis: ch.timeBasis,
    sampling: ch.sampling,
    validity: ch.validity,
    source: ch.source,
    availability: ch.unavailable ? { status: ch.unavailable.status, reason: ch.unavailable.reason } : { status: 'available', reason: null },
  })),
  replay: {
    inputs: { track: trackId, car: carKind, laps, cars: nCars, seed, damage, learning: false, skill: SKILL, weather, grid_order: gridOrder, track_length_m: L, lc26_on_rigid_body: lc26OnRigidBody(), rules_profile: rulesProfileName, ...(raceEventsOn ? { race_events: raceEventsMode } : {}), ...(pitOn ? { pit_plan_sha256: pitPlanSha } : {}), ...(fieldDrivers ? { field_sha256: fieldSha } : {}), ...(trafficOn ? { traffic_safety: 'on' } : {}), ...(recoveryOn ? { wreck_recovery: 'on' } : {}), ...(repairOn ? { pit_repair: 'on' } : {}), ...(blueOn ? { blue_flags: 'on', blue_flag_sha256: blueSha } : {}), ...(racecraftOn ? { racecraft: 'on', racecraft_sha256: racecraftSha, ...Object.fromEntries(Object.entries(racecraftParams ?? {}).map(([k, v]) => [`racecraft_${k}`, v])), ai_aggression: fcars.map((c) => `${c.code}:${(c as unknown as { aggression: number }).aggression}`).join(',') } : {}) },
    // Read from the World configuration at run time; the exporter holds none of these numbers
    world_parameters: {
      field_update_step_s: DT,
      physics_outer_step_s: VehiclePhysics.FIXED_DT,
      physics_substeps: VehiclePhysics.SUBSTEPS,
      force_loop_substep_s: VehiclePhysics.FIXED_DT / VehiclePhysics.SUBSTEPS,
      ers_deploy_efficiency_fraction: ers?.deployEfficiency ?? null,
      ers_harvest_efficiency_fraction: ers?.harvestEfficiency ?? null,
      ers_deploy_allowance_per_lap_mj: ers === null ? null : ers.deployPerLapJ / 1e6,
      ers_harvest_allowance_per_lap_mj: ers === null ? null : ers.harvestPerLapJ / 1e6,
      ers_store_capacity_mj: ers === null ? null : ers.ERS_MAX_CHARGE / 1e6,
      energy_counting_point: ersAvailable ? COUNTING_POINT : null,
      ...(rulesProfile ? rulesProfile.facts : {}),
      ...(raceEventsHook ? { race_events: raceEventsMode, race_events_file: 'race_control_params.json' } : {}),
      ...(pitsDoc ? { pit_stops_file: 'pit_stops.json' } : {}),
      ...(blueHook ? { blue_flag_report_file: 'blue_flag_report.json' } : {}),
      ...(repairReport ? { repair_report_file: 'repair_report.json', repair_tyres: repairTuning?.repairTyres } : {}),
      ...(stuckCars.length > 0 ? { stuck_cars: stuckCars.length, stuck_cars_file: 'stuck_cars.json' } : {}),
      ...(marshalCleared.length > 0 ? { marshal_cleared: marshalCleared.length, marshal_cleared_file: 'marshal_cleared.json' } : {}),
    },
    drivers: codes,
    sim_end_time_s: t,
    finished: field.phase === 'finished' || raceOver(),
    race_result: { file: 'race.json', sha256: sha256Text(raceSha), note: 'the race-canonical document for the same inputs, byte for byte; its hash equals race-canonical.ts race.json' },
    trace: {
      field_update_hz: FIELD_HZ,
      requested_hz: traceHzRequested,
      steps_per_sample: STEPS_PER_SAMPLE,
      actual_hz: traceHzActual,
      format: traceFormat,
      columns_order: TRACE_COLUMNS.map((c) => c.name),
      channel_order: CHANNELS.map((c) => c.name),
      note: 'one row every steps_per_sample field updates (the field runs at 1/timestep_s). In arrays format a row is the fixed columns in columns_order followed by one value per channel in channel_order; in objects format channel values are keys of the row. The 2 kHz force loop and the 500 Hz controllers are not readable without editing inherited files, so a trace cannot reconstruct their history.',
    },
    files: written
      .filter((w) => w.rel !== 'race.json')
      .map((w) => ({ path: w.rel, rows: w.rows, bytes: w.bytes, sha256: sha256Text(w.sha) })),
    conventions: {
      distance: 'distance_m is metres along the reference line from the timing line, reset at each line crossing (LapClock race distance minus completed laps times track length); lap 1 starts behind the line, so distance_m is negative at the start of lap 1. cumulative_distance_m is the race distance from the timing line, negative on the grid, never reset. A car held on the grid can drift backward by a fraction of a millimetre; that is World state and is kept (the checker allows it within a configured tolerance).',
      lap_number: 'lap_number = LapClock.lapsDone + 1; lap k ends at the k-th line crossing; lap 1 starts at lights out from the grid (standing start), so lap_time_s of lap 1 includes the run from the grid to the line.',
      lap_time: 'lap_time_s is the World integer-millisecond lap time over 1000 (the value in race.json lap_times_ms). lap_end_elapsed_s is the field time at the crossing step.',
      sectors: 'sector times are measured here as differences of field.timeS at the first entry of telemetry.currentSector into sectors 2 and 3 and at the line crossing, at field-step resolution (1/120 s); sector_1_s of lap 1 starts at lights out. They sum to the crossing-time difference, which is within one step of lap_time_s.',
      position: "laps.position is the World's running position at the crossing (lapPositions); intervals.position is the rank by crossing time of that lap line. They can differ by the World's within-frame ordering (WORLD_INTERFACE_MAP section 3).",
      intervals: 'gap_leader_s and gap_ahead_s are differences of line-crossing times for the same lap number; a lapped car has gaps that can exceed a lap time. Not the World status() bucket timer.',
      fuel_and_energy: 'fuel_mass_kg and energy_start_mj are read at the start of the lap (lap 1: at lights out), energy_end_mj and fuel_end_kg at the crossing step. Energy store in MJ = sim.ersEnergyJ / 1e6.',
      mguk_split: 'mguk_power_kw is the signed value the World records (+ deploy, - harvest). ers_deploy_kw = max(mguk_power_kw, 0) and ers_harvest_kw = max(-mguk_power_kw, 0), both >= 0; no step has both non-zero.',
      energy_counting_point: COUNTING_POINT === 'dc_bus' ? 'The per-lap and session energy counters are counted at the CU-K HV DC bus (counting point dc_bus, conventions 0.2): deploy adds P / motorDeployEfficiency x dt, harvest adds P x motorHarvestEfficiency x dt; the store changes by bus energy x storeEfficiency (world_parameters). The counters are not store-side.' : 'The per-lap and session energy counters are counted on the store side of the MGU-K (counting point store, conventions 0.1).',
      energy_counters:
        "lap_deploy_mj and lap_harvest_mj are the World's own store-side per-lap counters (VehiclePhysics lapDeployJ and lapHarvestJ), which the World resets at the timing line. Deploy draws P / deployEfficiency from the store and harvest stores P x harvestEfficiency; the per-lap allowances are counted store-side too; the energy is stepped in force-loop sub-steps of force_loop_substep_s. The efficiencies, allowances and step sizes this run used are in world_parameters, read from the World configuration at run time. session_deploy_mj and session_harvest_mj are monotonic sums of the counters' increments that this exporter accumulates at every field update, taking a fall of a counter as its reset at the line; the part of an increment between the last update before the line and the reset itself is not observable, so across a line crossing they are lower bounds. Neither the counters nor energy_store_mj is a reconstruction of the 2 kHz history.",
      accelerations: `longitudinal_accel_mps2 and lateral_accel_mps2 are the World's telemetry G values times ${WORLD_G} (the World's own G constant). lateral + = toward the car's right. vertical_accel_mps2 is the chassis specific force along the body up axis (9.81 at rest on flat ground), not coordinate acceleration.`,
      frame: "x_m, y_m, z_m are the car's ground-level origin in the World's Three.js frame (y up); yaw = atan2(forward.x, forward.z), pitch + = nose up, roll + = right side down, from worldQuaternion (sim.rollRad and sim.pitchRad are constant 0 in this car).",
      tyre_channels: `Per-tyre state is a resource channel per wheel (fl, fr, rl, rr). The World reports psi, percent and mm; the exporter converts each once to SI: pressure Pa = psi x ${PA_PER_PSI}, wear fraction = percent / 100, suspension travel m = mm / ${MM_PER_M}. Temperatures stay in degC as integers.`,
      weather: `The World runs the fixed clear preset with a frozen clock; the weather table is the configured state plus the environment read at lights out; observed_changed_during_race says whether it moved. Humidity is percent / 100, wind speed is km/h / ${KMH_PER_MPS}, wind direction is degrees x pi / 180.`,
      race_control: "world_log rows are the World's own list (in a spectated race only penalties and retirements arise; it keeps the last 40). sampled_internal_state rows mark transitions of the private yellow hazard list, which the World does not post as messages here.",
      sampling: 'Trace rows are read after each field.update(DT), only while the World phase is racing (not during the lights) and until that car takes the flag. sample_index counts a driver rows from 0. Every trace column and channel declares its own sampling text; none of them can reconstruct the 2 kHz force-loop or 500 Hz controller history.',
      race_id: 'race_id = w- plus the first 16 hex of sha256 over the world commit, track, car, laps, cars, seed, damage.',
    },
  },
};
const manifestText = `${JSON.stringify(manifest, null, 1)}\n`;
diag?.write(outDir); // W3 root-cause diagnostics only (no-op when every --diag-* flag is off); never part of the manifest
const mpath = join(outDir, 'manifest.json');
writeFileSync(`${mpath}.tmp`, manifestText, { flag: 'wx' });
renameSync(`${mpath}.tmp`, mpath);
record('manifest.json', null);

console.log(`race-export: ${trackId} · ${carKind} · ${laps} laps · ${nCars} cars · seed ${seed} · damage ${damage} · trace ${traceHzActual} Hz (every ${STEPS_PER_SAMPLE} steps, ${traceFormat}) · order ${raceDoc.final_order.join(' ')}`);
for (const w of [...written].sort((x, y) => (x.rel < y.rel ? -1 : 1))) console.log(`sha256:${w.sha}  ${w.rel}`);
