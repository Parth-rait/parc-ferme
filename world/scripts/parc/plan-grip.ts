/**
 * Parc Fermé: how much grip the f12026-car has now, against the grip the AI plans its speeds on.
 *
 * The World's AI plans corner and braking speeds from a fixed table (src/lib/sim/ai/ggv.ts): the stock car, new tyres, 35 kg of fuel.
 * A rules_2026_v1 race starts on 84 kg of fuel (ASSUMED_RACE_START_FUEL) and wears the tyres by the owner's ASSUMED compound curves,
 * so the car has less grip than the plan asks of it: scripts/parc/diag-ggv.ts measures 0.99 to 0.96 of the table with the fuel alone
 * and 0.67 to 0.83 with tyres worn out. `planGripScale` is that share, for the AI plan to multiply into its grip.
 *
 *   wear:  the compound's own wear curve (grip against km slid) at the tyre's wear, the mean of the four wheels. MODELLED: the World's
 *          own curve, the same one that scales the tyre force.
 *   fuel:  1 - FUEL_GRIP_PER_KG x (fuel - FUEL_REF_KG). MODELLED, fitted by eye to diag-ggv.ts at 84 kg (0.989 at 15 m/s to 0.956 at
 *          85 m/s of the 35 kg car): 0.0006 per kg is the mean, not a rule.
 * The stock profile (rules off) has no compound curve and is not scaled by wear; its fuel is the default 35 kg, so its scale is 1.
 */
import type { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';

/** The fuel the planning table was measured with (kg): the car's default load, src/lib/sim/car-setup.ts FUEL_LOAD */
export const FUEL_REF_KG = 35;
/** MODELLED: share of planned grip lost per kg of fuel above FUEL_REF_KG */
export const FUEL_GRIP_PER_KG = 0.0006;

interface TyreView {
  wearCurve: { evaluate(km: number): number } | null;
  wearOutKm: number;
}

/** Read-only: bracket access to the vehicle's private tyre list (the World has no public getter) */
export function planGripScale(sim: F12026CarSim): number {
  const wheels = sim.vehicle.wheels;
  const tyres = (sim.vehicle as unknown as { tyres: TyreView[] }).tyres;
  let g = 0;
  for (const w of wheels) {
    const t = tyres[w.isFront ? 0 : 1];
    g += t.wearCurve ? t.wearCurve.evaluate(w.wear * t.wearOutKm) : 1;
  }
  return (g / wheels.length) * (1 - FUEL_GRIP_PER_KG * Math.max(0, sim.telemetry.fuelKg - FUEL_REF_KG));
}
