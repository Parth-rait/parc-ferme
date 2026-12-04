// New in Parc Fermé (design): a read-only data sheet of the World's 2026 prototype for the Garage. Every figure is read
// from the constants the physics itself reads (src/lib/sim/lc26-data.ts), so the sheet cannot drift from the car. Each
// row carries the tag that constant carries: Data (the car's data package), Setup (its default garage setting),
// Assumed (not in the package), Derived (worked out from other values) or Rule (a figure of the 2026 FIA regulations).
// These are the model's inputs, never measurements of a real car. Nothing here changes what the game races.
import {
  LC26_ACTIVE_AERO_TRANSITION_S,
  LC26_BRAKES,
  LC26_CHASSIS,
  LC26_DRIVETRAIN,
  LC26_ENGINE,
  LC26_ERS,
  LC26_TYRES,
  LC26_TYRE_SETUP_RANGES,
  LC26_WINGS,
} from "@/lib/sim/lc26-data";

export type SpecTag = "data" | "setup" | "assumed" | "derived" | "rule";
export type SpecZone = "chassis" | "power" | "transmission" | "aero" | "suspension" | "brakes" | "tyres";

export const TAG_LABEL: Record<SpecTag, string> = { data: "Data", setup: "Setup", assumed: "Assumed", derived: "Derived", rule: "Rule" };
export const TAG_NOTE: Record<SpecTag, string> = {
  data: "Taken from the car's data package.",
  setup: "The car's default garage setting.",
  assumed: "Not in the data package: a value the World assumes.",
  derived: "Worked out from other values of the car.",
  rule: "A figure of the 2026 FIA technical regulations.",
};

export interface SpecRow {
  id: string;
  label: string;
  value: string;
  tag: SpecTag;
  /** Where the value sits in a range the car's data gives, 0 to 1 */
  fraction?: number;
  /** The range, as text, under the bar */
  range?: string;
  /** What it is, in a sentence or two */
  note: string;
}

export interface SpecTab {
  id: SpecZone;
  title: string;
  rows: SpecRow[];
}

export interface KeyFigure {
  label: string;
  value: string;
  tag: SpecTag;
}

const f = (v: number, digits = 0): string => v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const frac = (v: number, min: number, max: number): number => Math.min(1, Math.max(0, (v - min) / (max - min)));
const pair = (a: number, b: number, digits = 0): string => `${f(a, digits)} / ${f(b, digits)}`;
const peak = (points: ReadonlyArray<readonly number[]>): number => Math.max(...points.map((p) => p[1]));

const wing = (name: string) => {
  const w = LC26_WINGS.find((x) => x.name === name);
  if (!w) throw new Error(`car-spec: no wing element ${name}`);
  return w;
};

const CH = LC26_CHASSIS;
const DT = LC26_DRIVETRAIN;

function chassis(): SpecTab {
  return {
    id: "chassis",
    title: "Chassis",
    rows: [
      { id: "mass", label: "Mass, driver in, no fuel", value: `${f(CH.totalMassKg)} kg`, tag: "data", note: "The car with its driver and no fuel on board." },
      { id: "fuel-load", label: "Race fuel load", value: `${f(CH.fuelKg)} kg`, tag: "setup", note: "The fuel the car starts a run with unless the setup says otherwise." },
      { id: "tank", label: "Tank size", value: `${f(CH.fuelTankKg)} kg`, tag: "assumed", note: "The data package does not give the tank size, so the World assumes it." },
      { id: "wheelbase", label: "Wheelbase", value: `${f(CH.wheelbase, 3)} m`, tag: "data", note: "Front axle to rear axle." },
      { id: "front-share", label: "Weight on the front axle", value: `${f(CH.frontWeightFraction * 100, 1)} %`, tag: "data", fraction: CH.frontWeightFraction, note: "The static share of the weight over the front axle, with no fuel." },
      { id: "track", label: "Track, front / rear", value: `${pair(CH.front.track, CH.rear.track, 3)} m`, tag: "data", note: "Distance between the wheel centres of one axle." },
      { id: "ride-height", label: "Ride height, front / rear", value: `${pair(CH.front.staticRideHeight * 1000, CH.rear.staticRideHeight * 1000)} mm`, tag: "setup", note: "The floor's height over the road at each axle, at rest." },
      { id: "steer-lock", label: "Steering lock", value: `${f(CH.steering.lockDeg)}°`, tag: "data", note: "The steering wheel's turn from straight ahead to full lock." },
      { id: "steer-ratio", label: "Steering ratio", value: `${f(CH.steering.ratio)} : 1`, tag: "setup", note: "Steering wheel turn for one turn of the road wheels." },
    ],
  };
}

