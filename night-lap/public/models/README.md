# 3D models

The night lap uses two Sketchfab models by Dave Love, both licensed CC BY 4.0:

- "Shanghai International Circuit 2018 layout": https://sketchfab.com/3d-models/shanghai-international-circuit-2018-layout-4d3365f4de6442a5ae56e8807c518c4f
- "1997 Williams FW19": https://sketchfab.com/3d-models/1997-williams-fw19-19831266941a4a7697fe29a3f9154e47

The packed models (`night/track.glb`, `night/car.glb`) are not committed. To build them, download each model's glTF,
then from the repository root (needs the project's `.venv` and `npm install` in `night-lap/`):

```sh
night-lap/scripts/build_night_models.sh ~/Desktop/shanghai_international_circuit_2018_layout ~/Desktop/car/public
```

The script keeps the parts of the circuit the night scene uses (road, kerbs, barriers, stands, buildings, nine sponsor
boards), traces the Grand Prix centre line into `src/data/shanghai.json` (committed), paints the tobacco wordmarks out of
the car's livery, and compresses both with meshopt. The page credits both models in its footer.
