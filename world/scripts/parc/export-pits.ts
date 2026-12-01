/** Parc Fermé W3 stream 2 (S2-5): builds the pits.json document from a PitController. Pure; the caller writes the file. */
import type { PitController, PitConfig } from './pit-stop';
import type { Finding } from './tyre-sets';

export const PITS_SCHEMA = 'parc.pits/0';

export const FROZEN_STATEMENT =
  'ABSTRACT PIT: the car is removed from the track at pit entry and re-placed at pit exit. Physics is FROZEN in transit: tyres (the old set stays as it was at removal), fuel, brakes, ERS store and the energy counters do not change in the lane; lane_samples are synthetic (limit speed, stop at the assumed box). The new tyre set is a new set in its blankets. The in-lap and out-lap are flagged invalid by the World (placement).';
export const LOSS_STATEMENT =
  'Pit loss is MEASURED: entry-to-rejoin time minus the same car time over the same s interval on a matched no-stop lap (counterfactual.method). It is a local counterfactual, not a second race; it does not include the time the car needs to accelerate from the lane speed after rejoin.';

export function buildPitsJson(args: { track: string; cfg: PitConfig; controller: PitController; legality: Record<string, Finding[]>; assumed: Record<string, string> }): Record<string, unknown> {
  const { cfg, controller } = args;
  return {
    schema: PITS_SCHEMA,
    track: args.track,
    lap_end_convention: 'C5.2.2: the lap ends at pit entry; pit_in is on the entry lap, pit_out on the next; the lane crossing of the line is not a lap end',
    frozen_statement: FROZEN_STATEMENT,
    loss_statement: LOSS_STATEMENT,
    lane: { entry_s_m: cfg.entryS, exit_s_m: cfg.exitS, length_m: cfg.laneLengthM, speed_limit_kph: cfg.laneSpeedKph, lane_time_s: (cfg.laneLengthM * 3.6) / cfg.laneSpeedKph },
    config: { stationary_s: cfg.stationaryS, stationary_spread_s: cfg.stationarySpreadS, merge_headway_s: cfg.mergeHeadwayS, max_merge_hold_s: cfg.maxMergeHoldS, service_box_lane_fraction: cfg.boxFraction },
    assumed: args.assumed,
    stops: controller.records,
    skipped_stops: controller.skipped,
    tyre_sets_used: Object.fromEntries([...controller.setHistory].sort((a, b) => (a[0] < b[0] ? -1 : 1))),
    tyre_legality: args.legality,
  };
}