function power(): SpecTab {
  const torque = peak(LC26_ENGINE.torqueCurve);
  const kTorque = peak(LC26_ERS.kineticTorque);
  const boost = peak(LC26_ENGINE.boostCurve);
  const fuelKgH = CH.fuelFlowKgS * 3600;
  return {
    id: "power",
    title: "Power unit",
    rows: [
      { id: "limiter", label: "Rev limiter", value: `${f(LC26_ENGINE.limiterRpm)} rpm`, tag: "data", fraction: LC26_ENGINE.limiterRpm / LC26_ENGINE.maxRpm, range: `of ${f(LC26_ENGINE.maxRpm)} rpm`, note: "Where the engine cuts, against the highest speed it is built to turn." },
      { id: "idle", label: "Idle speed", value: `${f(LC26_ENGINE.idleRpm)} rpm`, tag: "assumed", note: "The speed the anti-stall holds the engine at." },
      { id: "torque", label: "Peak engine torque", value: `${f(torque, 1)} N·m`, tag: "derived", note: "The highest point of the engine's own torque curve. The turbo multiplies it by one plus its boost." },
      { id: "boost", label: "Peak boost", value: `${f(boost, 1)} bar`, tag: "data", note: "The turbo's highest boost target over the rev range." },
      { id: "fuel-flow", label: "Fuel flow, full throttle", value: `${f(fuelKgH, 1)} kg/h`, tag: "assumed", note: "The 2026 energy-flow limit, about 70 kg an hour, as the World assumes it." },
      { id: "mguk-power", label: "MGU-K power", value: `${f(LC26_ERS.maxPowerW / 1000)} kW`, tag: "rule", note: "The most electrical power the motor-generator deploys or harvests." },
      { id: "mguk-torque", label: "MGU-K peak torque", value: `${f(kTorque)} N·m`, tag: "data", note: "The motor-generator's highest deploy torque at the crank." },
      { id: "battery", label: "Battery window", value: `${f(LC26_ERS.batteryJ / 1e6, 1)} MJ`, tag: "rule", note: "The energy the battery may swing through in a lap." },
      { id: "harvest", label: "Harvest efficiency", value: `${f(LC26_ERS.harvestEfficiency * 100)} %`, tag: "assumed", fraction: LC26_ERS.harvestEfficiency, note: "The share of braking energy that reaches the battery." },
      { id: "maps", label: "Deployment maps", value: Object.keys(LC26_ERS.modes).join(" · "), tag: "data", note: "The energy modes the car has: how and when it spends the battery." },
    ],
  };
}

function transmission(): SpecTab {
  const g = DT.gearRatios;
  return {
    id: "transmission",
    title: "Transmission",
    rows: [
      { id: "gears", label: "Forward gears", value: f(g.length), tag: "data", note: `Seamless shift. Ratios from first to last: ${g.map((r) => f(r, 3)).join(", ")}.` },
      { id: "ratio-span", label: "First to last ratio", value: `${f(g[0], 3)} → ${f(g[g.length - 1], 3)}`, tag: "data", note: "The gearbox's shortest and tallest ratio." },
      { id: "final-drive", label: "Final drive", value: f(DT.finalDrive, 3), tag: "data", note: "The ratio between the gearbox and the rear wheels." },
      { id: "shift-time", label: "Shift time, up / down", value: `${pair(DT.upshiftTimeS * 1000, DT.downshiftTimeS * 1000)} ms`, tag: "data", note: "How long a seamless shift takes." },
      { id: "shift-rpm", label: "Auto shift, up / down", value: `${pair(DT.autoUpshiftRpm, DT.autoDownshiftRpm)} rpm`, tag: "data", note: "The engine speeds the automatic gearbox changes at." },
      { id: "diff-preload", label: "Differential preload", value: `${f(DT.diffPreloadNm)} N·m`, tag: "setup", fraction: frac(DT.diffPreloadNm, 0, 150), range: "0 – 150 N·m", note: "The locking torque the differential always carries." },
      { id: "diff-power", label: "Differential, on power", value: f(DT.diffPowerLock, 2), tag: "setup", fraction: frac(DT.diffPowerLock, 0, 0.5), range: "0 – 0.50", note: "How hard the rear wheels are locked together under power." },
      { id: "diff-coast", label: "Differential, off power", value: f(DT.diffCoastLock, 2), tag: "setup", fraction: frac(DT.diffCoastLock, 0, 0.5), range: "0 – 0.50", note: "How hard the rear wheels are locked together off the throttle." },
      { id: "efficiency", label: "Driveline efficiency", value: `${f(DT.efficiency * 100)} %`, tag: "assumed", fraction: DT.efficiency, note: "The share of engine power that reaches the wheels." },
      { id: "clutch", label: "Clutch capacity", value: `${f(DT.clutchMaxTorqueNm)} N·m`, tag: "data", note: "The most torque the clutch holds before it slips." },
      { id: "launch", label: "Launch revs", value: `${f(DT.launchRpm)} rpm`, tag: "assumed", note: "The engine speed the auto-clutch holds off the line at full pedal." },
    ],
  };
}

