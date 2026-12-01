// A convex solid from rings of 3D points, shaded flat in the kit's four tones. Pure: it needs only a screen
// projection `at`, the kit's `pathOf` and `toneOf`, and the unit direction to the viewer `V`. The build and the
// live page both use it, so a flap that turns is drawn by the same code that drew it at rest.
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const unit = (a) => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

const signed = (poly) => poly.reduce((a, [x, y], i) => { const [x2, y2] = poly[(i + 1) % poly.length]; return a + x * y2 - x2 * y; }, 0);
const oriented = (pts) => (signed(pts) < 0 ? [...pts].reverse() : pts);

export function loftPaths(rings, env) {
  const { at, pathOf, toneOf, V } = env;
  const n = rings[0].length;
  const m = rings.length;
  const all = rings.flat();
  const centre = all.reduce((a, p) => add(a, p), [0, 0, 0]).map((v) => v / all.length);
  const faces = [];
  const addFace = (pts, ids) => {
    const c = pts.reduce((a, p) => add(a, p), [0, 0, 0]).map((v) => v / pts.length);
    let normal = [0, 0, 0];
    for (let i = 0; i < pts.length; i++) normal = add(normal, cross(pts[i], pts[(i + 1) % pts.length]));
    normal = unit(normal);
    if (dot(normal, sub(c, centre)) < 0) normal = normal.map((v) => -v);
    faces.push({ pts, ids, normal, vis: dot(normal, V) > 1e-9 });
  };
  for (let j = 0; j < m - 1; j++) {
    for (let i = 0; i < n; i++) {
      const i2 = (i + 1) % n;
      addFace([rings[j][i], rings[j][i2], rings[j + 1][i2], rings[j + 1][i]], [[j, i], [j, i2], [j + 1, i2], [j + 1, i]]);
    }
  }
  addFace(rings[0], rings[0].map((_, i) => [0, i]));
  addFace(rings[m - 1], rings[m - 1].map((_, i) => [m - 1, i]));
  const key = (a, b) => (a[0] * 1000 + a[1] < b[0] * 1000 + b[1] ? `${a}|${b}` : `${b}|${a}`);
  const edges = new Map();
  faces.forEach((face, fi) => {
    face.ids.forEach((id, i) => {
      const nid = face.ids[(i + 1) % face.ids.length];
      const kk = key(id, nid);
      if (!edges.has(kk)) edges.set(kk, { a: rings[id[0]][id[1]], b: rings[nid[0]][nid[1]], faces: [] });
      edges.get(kk).faces.push(fi);
    });
  });
  const tones = faces.map((f) => (f.vis ? toneOf(f.normal) : -1));
  const buckets = [[], [], [], [], []];
  const fill = [];
  faces.forEach((face, fi) => {
    if (!face.vis) return;
    const d = pathOf(oriented(face.pts.map(at)), true);
    fill.push(d);
    buckets[tones[fi]].push(d);
  });
  const outline = [];
  const crease = [];
  for (const e of edges.values()) {
    const vis = e.faces.filter((fi) => faces[fi].vis);
    if (!vis.length) continue;
    const d = pathOf([at(e.a), at(e.b)]);
    if (vis.length === 1) outline.push(d);
    else if (e.faces.length === 2 && tones[e.faces[0]] !== tones[e.faces[1]] && (tones[e.faces[0]] === 4 || tones[e.faces[1]] === 4)) crease.push(d);
  }
  return { fill: fill.join(""), outline: outline.join(""), crease: crease.join(""), top: buckets[4].join(""), shades: buckets.slice(0, 4).map((b) => b.join("")), seamless: true };
}
