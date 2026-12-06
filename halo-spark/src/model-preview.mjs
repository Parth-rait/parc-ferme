export function runScreeningModel(ggv, config) {
  const samples = ggv.speed_mps
    .map((speed, index) => ({ speed, lateral: ggv.lateral_max_mps2[index] }))
    .filter((sample) => Number.isFinite(sample.speed) && sample.speed > 0 && Number.isFinite(sample.lateral) && sample.lateral >= 0)
    .sort((a, b) => a.speed - b.speed);
  const missing = ggv.speed_mps.length - samples.length;
  if (config.topKnotPolicy === "reject" && missing > 0) {
    throw new Error(`World GGV contains ${missing} missing steady-state knots; reject policy stopped execution.`);
  }
  if (samples.length < 2) throw new Error("At least two valid World GGV knots are required.");
  if (!(config.trackLengthM > 0) || !(config.vehicleMassKg > 0)) throw new Error("Length and vehicle mass must be positive.");

  const profile = {
    balanced: { base: 0.002, variable: 0.006, phase: 0.4 },
    high_speed: { base: 0.0007, variable: 0.002, phase: 0.1 },
    technical: { base: 0.005, variable: 0.01, phase: 1.2 },
  }[config.trackProfile] ?? { base: 0.002, variable: 0.006, phase: 0.4 };
  const count = 64;
  const segmentLength = config.trackLengthM / (count - 1);
  const massRatio = 800 / config.vehicleMassKg;
  const dragSpeedFactor = 1 / Math.sqrt(Math.max(0.35, config.dragScale));
  const conservative = config.objective === "energy" ? 0.9 : 1;
  const speedMps = Array.from({ length: count }, (_, index) => {
    const x = index / (count - 1);
    const curvature = profile.base + profile.variable * (0.5 + 0.5 * Math.sin(x * Math.PI * 4 + profile.phase));
    const speed = samples.reduce((best, sample) => {
      const normalizedSpeed = sample.speed / samples.at(-1).speed;
      const aeroLoad = 1 + (config.downforceScale - 1) * 0.36 * normalizedSpeed ** 2;
      const lateralCapacity = sample.lateral * config.gripScale * massRatio * aeroLoad;
      const candidate = sample.speed * dragSpeedFactor * conservative;
      return candidate ** 2 * curvature <= lateralCapacity ? Math.max(best, candidate) : best;
    }, samples[0].speed * Math.min(dragSpeedFactor, conservative));
    return Math.max(samples[0].speed * 0.65, speed);
  });

  // Simple longitudinal acceleration and braking limits make the preview a
  // coherent speed trace. This is a screening model, not the registered QSS solver.
  const accelLimit = 4.2 * (800 / config.vehicleMassKg);
  const brakeLimit = 7.5 * config.gripScale;
  for (let i = 1; i < speedMps.length; i++) speedMps[i] = Math.min(speedMps[i], Math.sqrt(speedMps[i - 1] ** 2 + 2 * accelLimit * segmentLength));
  for (let i = speedMps.length - 2; i >= 0; i--) speedMps[i] = Math.min(speedMps[i], Math.sqrt(speedMps[i + 1] ** 2 + 2 * brakeLimit * segmentLength));

  const meanSpeed = speedMps.reduce((sum, speed) => sum + speed, 0) / speedMps.length;
  const energyIndex = speedMps.reduce((sum, speed) => sum + config.dragScale * speed ** 3 * segmentLength, 0) / config.trackLengthM;
  return {
    kind: "SCREENING_ESTIMATE",
    estimatedTimeS: config.trackLengthM / meanSpeed,
    meanSpeedMps: meanSpeed,
    maxSpeedMps: Math.max(...speedMps),
    energyIndex,
    validInputKnots: samples.length,
    missingInputKnots: missing,
    speedMps,
  };
}
