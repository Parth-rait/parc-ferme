import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { kitScript } from "../scripts/inline-kit.mjs";
import { k, G, A, makeKit } from "./kitx.mjs";
import { PLATE, PLATE_TOP, PLATE_H, FOOT_H, HEAVE_MAX, HEAVE_MM } from "./layout.mjs";
import { rig, DIALS, BELTS } from "./rig.mjs";
import { body } from "./car.mjs";
import { wheels } from "./wheels.mjs";
import { pu, SOC_LEDS } from "./pu.mjs";
import { susp, CORNERS } from "./susp.mjs";
import { lap } from "./model.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const THEME = process.argv.includes("--light") ? "light" : "dark";
const W = 1000;
const H = 410;
const AZIMUTH = Number(process.env.AZ ?? 100);
const ELEVATION = Number(process.env.EL ?? 34);

const P = k.fitProjection(
  [...k.boxCorners(PLATE, PLATE_TOP - PLATE_H - FOOT_H, 0), [-250, 0, 112], [270, 0, 112], [-60, 0, 150]],
  W,
  H,
  { pad: 18, azimuth: AZIMUTH, elevation: ELEVATION },
);
const SPRING = { stagger: 0, stiffness: 64, damping: 14, substeps: 4 };
const R = A.recorder(P, { order: ["sprung"], spring: SPRING });
const X = makeKit(P, R);
const V = G.viewOf(P);

const back = [];
rig(X, back);
body(X);
pu(X);
wheels(X);
susp(X);

A.settle(R, P);
R.items.sort((a, b) => a.key - b.key);
const groups = R.items.map((item) => {
  const lift = item.move ? G.dot3(item.move, V) : 0;
  return `<g class="it" data-name="${item.name}" data-k="${item.key.toFixed(3)}"${lift ? ` data-l="${lift.toFixed(4)}"` : ""}${item.sys ? ` data-sys="${item.sys}"` : ""}>${item.svg}</g>`;
});

const LABEL =
  "A Formula 1 car on a lap-replay test cell. Four wheel belts on load cells, each with a dial, and a rolling-road belt under the floor replay one lap of a made-up circuit. The car is shown cut away: the near sidepod is open and the engine cover is off, so the V6, turbocharger, battery, MGU-K and gearbox show. The wings' flaps turn between a closed corner mode and a flat straight-line mode, and the body sinks on its springs as downforce builds.";
const svg = k.figureSvg({ width: W, height: H, label: LABEL, body: [...back, `<g class="f1-items">${groups.join("")}</g>`] });

const L = lap();
const src = (file, { cut } = {}) => {
  let s = readFileSync(join(HERE, file), "utf8");
  if (cut) s = s.slice(0, s.indexOf(cut));
  return s.replace(/^import .*$/gm, "").replace(/^export /gm, "");
};
const LIB = `const LIB = (() => {\n${src("layout.mjs")}\n${src("wings.mjs")}\n${src("model.mjs", { cut: "if (process.argv" })}\n${src("wheeldyn.mjs")}\n${src("loft.mjs")}\n${src("linkage.mjs")}\nreturn { stateAt, lap, CAR, LEGS, WINGS, wingRings, wingSpans, WHEELS, wheelDyn, spokesSvg, loftPaths, cornerPose, rodMarkup, rockerMarkup, dragPose };\n})();\n`;
const latheSource = readFileSync(join(HERE, "..", "kit", "lathe.mjs"), "utf8").replace(/^import .*$/m, "").replace(/^export /gm, "");
const latheScript = `const G = (() => {${latheSource}\nreturn { viewOf, scaleOf, frameAlong, frameOf, pointOf, disc, sphereOf, circleOf, arcOf, ribsOf, dotsOf, spokesOf, prismOf, dot3, add3, sub3, mul3, unit3, cross3, len3, lightOf, toneOf, radialOf };})();\n`;

const DATA = { P, V, HEAVE: HEAVE_MAX, HEAVE_MM, DIALS, BELTS, SOC: SOC_LEDS, CORNERS, SCALE: X.KS };
const LIVE = readFileSync(join(HERE, "live.js"), "utf8").replace("__DATA__", JSON.stringify(DATA));

// focus rules: the chosen system lights up, everything else steps back to a ghost
const SYSTEMS = [["aero", "Aero"], ["pu", "Power unit"], ["brake", "Brakes"], ["susp", "Suspension"], ["tyre", "Tyres"]];
const off = SYSTEMS.map(([id]) => `.f1-stage[data-focus="${id}"] .it:not([data-sys="${id}"])`).join(",");
const on = SYSTEMS.map(([id]) => `.f1-stage[data-focus="${id}"] .it[data-sys="${id}"]`).join(",");
const onLight = SYSTEMS.map(([id]) => `.iso[data-theme="light"] .f1-stage[data-focus="${id}"] .it[data-sys="${id}"]`).join(",");
const focusCss =
  `${off}{--mech-shade-0:var(--mech-paper);--mech-shade-1:var(--mech-paper);--mech-shade-2:var(--mech-paper);--mech-shade-3:var(--mech-paper);--mech-top:var(--mech-paper);--mech-hi:var(--mech-faint);--mech-mid:var(--mech-faint);--mech-lo:var(--mech-faint)}` +
  `${on}{--mech-shade-0:#2c2c2c;--mech-shade-1:#363636;--mech-shade-2:#404040;--mech-shade-3:#4a4a4a;--mech-top:#585858;--mech-hi:var(--mech-lit);--mech-mid:var(--mech-hi)}` +
  `${onLight}{--mech-shade-0:#bdbdb8;--mech-shade-1:#c9c9c4;--mech-shade-2:#d5d5d0;--mech-shade-3:#e0e0db;--mech-top:#ececE8}`;
