import "@fontsource/antonio/400.css";
import "@fontsource/antonio/600.css";
import "@fontsource/antonio/700.css";
import "@fontsource/manrope/400.css";
import "@fontsource/manrope/500.css";
import "@fontsource/manrope/700.css";
import "./landing.css";
import Lenis from "lenis";
import { GATES } from "../registry";
import { ROOMS, type Room } from "./rooms";
import type { Machine } from "./machine";

// the 3D archive used to be the site's index; send its old deep links (#/archive/<slug>) to where it lives now
const toArchive = () => { if (location.hash.startsWith("#/archive/")) location.replace("/front-door.html" + location.hash); };
toArchive();
addEventListener("hashchange", toArchive);

const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = <T extends Element = HTMLElement>(s: string, root: ParentNode = document) => root.querySelector(s) as T;
const $$ = <T extends Element = HTMLElement>(s: string, root: ParentNode = document) => [...root.querySelectorAll(s)] as T[];
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const range = (p: number, a: number, b: number) => clamp((p - a) / (b - a));
const ease = (t: number) => 1 - Math.pow(1 - t, 3);
const easeIO = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
if (reduced) document.documentElement.classList.add("reduced");

// ———————————— split titles into words and letters ————————————
for (const el of $$("[data-split]")) {
  const words = (el.textContent ?? "").trim().split(/\s+/);
  el.setAttribute("aria-label", words.join(" "));
  el.innerHTML = words
    .map((w, wi) => `<span class="w" aria-hidden="true">${[...w].map((ch, ci) => `<span class="ch" style="--i:${wi * 4 + ci}">${esc(ch)}</span>`).join("")}</span>`)
    .join(" ");
}
// the big rule line
{
  const line = $(".s-rule__line");
  const words = (line.textContent ?? "").trim().split(/\s+/);
  line.setAttribute("aria-label", words.join(" "));
  line.innerHTML = words.map((w) => `<span class="w" aria-hidden="true"><span>${esc(w)}</span></span>`).join(" ");
}

// ———————————— gate figures, read from the registry (MEASURED, with their source) ————————————
{
  const dl = $("[data-gates]");
  dl.innerHTML = GATES.testsPassed
    .map((g) => `<dt>${esc(g.gate)} tests passed</dt><dd data-count="${g.n}">${g.n}</dd>`)
    .concat(GATES.criteria.map((c) => `<dt>${esc(c.gate)} verdict</dt><dd class="small">${esc(c.verdict)}</dd>`))
    .join("");
  $("[data-gates-src]").textContent = `MEASURED · ${GATES.source}`;
}

// ———————————— the room cards ————————————
const cardsEl = $("[data-rooms]");
cardsEl.innerHTML = ROOMS.map(
  (r, i) => `
  <article class="room" style="--k:${i}" data-room="${r.slug}">
    <div class="room__media">
      ${r.media.video ? `<video data-src="${r.media.video}" poster="${r.media.poster}" muted loop playsinline preload="none"></video>` : `<img src="${r.media.poster}" alt="" loading="lazy" />`}
    </div>
    <div class="room__body">
      <div class="room__row">
        <a href="#rooms/${r.slug}" class="room__title" data-open="${r.slug}"><span class="roll" data-text="${esc(r.title)}"><span>${esc(r.title)}</span></span></a>
        <span class="room__icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M6 18 18 6M8 6h10v10" /></svg></span>
      </div>
      <p>${esc(r.short)}</p>
    </div>
  </article>`,
).join("");

// ———————————— preloader ————————————
const loadEl = $("[data-load]");
const loadBar = $("[data-load-bar]");
const heroVideo = $<HTMLVideoElement>(".s-hero__film video");
heroVideo.src = heroVideo.dataset.src!;
let shownLoad = 0;
let targetLoad = 0;
const fonts = document.fonts.ready.then(() => (targetLoad = Math.max(targetLoad, 45)));
const vid = new Promise<void>((res) => {
  if (heroVideo.readyState >= 3) return res();
  heroVideo.addEventListener("canplay", () => res(), { once: true });
  setTimeout(res, 3000); // never hold the page hostage to a video
}).then(() => (targetLoad = 100));
void fonts;
(function tick() {
  shownLoad += (targetLoad - shownLoad) * (reduced ? 1 : 0.08) + 0.3;
  shownLoad = Math.min(shownLoad, targetLoad === 100 ? 100 : 92);
  loadEl.textContent = String(Math.floor(shownLoad)).padStart(2, "0");
  loadBar.style.transform = `scaleX(${shownLoad / 100})`;
  if (shownLoad >= 99.5) {
    document.body.classList.remove("is-loading");
    document.body.classList.add("is-ready");
    heroVideo.play().catch(() => {});
    return;
  }
  requestAnimationFrame(tick);
})();
void vid;

