# Brand files (owner-supplied)

The UI shows a logo from this folder when the file exists, and a text-and-colour mark when it does not (D75).
Claude does not draw or download logos; put your own files here. SVG or PNG with a transparent background.

- `f1-logo.svg`: top left of the main menu
- `teams/red-bull.svg`, `teams/mercedes.svg`, `teams/ferrari.svg`, `teams/mclaren.svg`, `teams/aston-martin.svg`, `teams/williams.svg`: Teams page, carousel tiles

After adding a file, list its name in `manifest.json` (e.g. `{"files": ["f1-logo.svg", "teams/ferrari.svg"]}`); only listed files are requested, so a missing one never shows as a broken image or a 404.

File names come from `src/data/team-looks.ts` (`crest`).

## Logos on the car

Put your own logo files in `livery/<team-slug>/` as `sidepod.png`, `engine.png`, `nose.png` and `rearwing.png` (SVG or WebP
also work; transparent background). Slugs: `scuderia-rosso` (Ferrari), `raging-bull-racing` (Red Bull),
`silberpfeil-racing` (Mercedes), `papaya-gp` (McLaren), `viridian-racing` (Aston Martin), `grove-racing` (Williams).
Then run `node --import tsx scripts/build-team-liveries.ts` and `node --import tsx scripts/render-team-heroes.ts` in `world/`.
A slot without a file keeps its text (team name on the sidepod and rear wing).

## Your own full livery

To paint a team's car with your own artwork, add `livery/<team-slug>/left.png`, `right.png` and `top.png` (transparent
where the car's base colours should show). Sizes and what each covers:
- `left.png` and `right.png`: 2048 x 398 px, the whole side of the car, nose (z +2.75 m) at the left edge of `left.png` and at
  the right edge of `right.png`, tail (z -2.75 m) at the other; top edge y 1.12 m, bottom edge y 0.05 m above the road.
- `top.png`: 335 x 1024 px, the car from above with the nose at the top; left edge the car's left side (x +0.9 m).
Then run `node --import tsx scripts/build-team-liveries.ts` and the render command. Files you add are your responsibility.

## Photos on the loading screen

Put your own photos in `photos/` (`photos/<team-slug>.jpg` for a team, or `photos/loading.jpg` for all) and list them in
`manifest.json`. The loading screen shows the photo full-screen behind its text; without one it shows the car render.
Use photos you have the right to use.