const CSS = readFileSync(join(HERE, "f1.css"), "utf8") + focusCss;

const cell = (key, label, unit = "") => `<div><dt>${label}</dt><dd><span data-v="${key}">–</span>${unit ? `<small>${unit}</small>` : ""}</dd></div>`;
const deck = `
<div class="f1-deck">
  <div class="f1-controls" role="group" aria-label="Show one system">
    <button class="f1-btn" type="button" data-play aria-pressed="false">Pause</button>
    <span class="f1-spacer"></span>
    ${SYSTEMS.map(([id, label]) => `<button class="f1-btn" type="button" data-focus-btn="${id}" aria-pressed="false">${label}</button>`).join("")}
  </div>
  <div class="f1-bar" data-bar tabindex="0" role="slider" aria-label="Position in the lap. Arrow keys move, space pauses." aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
    <svg data-trace viewBox="0 0 1000 64" preserveAspectRatio="none" aria-hidden="true"><path data-z d=""/><path data-brake d=""/><path data-speed d=""/></svg>
  </div>
  <div class="f1-bar-key"><span class="k-speed">Speed</span><span class="k-z">Z mode, wings closed</span><span class="k-brake">Braking</span><span>Lap of ${L.lapTime.toFixed(0)} s · ${(L.length / 1000).toFixed(1)} km · drag the line</span></div>
  <dl class="f1-grid">
    ${cell("kmh", "Speed", "km/h")}${cell("gear", "Gear · rpm")}${cell("mode", "Aero mode")}${cell("down", "Downforce", "kN")}${cell("drag", "Drag", "kN")}${cell("lat", "Cornering", "g")}${cell("long", "Accel", "g")}
    ${cell("ice", "Engine", "kW")}${cell("k", "MGU-K", "kW")}${cell("soc", "Battery")}${cell("tf", "Front discs", "°C")}${cell("tr", "Rear discs", "°C")}${cell("travel", "Ride drop", "mm")}
  </div>
</div>`;

const CAPTION =
  "A 2026-style car on a test cell that replays one lap of a circuit we made up (4.8 km, 75 s). Each wheel stands on its own belt over a load cell, and its dial shows the load that wheel carries. As speed builds the flaps close, downforce presses the car down and it sinks on its springs; under braking the load moves to the front wheels, and in a corner to the outside ones. The V6 and the MGU-K together make about 750 kW; the battery fills under braking and empties on the straights. All numbers are approximate. Wheel and belt motion is drawn at 1/25 of true speed, and the body's drop is drawn four times larger than it is.";

const html =
  `<style>${CSS}</style>` +
  k.plateHtml({
    fig: "Fig 1",
    title: "F1 car on a test cell",
    hint: "Drag the lap line",
    readout: "start straight",
    keys: [
      { mark: "lit", label: "Flaps that turn: closed in corners and braking, flat on straights" },
      { mark: "raised", label: "Four wheel belts on load cells, with a dial each" },
      { mark: "dotted", label: "Battery charge lights, in front of the engine" },
    ],
    caption: CAPTION,
    body: `<div class="iso-stage f1-stage" tabindex="0" role="group" aria-label="Formula 1 car on a lap-replay test cell. Use the buttons below to light one system.">${svg}</div>${deck}`,
  });
const name = THEME === "light" ? "f1-car-light.html" : "f1-car.html";
writeFileSync(join(HERE, name), k.pageHtml({ title: "F1 car", theme: THEME, body: html, script: kitScript() + latheScript + LIB + LIVE, width: 1060 }));
console.log("wrote", name, R.items.length, "items", "scale", X.KS.toFixed(3));
// Pairs the audit flags as interlocked that are two parts meeting at a tangent line or a point. Each was looked at in the
// 8x close-ups (hub, spokes and rim lip meeting; the damper's top ball on its tower; a wishbone's two legs leaving one ball;
// a half-shaft leaving its output flange): the overlap is a sliver under 7 px^2 where one outline stops on the other.
const re = (rx) => (name) => rx.test(name);
const ALLOW = [
  [re(/^spokes\./), re(/^(rim|hub)\./)],
  [re(/^ball\.[fr][lr]\.D$/), re(/^([fr][lr]\.barrel|tower\.)/)],
  [re(/^[fr][lr]\.barrel$/), re(/^tower\./)],
  [re(/^[fr][lr]\.lo1$/), re(/^[fr][lr]\.lo2$/)],
  [re(/^[fr][lr]\.drive$/), re(/^cv\./)],
];
A.auditOrExit(R, P, { allow: ALLOW });
