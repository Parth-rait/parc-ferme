// Wheels: a tyre ring, a rim lip, hub and nut, a brake disc on its bell with a caliper straddling it, the upright.
// The turning parts (spokes, lug-nut mark, tread marks, sidewall lettering) come from wheelDyn(), a pure function the
// page calls every frame. Everything that is solid sits flush on what holds it.
import { k, G, A } from "./kitx.mjs";
import { WHEELS, RIM_R, DISC_R, wheelFrame as wf, tyreProfile, wheelDyn, spokePolys, spokesSvg, SPOKES } from "./wheeldyn.mjs";
export { WHEELS };

export function wheels(X) {
  const { at, Dots, turned, disc, annulus, box, R, P, record, S } = X;
  const env = { G, P, lineSvg: k.lineSvg, dotsSvg: k.dotsSvg, fadedSvg: k.fadedSvg, solidSvg: k.solidSvg };
  for (const w of WHEELS) {
    const F = wf(G, w);
    const h = w.w / 2;
    const { profile, slope, radius } = tyreProfile(w);
    // tyre: split into a far half and a near half (it wraps the rim and brake), each recorded as a half-annulus.
    // The near half draws the curved tread, a sidewall ring with a real hole, and the turning marks.
    const section = [[-h, RIM_R + 0.6], ...profile.slice(1, -1).map(([s, r]) => [s, r]), [h, RIM_R + 0.6]];
    void section;
    {
      const Vp = G.unit3(G.sub3(X.V, G.mul3(F.a, G.dot3(X.V, F.a))));
      const phi0 = Math.atan2(G.dot3(Vp, F.v), G.dot3(Vp, F.u));
      const Ri = RIM_R + 0.6;
      const Ro = w.R;
      const half = (shift) => {
        const outer = [], inner = [];
        for (let i = 0; i <= 18; i++) {
          const ang = phi0 + shift + (-Math.PI / 2 + (Math.PI * i) / 18);
          outer.push([Math.cos(ang) * Ro, Math.sin(ang) * Ro]);
          inner.push([Math.cos(ang) * Ri, Math.sin(ang) * Ri]);
        }
        return [...outer, ...inner.reverse()];
      };
      const nearSign = G.dot3(F.a, X.V) > 0 ? 1 : -1; // which end cap faces the viewer
      const tread = G.bandOfProfile(profile.slice(1, -1), F, P, { steps: 72, smooth: { slope, radius }, fill: "facets" });
      const rShoulder = radius(h);
      const sWall = nearSign > 0 ? [h - 0.4, h] : [-h, -h + 0.4];
      const wall = { ...G.ringBand(sWall[0], sWall[1], Ri, rShoulder, F, P, { steps: 72 }), fill: "" };
      R.put({ name: `tyre.back.${w.key}`, at: [w.x, w.y, w.z], bias: -0.5, svg: "", shapes: [R.solid(A.prism(F, half(Math.PI), -h, h, { name: `tyre.back.${w.key}`, owner: `tyre.${w.key}` }))], sys: "tyre" });
      R.put({
        name: `tyre.${w.key}`, at: [w.x, w.y, w.z], bias: 0,
        svg: S(tread, { tone: "lo", crease: "faint" }) + S(wall, { tone: "lo", crease: "faint" }) + `<g data-wheel="${w.key}">${wheelDyn(env, w, 0)}</g>`,
        shapes: [R.solid(A.prism(F, half(0), -h, h, { name: `tyre.${w.key}`, owner: `tyre.${w.key}` }))], sys: "tyre",
      });
    }
    // the rim lip sits on the tyre's bead; the hub carries the nut
    annulus(`rim.${w.key}`, F, h - 3.4, h - 1.6, RIM_R - 3.2, RIM_R + 0.6, { tone: "hi" }, { bias: 0.3, sys: "tyre", steps: 64 });
    R.put({
      name: `spokes.${w.key}`, at: [w.x, w.y + w.side * (h - 2.4), w.z], bias: 0.35,
      svg: `<g data-spokes="${w.key}">${spokesSvg(env, w, 0)}</g>`,
      shapes: spokePolys(0).map((poly, i) => R.solid(A.prism(F, poly, h - 3.2, h - 1.6, { name: `spoke.${w.key}.${i}`, owner: `spokes.${w.key}` }))),
      sys: "tyre",
    });
    disc(`hub.${w.key}`, F, h - 3.2, h - 1.2, 4.8, { tone: "mid" }, { bias: 0.4, sys: "tyre" });
    disc(`nut.${w.key}`, F, h - 1.2, h + 0.3, 2.6, { tone: "hi" }, { bias: 0.5, sys: "tyre", steps: 6 });
    // brake: a disc (with a ring that glows with heat) on a bell between the upright and the hub
    const sd = h - 9;
    // the disc and its bell are one hat-shaped part: a flat friction ring, then a short bell to the hub
    {
      const heatRing = `<path data-part="heat" data-heat="${w.key}" class="rt-heat" fill-rule="evenodd" d="${G.circleOf(F, sd + 1.6, DISC_R - 0.4, P, 56)}${G.circleOf(F, sd + 1.6, 8.4, P, 56)}" style="opacity:0"/>`;
      turned(`brakedisc.${w.key}`, F, [[sd, DISC_R], [sd + 1.6, DISC_R], [sd + 1.6, 7], [h - 3.2, 7]], { tone: "hi" }, { bias: 0.1, sys: "brake", steps: 64, extra: heatRing + Dots(G.dotsOf(F, sd + 1.6, 10.8, 18, P, { all: true }), { size: 0.4, tone: "lo" }) });
    }
    // caliper: an inboard block and an outboard block either side of the disc, a bridge over its rim, a bracket on the upright
    const W3 = (sAxial, rUp) => [w.x, w.y + w.side * sAxial, w.z + rUp];
    const yb = (s0, s1) => [Math.min(w.y + w.side * s0, w.y + w.side * s1), Math.max(w.y + w.side * s0, w.y + w.side * s1)];
    const bl = (nm, s0, s1, r0, r1, hx, tone = "mid") => { const [ya, yb2] = yb(s0, s1); box(`caliper.${nm}.${w.key}`, [w.x - hx, ya, w.z + r0], [w.x + hx, yb2, w.z + r1], { tone }, { sys: "brake", r: 0.6, steps: 2, bias: 0.2 }); };
    bl("in", sd - 3, sd - 0.4, 9, 14.8, 4.6);
    bl("out", sd + 2, sd + 4.6, 9, 14.8, 4.6);
    bl("bridge", sd - 3, sd + 4.6, 14.8, 17, 4.6, "hi");
    bl("bracket", sd - 3, sd - 0.4, 6.4, 9, 3, "lo");
    void W3;
    // the upright
    disc(`upright.${w.key}`, F, -h + 10, sd, 6.4, { tone: "mid" }, { sys: "susp", steps: 24 });
  }
}
