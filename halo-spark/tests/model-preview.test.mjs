import test from "node:test";
import assert from "node:assert/strict";
import { runScreeningModel } from "../src/model-preview.mjs";

const ggv = {
  speed_mps: [20, 40, 60, 80, 100],
  lateral_max_mps2: [42, 38, 30, null, null],
};
const baseline = {
  trackLengthM: 1200,
  gripScale: 1,
  vehicleMassKg: 800,
  downforceScale: 1,
  dragScale: 1,
  trackProfile: "balanced",
  objective: "lap_time",
  topKnotPolicy: "cap_at_last_valid",
};

test("uses valid World GGV knots and returns a traceable screening result", () => {
  const result = runScreeningModel(ggv, baseline);
  assert.equal(result.kind, "SCREENING_ESTIMATE");
  assert.equal(result.validInputKnots, 3);
  assert.equal(result.speedMps.length, 64);
  assert.ok(result.speedMps.every((speed) => speed <= 60));
  assert.ok(result.estimatedTimeS > 0);
  assert.ok(result.energyIndex > 0);
});

test("configuration changes alter the computed profile", () => {
  const normal = runScreeningModel(ggv, baseline);
  const lowerGrip = runScreeningModel(ggv, { ...baseline, gripScale: 0.8 });
  const heavier = runScreeningModel(ggv, { ...baseline, vehicleMassKg: 900 });
  const energy = runScreeningModel(ggv, { ...baseline, objective: "energy" });
  assert.ok(lowerGrip.estimatedTimeS > normal.estimatedTimeS);
  assert.ok(heavier.estimatedTimeS > normal.estimatedTimeS);
  assert.ok(energy.energyIndex < normal.energyIndex);
});

test("reject policy refuses missing high-speed steady-state knots", () => {
  assert.throws(() => runScreeningModel(ggv, { ...baseline, topKnotPolicy: "reject" }), /missing steady-state/);
});
