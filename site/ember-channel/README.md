# Parc Fermé · Ember hero channel

A separate, single-screen Parc Fermé front door built from the Ember hero layout and motion brief. It does not change the existing `site/` host.

## Run

```sh
npm install
npm run dev
```

The channel uses port 4177 (preview: 4178), keeping the existing 4175 service untouched. The links point to the existing local destinations: Site/Lab on 4173, World on 3000, and Pit Wall on 5173. Run those apps separately to use the links.

## Season and workflow map

- **Pit Wall:** real Grand Prix weekends, 2022–2025. 2022–2024 are the tuning period; 2025 is held out.
- **World:** full-physics, modelled 2026 season.
- **Halo Spark:** GGV, QSS, ideal-driver, energy and race-surrogate workflows. Strategy finalists require World replay.
- **Runs / Platform:** shared run records and provenance; each application keeps its own execution boundary.

The two aligned log images and Google Fonts are loaded from the exact external URLs specified by the hero brief.
