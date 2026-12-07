# Portal drive demo: intended design and current issues

Hand-off for a fix pass. Read this first, then the files listed under "Where things are".

## 1. Intended experience

1. **Landing (0 to about 3 s).** The page opens on the title "PARC FERMÉ" over a dark void. The Formula 1 car materialises: a clipping plane sweeps upward through the model and a satin ring travels with it. The camera starts high and far behind the car and settles into a chase view.
2. **Scroll drives the lap.** Scrolling moves the car once round the Yeddah circuit. The chase camera stays behind it, about 24 units back and 8 up, looking about 16 units ahead.
3. **Cards appear as the car approaches.** Four cards stand outside the road, turned toward it, at their places on the lap. Each fades in and scales up as the car nears it, and fades out once the car has passed. Clicking a card opens its link (`src/links.ts`).
4. **Navbar** at the top: brand on the left, the four destinations on the right, and a progress line underneath.
5. **Footer** after the drive: links, the two CC-BY credits in the wording their licences require, and a note that the page shows no team branding or simulator numbers.
6. **Look.** Elegant lighting. The three-colour scheme is the dashboard's accent set: raspberry `#e0405f`, periwinkle `#93a6ff`, satin `#5fc795`. The base is the dark void `#030507`. Cards use Parth's glass style (`site/src/styles.css`, `.card` block) and his fonts (Chakra Petch for display, Share Tech Mono for text).

## 2. Current state (screenshots from the dev server at 1440×900)

- **`drive-intro.png`, opening frame.** The navbar, title, racing line and satin ring render. The car is not clearly visible in this frame, and the title sits over the scene.
- **`drive-30pct.png`, 30% of scroll.** The car is on the road and the camera follows it. The first card is visible far ahead, dark and tiny, with unreadable text. The progress line at the top advances.
- **Console.** One 404 for `favicon.ico`. Harmless, but add a favicon.

## 3. Issues

Ordered by how much they hurt the demo.

1. **Cards are unreadable.** At the chase distance a card reads as a small dark box. Its text cannot be read. In `drive.ts`: `CARD_SCALE = 0.02` (about 12.8 world units wide), `CARD_OFFSET = 34`, `CARD_HEIGHT = 16`. The card's 640px CSS size is fixed in `styles.css`. The fix is probably a larger scale or a closer camera, and possibly a smaller offset so cards sit nearer the road.
2. **The car looks washed out and blocky.** It is pale white with the model's original materials. There is no tint and no use of the satin and periwinkle lights. The car is built in `drive.ts`, the model is `public/models/car/scene.gltf`, and the lights are `key`, `rim` and `glow`. The brief asked for the car to be shaded in the three-colour scheme.
3. **The track is hard to read.** The road is a flat grey (`trackMat`, colour `0x14171d`, lit to about `#3c4150` on screen). The racing line tube (`line`, periwinkle at opacity 0.35) blends into it, so the line and the road edges are not distinct. The page needs a darker road and a clearer edge.
4. **The opening frame does not show the car.** At about 4 s the car is not visible. The materialise sweep may be clipping it too early, or the camera may be too far. The sweep runs in `setProgress` (`sweep.constant` goes from -0.5 to 2.7 over 2.6 s). Confirm it, then fix the timing or the camera.
5. **Car direction is unverified.** The code assumes the nose points along +X, so `carRig.rotation.y = atan2(-T.z, T.x)`. If the nose is on the other side, the car drives backwards. Check in a screenshot at several points on the lap.
6. **Racing line is traced by eye.** `src/track.ts` has 36 pixel points converted to world X/Z with the render's mapping. They are approximate. In the 30% screenshot the car sits on the road, but it may drift off the road elsewhere on the lap. Check every quarter of the lap.
7. **Model transforms are unverified.** The car and track load through GLTFLoader with a rotation applied to the root (track `+π/2` about X, car `-π/2` about X). The gltfjsx files these came from may have dropped node transforms that GLTFLoader keeps. Check that the car is the right size and sits on the road, not floating or sunk.
8. **Licence and brand decision needed.** `CLAUDE.md` invariant 12 says the 3D car is "built from primitives, or, in the World, is the generic 2026 prototype body (CC BY 4.0, Qvist Designs, credited; D19)". The Sketchfab "Formula 1 Car Model - 2nd Version" (CC BY 4.0, Snoozy) goes against that on the public front door. The licence itself permits this with attribution. The owner has not yet decided whether to keep the car as a demo-only asset, get an exception, or swap in primitives or the prototype body. Do not ship the Sketchfab car without that decision. The track (Yeddah, CC BY 4.0) has the same credit requirement and is in the footer.
9. **Models are large.** `public/models/car/scene.bin` is about 15 MB and the track's is about 3 MB. Committing them bloats the repo. The owner may want them kept out of git and placed by hand.
10. **Dead code.** `src/stage.ts` is the earlier pit-lane stage. Nothing imports it now. Delete it or keep it, and say which.
11. **Stray screenshots.** `drive-intro.png` and `drive-30pct.png` sit in the repo root, untracked. Move them into `portal/` or delete them.
12. **Links and placeholders.** The hrefs in `src/links.ts` (`/pit-wall/`, `/world/`, `/lab/`, `/archive/`) are placeholders. "Halo Spark" is the Lab Workbench, a placeholder until Parth builds it. Keep it as a placeholder card.
13. **Not checked yet.** Phone and narrow layout (`layoutCards`-style logic is not in this stage; `resize` widens the FOV below aspect 1 only). Reduced-motion behaviour. Cards' keyboard focus order. Performance on a laptop GPU (the track has about 60k triangles).
14. **Not run yet.** Typecheck and build pass (`npx tsc --noEmit`, `npm run build`), but nothing has been run in a browser beyond the two screenshots, and no test covers the portal.