// ———————————— smooth scroll ————————————
const lenis = reduced ? null : new Lenis({ lerp: 0.085, wheelMultiplier: 0.9, smoothWheel: true });
// a pinned section is entered part-way, where its content is already on screen
const LAND: Record<string, number> = { machine: 0.25, rule: 0.3, reel: 0.15, rooms: 0.75 };
const goTo = (target: string) => {
  const el = target === "top" ? null : document.getElementById(target);
  if (target !== "top" && !el) return;
  let y = 0;
  if (el) {
    y = el.getBoundingClientRect().top + scrollY;
    if (el.hasAttribute("data-pin")) y += (el.offsetHeight - innerHeight) * (LAND[target] ?? 0);
  }
  if (lenis) lenis.scrollTo(y, { duration: 1.6, easing: easeIO });
  else scrollTo(0, y);
};

// ———————————— chapters menu ————————————
const chapters = $("#chapters");
const setMenu = (open: boolean) => {
  chapters.setAttribute("aria-hidden", String(!open));
  document.body.classList.toggle("menu-open", open);
  $$("[data-chapters-open]").forEach((b) => b.setAttribute("aria-expanded", String(open)));
  if (open) { lenis?.stop(); $("a", chapters).focus({ preventScroll: true }); } else lenis?.start();
};
$$("[data-chapters-open]").forEach((b) => b.addEventListener("click", () => setMenu(chapters.getAttribute("aria-hidden") === "true")));
$("[data-chapters-close]").addEventListener("click", () => setMenu(false));
chapters.addEventListener("click", (e) => { if (e.target === chapters) setMenu(false); });
$$("[data-goto]").forEach((a) =>
  a.addEventListener("click", (e) => {
    e.preventDefault();
    setMenu(false);
    goTo(a.dataset.goto!);
  }),
);

