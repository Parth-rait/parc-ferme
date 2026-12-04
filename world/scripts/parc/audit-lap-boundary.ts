/**
 * Lists, per track pack, the laps n (1..70) where the pit entry's lap boundary L * n would floor to n - 1 in the World's LapClock
 * (Math.floor(distM / L)) and where lapBoundaryM (pit-stop.ts) moves it. W4 follow-up: Monza L = 5793.169, n = 3.
 *
 *   npx tsx scripts/parc/audit-lap-boundary.ts            JSON on stdout
 */
import { readFileSync } from 'node:fs';
import { lapBoundaryM } from './pit-stop';

const out: Record<string, unknown> = {};
for (const t of ['rwanda_official_short', 'rwanda_official', 'monza', 'silverstone', 'spa', 'catalunya', 'spielberg_tumftm']) {
  const L = JSON.parse(readFileSync(new URL(`../../public/tracks/${t}/track_data.json`, import.meta.url), 'utf8')).metadata.lengthMeters as number;
  const naiveFails: number[] = [];
  const moved: number[] = [];
  for (let n = 1; n <= 70; n++) {
    if (Math.floor((L * n) / L) < n) naiveFails.push(n);
    if (lapBoundaryM(L, n - 1) !== L * n) moved.push(n);
  }
  out[t] = { lengthMeters: L, naive_floor_fails_for_n: naiveFails, boundary_moved_for_n: moved };
}
console.log(JSON.stringify(out));