function aero(): SpecTab {
  const front = wing("FRONT_L");
  const rear = wing("REAR");
  const flap = wing("DRS");
  const floors = LC26_WINGS.filter((w) => w.name.startsWith("FLOOR_")).length;
  const diffusers = LC26_WINGS.filter((w) => w.name.startsWith("DIFFUSER_")).length;
  return {
    id: "aero",
    title: "Aerodynamics",
    rows: [
      { id: "front-wing", label: "Front wing angle, corner / straight", value: `${pair(front.angleDeg, front.xModeAngleDeg)}°`, tag: "data", note: "The front wing's angle in the corner mode and in the straight mode (Z and X in the car data). The straight-mode angle is the World's assumption from the 2026 rules." },
      { id: "rear-wing", label: "Rear wing, corner / straight", value: `${pair(rear.angleDeg, rear.xModeAngleDeg)}°`, tag: "data", note: "The rear wing's main plane in each mode." },
      { id: "rear-flap", label: "Rear flap, corner / straight", value: `${pair(flap.angleDeg, flap.xModeAngleDeg)}°`, tag: "data", note: "The movable flap on the rear wing. It lies flat in the straight mode to shed drag." },
      { id: "transition", label: "Mode change time", value: `${f(LC26_ACTIVE_AERO_TRANSITION_S, 1)} s`, tag: "assumed", note: "How long the wings take to move between the two modes." },
      { id: "elements", label: "Aero surfaces", value: f(LC26_WINGS.length), tag: "derived", note: `The surfaces the aero model sums: the body, two front wing halves, the rear wing and its flap, ${floors} floor and ${diffusers} diffuser sections.` },
    ],
  };
}

function suspension(): SpecTab {
  const F = CH.front;
  const R = CH.rear;
  const camber = LC26_TYRE_SETUP_RANGES;
  const toeDeg = (v: number) => `${v >= 0 ? "+" : "−"}${f(Math.abs(v), 1)}`;
  const neg = (v: number) => `${v < 0 ? "−" : ""}${f(Math.abs(v), 1)}`;
  return {
    id: "suspension",
    title: "Suspension",
    rows: [
      { id: "spring", label: "Spring rate, front / rear", value: `${pair(F.springRate / 1000, R.springRate / 1000)} N/mm`, tag: "setup", note: "The stiffness of each corner's spring, measured at the wheel." },
      { id: "arb", label: "Anti-roll bar, front / rear", value: `${pair(F.arbRate / 1000, R.arbRate / 1000)} N/mm`, tag: "setup", note: "How much each axle's anti-roll bar resists the body rolling." },
      { id: "heave", label: "Heave spring, front / rear", value: `${pair(F.heaveRate / 1000, R.heaveRate / 1000)} N/mm`, tag: "data", note: "The third spring that holds the car up under downforce without stiffening roll." },
      { id: "bump", label: "Damper, bump, front / rear", value: `${pair(F.damper.bumpSlow, R.damper.bumpSlow)} N·s/m`, tag: "data", note: "Slow-speed damping as the wheel moves up." },
      { id: "rebound", label: "Damper, rebound, front / rear", value: `${pair(F.damper.reboundSlow, R.damper.reboundSlow)} N·s/m`, tag: "data", note: "Slow-speed damping as the wheel moves down." },
      { id: "camber-front", label: "Front camber", value: `${neg(F.staticCamberDeg)}°`, tag: "setup", fraction: frac(F.staticCamberDeg, camber.frontCamberRange[0], camber.frontCamberRange[1]), range: `${neg(camber.frontCamberRange[0])}° to ${neg(camber.frontCamberRange[1])}°`, note: "The lean of the front wheels at rest. Negative means the top leans in." },
      { id: "camber-rear", label: "Rear camber", value: `${neg(R.staticCamberDeg)}°`, tag: "setup", fraction: frac(R.staticCamberDeg, camber.rearCamberRange[0], camber.rearCamberRange[1]), range: `${neg(camber.rearCamberRange[0])}° to ${neg(camber.rearCamberRange[1])}°`, note: "The lean of the rear wheels at rest." },
      { id: "toe", label: "Toe, front / rear", value: `${toeDeg(F.staticToeDeg)} / ${toeDeg(R.staticToeDeg)}°`, tag: "setup", note: "Positive means toed in." },
      { id: "unsprung", label: "Unsprung mass per corner", value: `${pair(F.unsprungMassKg, R.unsprungMassKg)} kg`, tag: "assumed", note: "Wheel, tyre, upright and brake, front and rear." },
    ],
  };
}