// ———————————— room overlay ————————————
const overlay = $(".pf-overlay");
const overlayInner = $("[data-overlay]");
function openRoom(r: Room) {
  overlayInner.innerHTML = `
    <div class="ov__head">
      <div class="tag tag--light"><i></i>${esc(r.owner)}</div>
      <h2 id="ov-title" class="display"><em>${r.index}</em>${esc(r.title)}</h2>
    </div>
    <figure class="ov__media">
      ${r.media.video ? `<video src="${r.media.video}" poster="${r.media.poster}" muted loop playsinline autoplay></video>` : `<img src="${r.media.poster}" alt="${esc(r.media.alt)}" />`}
      <figcaption class="prov prov--light">${esc(r.media.prov)}</figcaption>
    </figure>
    <div class="ov__body">
      ${r.body.map((p) => `<p>${esc(p)}</p>`).join("")}
      <ul class="ov__links">
        ${r.links.map((l) => `<li><a href="${esc(l.href)}" ${l.href.startsWith("http") ? 'target="_blank" rel="noopener"' : ""}><span class="roll" data-text="${esc(l.label)}"><span>${esc(l.label)}</span></span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 18 18 6M8 6h10v10" /></svg></a>${l.note ? `<small>${esc(l.note)}</small>` : ""}</li>`).join("")}
      </ul>
    </div>`;
  overlay.setAttribute("aria-hidden", "false");
  document.body.classList.add("overlay-open");
  lenis?.stop();
  history.replaceState(null, "", `#rooms/${r.slug}`);
  $<HTMLButtonElement>("[data-overlay-close]").focus({ preventScroll: true });
}
function closeRoom() {
  if (overlay.getAttribute("aria-hidden") === "true") return;
  overlay.setAttribute("aria-hidden", "true");
  document.body.classList.remove("overlay-open");
  lenis?.start();
  $$("video", overlayInner).forEach((v) => (v as HTMLVideoElement).pause());
  history.replaceState(null, "", location.pathname);
}
cardsEl.addEventListener("click", (e) => {
  const card = (e.target as HTMLElement).closest<HTMLElement>("[data-room]");
  if (!card) return;
  e.preventDefault();
  const r = ROOMS.find((x) => x.slug === card.dataset.room);
  if (r) openRoom(r);
});
$("[data-overlay-close]").addEventListener("click", closeRoom);
addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeRoom(); setMenu(false); }
});
{
  const m = location.hash.match(/^#rooms\/(.+)$/);
  const r = m && ROOMS.find((x) => x.slug === m[1]);
  if (r) openRoom(r);
}

// ———————————— lazy videos: play only while on screen ————————————
const vidIO = new IntersectionObserver(
  (entries) => {
    for (const en of entries) {
      const v = en.target as HTMLVideoElement;
      if (en.isIntersecting) {
        if (!v.src && v.dataset.src) v.src = v.dataset.src;
        if (!reduced || v === heroVideo) v.play().catch(() => {});
      } else v.pause();
    }
  },
  { rootMargin: "200px 0px" },
);
$$<HTMLVideoElement>("video[data-src]").forEach((v) => v !== heroVideo && vidIO.observe(v));

// cards: play their film on hover
$$<HTMLElement>(".room").forEach((card) => {
  const v = $<HTMLVideoElement>("video", card);
  if (!v) return;
  card.addEventListener("pointerenter", () => { if (!v.src) v.src = v.dataset.src!; v.play().catch(() => {}); });
  card.addEventListener("pointerleave", () => v.pause());
});

// ———————————— reveals ————————————
const revealIO = new IntersectionObserver(
  (entries) => entries.forEach((en) => en.isIntersecting && (en.target.classList.add("in"), revealIO.unobserve(en.target))),
  { threshold: 0.18 },
);
$$("[data-reveal], [data-rise], .tag, .s-reel__head p, .s-machine [data-split], .s-rooms [data-split]").forEach((el) => revealIO.observe(el));

// count the gate figures up when they arrive
const countIO = new IntersectionObserver((entries) => {
  for (const en of entries) {
    if (!en.isIntersecting) continue;
    countIO.unobserve(en.target);
    const el = en.target as HTMLElement;
    const n = Number(el.dataset.count);
    if (reduced) continue;
    const t0 = performance.now();
    const step = (now: number) => {
      const t = clamp((now - t0) / 1400);
      el.textContent = String(Math.round(n * ease(t)));
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
}, { threshold: 0.6 });
$$("[data-count]").forEach((el) => countIO.observe(el));

// ———————————— pinned sections: progress 0..1 while the pin holds ————————————
interface Pin { el: HTMLElement; top: number; len: number; p: number; onP?: (p: number) => void }
const pins: Pin[] = $$<HTMLElement>("[data-pin]").map((el) => ({ el, top: 0, len: 1, p: -1 }));
function measure() {
  const vh = innerHeight;
  for (const pin of pins) {
    const r = pin.el.getBoundingClientRect();
    pin.top = r.top + scrollY;
    pin.len = Math.max(1, pin.el.offsetHeight - vh);
  }
  measureReel();
}

// hero
const hero = pins.find((p) => p.el.classList.contains("s-hero"))!;
const heroFilm = $(".s-hero__film");
const heroTitle = $(".s-hero__title");
const wipeBands = $$(".s-hero .wipe__b");
hero.onP = (p) => {
  const a = range(p, 0, 0.55);
  const inset = 12 + a * 40;
  heroFilm.style.clipPath = `inset(${inset}px ${inset}px ${inset}px ${inset}px round ${5 + a * 8}px)`;
  heroFilm.style.transform = `scale(${1 + a * 0.06})`;
  heroTitle.style.transform = `translate(-50%, -50%) scale(${1 - a * 0.18})`;
  heroTitle.style.letterSpacing = `${-0.01 + a * 0.04}em`;
  heroTitle.style.opacity = String(1 - range(p, 0.45, 0.62));
  // three skewed bands sweep up from the bottom right
  wipeBands.forEach((b, i) => {
    const t = easeIO(range(p, 0.42 + i * 0.09, 0.82 + i * 0.06));
    b.style.transform = `translate3d(${(1 - t) * 135}%, 0, 0) skewX(-10deg)`;
  });
};

// skewed stripe wipe paper → dark
const sw = pins.find((p) => p.el.classList.contains("s-wipe"))!;
const swBands = $$(".s-wipe .sw");
sw.onP = (p) => {
  swBands.forEach((b, i) => {
    const t = easeIO(range(p, i * 0.12, 0.55 + i * 0.12));
    b.style.transform = `translateX(${(1 - t) * 130 - 15}%) skewX(-10deg)`;
  });
};

// machine
const machinePin = pins.find((p) => p.el.id === "machine")!;
const machineCanvas = $<HTMLCanvasElement>("[data-machine]");
let machine: Machine | null = null;
let machineLoading = false;
machinePin.onP = (p) => machine?.setProgress(p);
new IntersectionObserver(
  async ([en]) => {
    if (en.isIntersecting && !machine && !machineLoading) {
      machineLoading = true;
      const { createMachine } = await import("./machine");
      machine = createMachine(machineCanvas, { reduced, onState: (s) => ($("[data-machine-state]").textContent = s) });
      machine.setProgress(Math.max(0, machinePin.p));
    }
    machine?.setActive(en.isIntersecting);
  },
  { rootMargin: "300px 0px" },
).observe(machinePin.el);

// the rule: the giant line runs right to left while pinned
const rule = pins.find((p) => p.el.id === "rule")!;
const ruleLine = $(".s-rule__line");
const ruleBg = $(".s-rule__bg");
const ruleWipe = $$(".s-rule .wipe__b");
rule.onP = (p) => {
  const w = ruleLine.scrollWidth;
  const x = innerWidth * 0.9 - p * (w + innerWidth * 0.3);
  ruleLine.style.transform = `translate3d(${x}px, -50%, 0)`;
  ruleBg.style.transform = `scale(${1.12 - p * 0.08})`;
  ruleWipe.forEach((b, i) => {
    const t = easeIO(range(p, 0.72 + i * 0.07, 0.95 + i * 0.025));
    b.style.transform = `translate3d(${(1 - t) * 135}%, 0, 0) skewX(-10deg)`;
  });
};

// the reel: a horizontal strip while pinned
const reel = pins.find((p) => p.el.id === "reel")!;
const reelTrack = $("[data-reel]");
let reelSpan = 0;
function measureReel() {
  reelSpan = Math.max(0, reelTrack.scrollWidth - innerWidth + 64);
}
reel.onP = (p) => {
  reelTrack.style.transform = `translate3d(${-easeIO(p) * reelSpan}px,0,0)`;
  const figs = $$("figure", reelTrack);
  const n = figs.length;
  figs.forEach((f, i) => {
    const off = (i / Math.max(1, n - 1) - p) * 2;
    f.style.setProperty("--skew", `${clamp(off, -1, 1) * -4}deg`);
  });
};

// the rooms: cards slide in from the right, one after another
const rooms = pins.find((p) => p.el.id === "rooms")!;
const roomCards = $$(".room");
rooms.onP = (p) => {
  roomCards.forEach((c, i) => {
    const t = ease(range(p, 0.02 + i * 0.16, 0.42 + i * 0.16));
    c.style.transform = `translate3d(${(1 - t) * 60}vw,0,0) rotate(${(1 - t) * 4}deg)`;
    c.style.opacity = String(0.2 + t * 0.8);
  });
};

// ghost strip parallax
const ghosts = $$<HTMLElement>("[data-parallax]");

// header tone: light logo over dark sections
const logo = $(".pf-logo");
const head = $(".pf-head");
const darkSections = $$("[data-pin]").filter((el) => !el.classList.contains("s-paper") && !el.classList.contains("s-wipe"));

function frame() {
  const y = scrollY;
  for (const pin of pins) {
    const p = reduced ? clamp((y - pin.top) / pin.len) : clamp((y - pin.top) / pin.len);
    if (Math.abs(p - pin.p) > 0.0001) {
      pin.p = p;
      pin.el.style.setProperty("--p", p.toFixed(4));
      pin.onP?.(p);
    }
  }
  for (const g of ghosts) {
    const r = g.parentElement!.getBoundingClientRect();
    g.style.transform = `translate3d(${(r.top * Number(g.dataset.parallax))}px, 0, 0)`;
  }
  // which section is under the header
  const probe = 40;
  const onDark = darkSections.some((el) => {
    const r = el.getBoundingClientRect();
    if (el === hero.el) return r.top <= probe && r.bottom > probe && hero.p < 0.7;
    return r.top <= probe && r.bottom > probe;
  }) || $(".pf-foot").getBoundingClientRect().top <= probe
    || (sw.p > 0.55 && sw.p < 1 && sw.el.getBoundingClientRect().top <= 0);
  logo.classList.toggle("on-dark", onDark);
  head.classList.toggle("on-dark", onDark);
}

function raf(t: number) {
  lenis?.raf(t);
  frame();
  requestAnimationFrame(raf);
}
measure();
addEventListener("resize", measure);
document.fonts.ready.then(measure);
addEventListener("load", measure);
requestAnimationFrame(raf);
