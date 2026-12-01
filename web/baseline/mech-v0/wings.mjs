// Wing elements. Pure data and one pure function, used by the build (rest pose) and by the live page (every frame).
// Angle is in degrees, trailing edge up (that deflects air up and pushes the car down). The chord runs toward -x.
// Every element is a plate of constant thickness, so its faces are planes the neighbours can sit on.

export const WINGS = [
  // rear wing: a fixed main plane, a flap that turns, a low beam wing
  { id: "r-main", y: [-48, 48], pivot: [-214, 82], chord: 26, thick: 1.8, fixed: 11 },
  { id: "r-flap", y: [-48, 48], pivot: [-241, 87.6], chord: 21, thick: 1.5, x: 3, z: 26 },
  { id: "r-beam", y: [-48, 48], pivot: [-230, 38], chord: 16, thick: 1.4, fixed: 8 },
  // front wing: a fixed main plane and two flaps that turn
  { id: "f-main", y: [-86, 86], pivot: [262, 8.6], chord: 20, thick: 1.5, fixed: 0 },
  { id: "f-flap1", y: [-86, -15, 15, 86], pivot: [240.6, 11.4], chord: 14, thick: 1.3, x: 4, z: 17 },
  { id: "f-flap2", y: [-86, -15, 15, 86], pivot: [225.4, 15.2], chord: 12, thick: 1.2, x: 7, z: 24 },
];

export const rad = (d) => (d * Math.PI) / 180;

// rings for loftPaths: one section (a plate in x,z) at each y end
export function wingRings(el, angle, span = [el.y[0], el.y[el.y.length - 1]]) {
  const a = rad(angle);
  const [px, pz] = el.pivot;
  const d = [-Math.cos(a), Math.sin(a)];
  const n = [Math.sin(a), Math.cos(a)];
  const t = el.thick;
  const at = (c, up) => [px + d[0] * c + n[0] * up, pz + d[1] * c + n[1] * up];
  const pts = [at(0, 0), at(0, t), at(el.chord, t), at(el.chord, 0)];
  return span.map((y) => pts.map(([x, z]) => [x, y, z]));
}

// height of the underside of a fixed element at x (for things that hang from it)
export function undersideAt(el, x) {
  const a = rad(el.fixed ?? 0);
  return el.pivot[1] + (el.pivot[0] - x) * Math.tan(a);
}

// the spans of an element: one stretch, or two when a nose passes between them
export function wingSpans(el) {
  return el.y.length === 4 ? [[el.y[0], el.y[1]], [el.y[2], el.y[3]]] : [[el.y[0], el.y[1]]];
}