## 4. Acceptance for a fix pass

- At 1440×900, the first card is readable from the chase camera. Its title and description are legible without zooming.
- The opening frame shows the car materialising: the sweep and ring are visible, and the car is clearly visible by about 3 s.
- The car is shaded with the three accents and reads as a car, not a white blob. Its nose points in its direction of travel.
- The road is clearly distinct from the void, and the racing line sits on the road the whole lap. Check at 0%, 25%, 50%, 75%.
- Each card opens as the car approaches and fades after it passes. Clicking a visible card follows its href. Hidden cards are not clickable.
- The footer appears only at the end of the scroll and shows both CC-BY credits verbatim.
- Phone width (about 390 px): the navbar fits, cards are readable, and there is no horizontal scroll.
- `prefers-reduced-motion`: no materialise sweep and no smoothing. The page still works.
- The owner has decided the car question (item 8), and the decision is recorded.

## 5. Constraints

- Do not change the stack. Vite, three.js 0.187.0, `@fontsource` packages, `CSS3DRenderer` (the same as Parth's `site/`).
- Keep the card look from Parth's site, including the glass, border and fonts.
- The three accents come from the dashboard (`ui/src/styles.css`). Use them as lights and tints. Do not add team colours or F1 branding (CLAUDE.md invariant 12).
- No simulator numbers on this page. Anything that looks like a figure must carry an evidence label (`MEASURED`, `INFERRED`, `MODELLED`, `CITED` or `ASSUMED`).
- Do not commit. The owner commits.

## 6. Where things are

| File | What it does |
|---|---|
| `index.html` | navbar, intro title, canvas, card layer, progress line, spacer, footer |
| `src/main.ts` | scroll progress, smoothing, intro fade, navbar population |
| `src/drive.ts` | the whole 3D stage: loading, materialise sweep, camera, car rig, lights, cards |
| `src/track.ts` | the 36 traced racing-line points and their world conversion |
| `src/links.ts` | the four destinations (cards and navbar both read this) |
| `src/styles.css` | tokens, navbar, intro, footer, card glass |
| `src/stage.ts` | old pit-lane stage, unused |
| `public/models/track/` | Yeddah F1 Circuit (CC BY 4.0), with `license.txt` |
| `public/models/car/` | Formula 1 Car Model - 2nd Version (CC BY 4.0), with `license.txt` |
| `DRIVE_DEMO_ISSUES.md` | this document |

Run it with `cd portal`, then `npm run dev`. Screenshots: navigate to `http://127.0.0.1:5173/`, then scroll `window.scrollTo(0, max * p)` for progress `p` between 0 and 1.

## 7. Decisions (6 December 2026, Neeti)

- **Car (item 8):** keep the Sketchfab "Formula 1 Car Model - 2nd Version" (CC BY 4.0, Snoozy) on the portal, credited in the footer. The owner notes that `CLAUDE.md` invariant 12 is out of date on this point.
- **Models (item 9):** `scene.bin` files stay out of git; `public/models/README.md` says how to place them.
- **Dead code (item 10):** `src/stage.ts` deleted.
- **Screenshots (item 11):** moved to `portal/docs/screenshots/`.
- **Favicon:** `public/favicon.svg` added.