function brakes(): SpecTab {
  return {
    id: "brakes",
    title: "Brakes",
    rows: [
      { id: "torque", label: "Brake torque per wheel", value: `${f(LC26_BRAKES.maxTorqueNm)} N·m`, tag: "data", note: "The most braking torque one wheel's brake gives at full pedal." },
      { id: "bias", label: "Front brake bias", value: `${f(LC26_BRAKES.frontBias * 100)} %`, tag: "setup", fraction: LC26_BRAKES.frontBias, note: "The share of the braking force sent to the front axle." },
      { id: "migration", label: "Brake migration", value: `${f(LC26_BRAKES.migrationAtFullPedal * 100)} %`, tag: "setup", fraction: frac(LC26_BRAKES.migrationAtFullPedal, 0, 0.08), range: "0 – 8 %", note: "How far the bias shifts at full pedal, linear in the pedal." },
      { id: "power", label: "Brake power", value: f(LC26_BRAKES.powerMult, 2), tag: "setup", note: "A multiplier on the brakes' torque." },
      { id: "harvest-limit", label: "Lift-off harvest limit", value: `${f(LC26_ERS.coastHarvestMaxAxleTorqueNm)} N·m`, tag: "assumed", note: "The most rear-axle torque the motor-generator takes off the throttle, so it cannot lock the rear wheels in low gears." },
    ],
  };
}

function tyres(): SpecTab {
  const soft = LC26_TYRES.soft;
  const medium = LC26_TYRES.medium;
  const hard = LC26_TYRES.hard;
  const dy = (side: "front" | "rear") => `${f(soft[side].dyRef, 2)} / ${f(medium[side].dyRef, 2)} / ${f(hard[side].dyRef, 2)}`;
  const psi = LC26_TYRE_SETUP_RANGES.coldPsiRange;
  return {
    id: "tyres",
    title: "Tyres",
    rows: [
      { id: "width", label: "Width, front / rear", value: `${pair(medium.front.width * 1000, medium.rear.width * 1000)} mm`, tag: "data", note: "The section width of the slick on each axle." },
      { id: "diameter", label: "Diameter, front / rear", value: `${pair(medium.front.radius * 2000, medium.rear.radius * 2000)} mm`, tag: "data", note: "The unloaded overall diameter." },
      { id: "rim", label: "Rim diameter", value: `${f((medium.front.rimRadius * 2) / 0.0254)} in`, tag: "data", note: "The wheel's rim." },
      { id: "slicks", label: "Slick compounds", value: "Soft · Medium · Hard", tag: "data", note: "The three dry compounds, softest first." },
      { id: "rain", label: "Rain compounds", value: "Intermediate · Wet", tag: "derived", note: "Built from the medium slick with a tread and a wet-weather grip." },
      { id: "grip-front", label: "Front grip, soft / medium / hard", value: dy("front"), tag: "data", note: "A model coefficient for the tyre's sideways grip at its reference load. It is a model input, not a measured grip." },
      { id: "grip-rear", label: "Rear grip, soft / medium / hard", value: dy("rear"), tag: "data", note: "The same coefficient for the rear tyres." },
      { id: "pressure", label: "Cold pressure range", value: `${f(psi[0])} – ${f(psi[1])} psi`, tag: "setup", note: "The range the setup allows, gauge pressure at 20 °C." },
    ],
  };
}

/** The data sheet of a car, or null when this copy holds none for it (only the 2026 prototype has one) */
export function carSpecTabs(carId: string): SpecTab[] | null {
  if (carId !== "lc26") return null;
  return [chassis(), power(), transmission(), aero(), suspension(), brakes(), tyres()];
}

/** The five figures along the foot of the showroom */
export function carKeyFigures(carId: string): KeyFigure[] | null {
  if (carId !== "lc26") return null;
  return [
    { label: "Mass", value: `${f(CH.totalMassKg)} kg`, tag: "data" },
    { label: "Wheelbase", value: `${f(CH.wheelbase, 2)} m`, tag: "data" },
    { label: "Rev limit", value: `${f(LC26_ENGINE.limiterRpm)} rpm`, tag: "data" },
    { label: "MGU-K", value: `${f(LC26_ERS.maxPowerW / 1000)} kW`, tag: "rule" },
    { label: "Gears", value: `${DT.gearRatios.length}`, tag: "data" },
  ];
}
