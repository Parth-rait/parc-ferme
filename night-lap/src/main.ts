import "@fontsource/inter-tight/300.css";
import "@fontsource/inter-tight/400.css";
import "@fontsource/inter-tight/500.css";
import "@fontsource/inter-tight/800.css";
import "lenis/dist/lenis.css";
import "./night.css";
import Lenis from "lenis";
import { DESTINATIONS, STOP_PAGES, TINT_HEX, type StopPage } from "./links";
import { HALF, STOPS, cornerAt, distanceAt } from "./lap";
import { createNight, type Frame, type HoldId } from "./night";

// The page: scroll drives half a night lap of Shanghai. This file turns scroll into a frame for the scene, runs the
// opening (the circuit from above, then down to the car), the course map, the stop panels and the end of the page.

const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const lowPower = window.matchMedia("(max-width: 719px), (pointer: coarse)").matches;
// The end of the page: a tail page you scroll back from (default), or a loop back to the grid (?end=loop), kept to try both.
const LOOP = new URLSearchParams(location.search).get("end") === "loop";

const $ = <T extends HTMLElement = HTMLElement>(s: string) => document.querySelector(s) as T;
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const ramp = (x: number, a: number, b: number) => clamp01((x - a) / (b - a));
const smooth = (x: number) => x * x * (3 - 2 * x);
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const titleHtml = (pg: StopPage) => {
  const h = `<span class="h-heavy">${esc(pg.heavy)}</span>`;
  const l = `<span class="h-light">${esc(pg.light)}</span>`;
  return pg.heavyFirst ? `${h} ${l}` : `${l} ${h}`;
};
const pageOf = (id: string) => STOP_PAGES.find((s) => s.id === id)!;
const stopOf = (id: string) => STOPS.find((s) => s.id === id)!;
const holdMid = (id: string) => {
  const s = stopOf(id);
  return s.arrive + (s.leave - s.arrive) * (id === "halo" ? 0.35 : 0.5);
};

// ———————————— nav and finish links ————————————
$("#nav").innerHTML = DESTINATIONS.map((d) => `<a href="${esc(d.href)}">${esc(d.navLabel)}</a>`).join("");
$("#finish-links").innerHTML = DESTINATIONS.map((d, i) => {
  const [first, ...rest] = d.title.split(" ");
  const name = rest.length ? `<span class="h-heavy">${esc(first)}</span> <span class="h-light">${esc(rest.join(" "))}</span>` : `<span class="h-heavy">${esc(first)}</span>`;
  return `<a class="finish-link" href="${esc(d.href)}" style="--tint:${TINT_HEX[d.tint]}"><span class="label">${String(i + 1).padStart(2, "0")}</span><strong>${name}</strong><em>${esc(d.desc)}</em><i aria-hidden="true">»</i></a>`;
}).join("");

// ———————————— scroll ————————————
const space = $("#top");
space.style.height = "1000vh";
if (LOOP) document.body.classList.add("loop");
const lenis = reduced ? null : new Lenis({ autoRaf: false, lerp: 0.085, wheelMultiplier: 0.9, touchMultiplier: 1.4 });
const scrollY = () => (lenis ? lenis.scroll : window.scrollY);
const lapMax = () => Math.max(1, space.offsetHeight - window.innerHeight);
const scrollToP = (p: number, immediate = false) => {
  const y = p * lapMax();
  if (lenis) lenis.scrollTo(y, { immediate, duration: immediate ? 0 : 1.6, force: true });
  else window.scrollTo({ top: y, behavior: "auto" });
};
let lastInput = 0;
for (const ev of ["wheel", "touchstart", "touchmove", "keydown", "pointerdown"]) window.addEventListener(ev, () => (lastInput = performance.now()), { passive: true });
document.querySelectorAll<HTMLElement>("[data-goto]").forEach((el) =>
  el.addEventListener("click", (e) => {
    e.preventDefault();
    scrollToP(Number(el.dataset.goto));
  }),
);

// ———————————— the scene ————————————
const night = createNight($("#gl") as HTMLCanvasElement, {
  lowPower,
  screens: Object.fromEntries(STOP_PAGES.map((p) => [p.id, p.screen])) as Record<HoldId, string>,
  tints: Object.fromEntries(STOP_PAGES.map((p) => [p.id, TINT_HEX[p.tint]])) as Record<HoldId, string>,
});
window.addEventListener("resize", () => night.resize());
const loading = $("#loading");
const loadingBar = $("#loading-bar");
let fake = 0;
const fakeTimer = window.setInterval(() => {
  fake = Math.min(fake + (0.9 - fake) * 0.08, 0.9);
  loadingBar.style.transform = `scaleX(${fake})`;
}, 60);
night.ready
  .then(() => {
    loadingBar.style.transform = "scaleX(1)";
    loading.classList.add("done");
    document.body.classList.add("ready");
    startOpening();
  })
  .catch((err) => {
    console.error("Could not load the circuit", err);
    loading.querySelector(".loading-label")!.textContent = "The circuit models are missing: see night-lap/public/models/README.md";
    // the front door still has to open the doors without the lap
    loading.querySelector(".loading-bar")?.remove();
    const doors = document.createElement("nav");
    doors.className = "loading-links";
    doors.setAttribute("aria-label", "Destinations");
    for (const d of DESTINATIONS) {
      const a = document.createElement("a");
      a.href = d.href;
      a.textContent = d.title;
      doors.append(a);
    }
    loading.append(doors);
  })
  .finally(() => window.clearInterval(fakeTimer));

// ———————————— the overhead view: one animated value shared by the opening, the map and the loop ————————————
let aerial = 0;
let aerialAnim: { from: number; to: number; t0: number; ms: number; done?: () => void } | null = null;
let timeScale = 1;
function flyAerial(to: number, ms: number, done?: () => void) {
  if (reduced) {
    aerial = to;
    aerialAnim = null;
    done?.();
    return;
  }
  aerialAnim = { from: aerial, to, t0: performance.now(), ms, done };
}
function stepAerial(now: number, dt: number) {
  if (!aerialAnim) return;
  aerialAnim.t0 -= dt * 1000 * (timeScale - 1); // a scroll or key during the opening hurries it along
  const t = clamp01((now - aerialAnim.t0) / aerialAnim.ms);
  const e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  aerial = aerialAnim.from + (aerialAnim.to - aerialAnim.from) * e;
  if (t >= 1) {
    const done = aerialAnim.done;
    aerialAnim = null;
    done?.();
  }
}

// ———————————— opening: the circuit from above, its three stops pinned, then down onto the car ————————————
let opening = false;
function startOpening() {
  if (reduced || scrollY() > 10) {
    document.body.classList.add("opened");
    return;
  }
  opening = true;
  aerial = 1;
  lenis?.stop();
  document.body.classList.add("opening");
  const hurry = () => (timeScale = 4);
  window.addEventListener("wheel", hurry, { once: true, passive: true });
  window.addEventListener("touchstart", hurry, { once: true, passive: true });
  window.addEventListener("keydown", hurry, { once: true });
  window.setTimeout(() => {
    document.body.classList.add("descending");
    flyAerial(0, 3400, () => {
      opening = false;
      timeScale = 1;
      document.body.classList.remove("opening", "descending");
      document.body.classList.add("opened");
      lenis?.start();
    });
  }, 1700 / 1);
}

// ———————————— pins over the overhead view ————————————
const pins = $("#pins");
pins.innerHTML =
  STOP_PAGES.map(
    (pg) =>
      `<button type="button" class="pin" data-stop="${pg.id}" style="--tint:${TINT_HEX[pg.tint]}" tabindex="-1"><b>${pg.index}</b><span>${esc(pg.title)}</span></button>`,
  ).join("") + `<span class="pin pin-car" data-car><i></i></span><span class="pin pin-start" data-start><span>Grid</span></span>`;
const pinEls = Array.from(pins.querySelectorAll<HTMLElement>("[data-stop]"));
const pinCar = pins.querySelector<HTMLElement>("[data-car]")!;
const pinStart = pins.querySelector<HTMLElement>("[data-start]")!;
function placePins(d: number) {
  const show = aerial > 0.55;
  pins.classList.toggle("on", show);
  if (!show) return;
  for (const el of pinEls) {
    const s = night.roadAt(stopOf(el.dataset.stop!).d);
    el.style.transform = `translate(${s.x.toFixed(1)}px, ${s.y.toFixed(1)}px)`;
  }
  const c = night.roadAt(d);
  pinCar.style.transform = `translate(${c.x.toFixed(1)}px, ${c.y.toFixed(1)}px)`;
  const g = night.roadAt(0);
  pinStart.style.transform = `translate(${g.x.toFixed(1)}px, ${g.y.toFixed(1)}px)`;
}

// ———————————— frame from scroll ————————————
const START = stopOf("start");
function frameAt(p: number, speed: number, accel: number, time: number): Frame {
  const d = distanceAt(p);
  const reveal = ramp(p, 0, START.leave);
  // the five lights come on through the second half of the reveal, then go out as the car leaves
  const lights = reveal < 0.5 ? 0 : reveal < 0.995 ? Math.min(5, Math.floor(ramp(reveal, 0.5, 0.95) * 5) + 1) : -1;
  let hold = 0;
  let holdId: HoldId | null = null;
  let holdT = 0;
  for (const s of STOPS) {
    if (s.id === "start") continue;
    const w = Math.min(ramp(p, s.arrive - 0.045, s.arrive), 1 - ramp(p, s.leave, s.leave + 0.04));
    if (w > hold) {
      hold = w;
      holdId = s.id as HoldId;
      holdT = clamp01((p - s.arrive) / (s.leave - s.arrive));
    }
  }
  const halo = stopOf("halo");
  return { d, speed, accel, reveal, lights, hold: smooth(hold), holdId, holdT, finale: ramp(p, halo.arrive - 0.01, 1), aerial, time };
}

// ———————————— page elements ————————————
const hero = $("#hero");
const lightsOut = $("#lights-out");
const progressBar = $("#progress");
const hudCorner = $("#hud-corner");
const hudLap = $("#hud-lap");
const hudStop = $("#hud-stop");
const hud = $(".hud");
const stopEl = $("#stop");
const stopIndex = $("#stop-index");
const stopKicker = $("#stop-kicker");
const stopTitle = $("#stop-title");
const stopLine = $("#stop-line");
const stopAction = $("#stop-action");
const stopGo = $("#stop-go") as HTMLAnchorElement;
const finish = $("#finish");
let currentStop: StopPage | null = null;

function showStop(page: StopPage | null) {
  if (page === currentStop) return;
  currentStop = page;
  if (!page) {
    stopEl.hidden = true;
    return;
  }
  stopEl.hidden = false;
  stopEl.style.setProperty("--tint", TINT_HEX[page.tint]);
  stopIndex.textContent = `${page.index} / 03`;
  stopKicker.textContent = page.kicker;
  stopTitle.innerHTML = titleHtml(page);
  stopLine.textContent = page.line;
  stopAction.textContent = page.action;
  stopGo.href = page.href;
}

let panelSide = "left";
function updatePage(p: number, f: Frame) {
  progressBar.style.transform = `scaleX(${p})`;
  const opened = document.body.classList.contains("opened");
  const ho = opened ? 1 - ramp(p, 0.02, 0.06) : 0;
  hero.style.opacity = String(ho);
  hero.style.transform = `translateY(${-ramp(p, 0.015, 0.06) * 40}px)`;
  hero.style.visibility = ho > 0.01 ? "visible" : "hidden";
  const lo = ramp(p, START.leave - 0.004, START.leave) * (1 - ramp(p, START.leave + 0.012, START.leave + 0.03));
  lightsOut.style.opacity = String(lo);

  hudCorner.textContent = cornerAt(f.d);
  hudLap.style.transform = `scaleX(${clamp01(f.d / HALF)})`;
  hudStop.textContent = f.holdId && f.hold > 0.5 ? `Stop ${pageOf(f.holdId).index.slice(1)} of 3` : f.d < 1 ? "Grid" : "On track";

  // the stop panel: in through the hold, sliding in from its side, away from the screen it belongs to
  let card: StopPage | null = null;
  let alpha = 0;
  for (const s of STOPS) {
    if (s.id === "start") continue;
    const a = Math.min(ramp(p, s.arrive - 0.008, s.arrive + 0.01), 1 - ramp(p, s.leave - 0.006, s.leave + 0.012));
    if (a > alpha) {
      alpha = a;
      card = pageOf(s.id);
    }
  }
  if (aerial > 0.05) alpha = 0;
  showStop(alpha > 0.01 ? card : null);
  if (card && alpha > 0.01) {
    if (alpha < 0.2) {
      const sc = night.screenAt(card.id);
      panelSide = sc.visible && sc.x > window.innerWidth * 0.5 ? "left" : "right";
    }
    stopEl.dataset.side = panelSide;
    stopEl.style.setProperty("--in", String(smooth(alpha)));
    stopEl.inert = alpha < 0.6;
  }
  hud.style.opacity = String((1 - ramp(aerial, 0, 0.3)) * (document.body.classList.contains("opened") ? 1 : 0));
}

// ———————————— crossing into a page: the camera goes into the stop's screen ————————————
let diving = false;
stopGo.addEventListener("click", (e) => {
  if (!currentStop || diving) return;
  if (reduced || e.metaKey || e.ctrlKey || e.shiftKey) return; // let the browser follow the link
  e.preventDefault();
  diving = true;
  const { href, id } = currentStop;
  document.body.classList.add("diving");
  lenis?.stop();
  const t0 = performance.now();
  const step = (t: number) => {
    const a = clamp01((t - t0) / 1200);
    night.dive(a, id);
    if (a < 1) requestAnimationFrame(step);
    else window.location.href = href;
  };
  requestAnimationFrame(step);
});
// coming back with the browser's back button restores the page from cache: undo the dive
window.addEventListener("pageshow", () => {
  diving = false;
  night.dive(0, null);
  document.body.classList.remove("diving");
  lenis?.start();
});

// ———————————— course map: the same overhead view, with the stops pinned ————————————
const map = $("#map");
const mapBtn = $("#map-btn");
const mapCard = $("#map-card");
let mapOpen = false;
let mapPick: StopPage = STOP_PAGES[0];
$("#map-list").innerHTML = STOP_PAGES.map(
  (pg) => `<li><button type="button" data-stop="${pg.id}" style="--tint:${TINT_HEX[pg.tint]}"><b>${pg.index}</b>${esc(pg.title)}</button></li>`,
).join("");
function pickOnMap(pg: StopPage) {
  mapPick = pg;
  mapCard.style.setProperty("--tint", TINT_HEX[pg.tint]);
  $("#map-index").textContent = `${pg.index} / 03`;
  $("#map-kicker").textContent = pg.kicker;
  $("#map-name").innerHTML = titleHtml(pg);
  $("#map-line").textContent = pg.line;
  pinEls.forEach((el) => el.classList.toggle("picked", el.dataset.stop === pg.id));
  map.querySelectorAll<HTMLElement>(".map-list [data-stop]").forEach((el) => el.setAttribute("aria-pressed", String(el.dataset.stop === pg.id)));
}
let lastFocus: HTMLElement | null = null;
function openMap() {
  if (mapOpen || opening) return;
  mapOpen = true;
  lastFocus = document.activeElement as HTMLElement;
  lenis?.stop();
  map.hidden = false;
  document.body.classList.add("mapping");
  mapBtn.setAttribute("aria-expanded", "true");
  pinEls.forEach((el) => (el.tabIndex = 0));
  pickOnMap(currentStop ?? STOP_PAGES[0]);
  flyAerial(1, 1500);
  (map.querySelector(".map-close") as HTMLElement).focus();
}
function closeMap(go?: StopPage) {
  if (!mapOpen) return;
  mapOpen = false;
  map.hidden = true;
  mapBtn.setAttribute("aria-expanded", "false");
  pinEls.forEach((el) => (el.tabIndex = -1));
  const land = () => {
    // the jump happens while the camera is overhead, so the drop lands on the chosen stop
    if (go) scrollToP(holdMid(go.id), true);
    flyAerial(0, go ? 2400 : 1500, () => {
      document.body.classList.remove("mapping");
      lenis?.start();
    });
  };
  if (aerial < 0.99 && !reduced) flyAerial(1, 400, land);
  else land();
  lastFocus?.focus();
}
mapBtn.addEventListener("click", openMap);
map.querySelectorAll("[data-map-close]").forEach((el) => el.addEventListener("click", () => closeMap()));
$("#map-go").addEventListener("click", () => closeMap(mapPick));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && mapOpen) closeMap();
});
const onPick = (e: Event) => {
  const el = (e.target as Element).closest("[data-stop]") as HTMLElement | null;
  if (!el) return;
  const pg = pageOf(el.dataset.stop!);
  if (mapPick === pg && e.type === "click" && el.classList.contains("pin")) closeMap(pg);
  else pickOnMap(pg);
};
pins.addEventListener("click", onPick);
map.addEventListener("click", onPick);
pins.addEventListener("pointerover", (e) => mapOpen && onPick(e));

// ———————————— the end of the page ————————————
$("#back-up").addEventListener("click", () => {
  if (lenis) lenis.scrollTo(0, { duration: 6, easing: (t) => 1 - Math.pow(1 - t, 3) });
  else window.scrollTo({ top: 0 });
});
let looping = false;
function maybeLoop() {
  if (!LOOP || looping || mapOpen) return;
  const bottom = document.documentElement.scrollHeight - window.innerHeight;
  if (scrollY() < bottom - 4) return;
  looping = true;
  lenis?.stop();
  document.body.classList.add("mapping");
  flyAerial(1, 1300, () => {
    scrollToP(0, true);
    flyAerial(0, 2600, () => {
      document.body.classList.remove("mapping");
      looping = false;
      lenis?.start();
    });
  });
}

// ———————————— snap: let go near a stop and the page settles on it ————————————
let snappedAt = -1;
function maybeSnap(now: number, p: number) {
  if (!lenis || reduced || mapOpen || opening || now - lastInput < 420 || lenis.isScrolling) return;
  for (const s of STOPS) {
    if (s.id === "start") continue;
    // only a short nudge when the reader stops just short of a stop; never back against the way they were going
    const near = p > s.arrive - 0.015 && p < s.arrive;
    if (near && snappedAt !== lastInput) {
      snappedAt = lastInput;
      scrollToP(s.arrive + 0.006);
      return;
    }
  }
}

// ———————————— loop ————————————
let last = performance.now();
let lastD = 0;
let speed = 0;
let accel = 0;
let lastFrameKey = "";
function tick(now: number) {
  const dt = Math.min((now - last) / 1000, 0.1);
  last = now;
  lenis?.raf(now);
  stepAerial(now, dt);
  const p = clamp01(scrollY() / lapMax());
  const d = distanceAt(p);
  // speed and acceleration of the car from frame to frame; a jump (course map) is not driving
  const raw = dt > 0 && Math.abs(d - lastD) < 150 ? (d - lastD) / dt : 0;
  const sp = speed + (raw - speed) * Math.min(1, dt * 10);
  accel += ((sp - speed) / Math.max(dt, 1e-3) - accel) * Math.min(1, dt * 6);
  speed = sp;
  lastD = d;
  const time = reduced ? 0 : now / 1000;
  const f = frameAt(p, speed, accel, time);
  // render every frame while anything moves; otherwise at half rate for the twinkles (none at all with reduced motion)
  const key = `${p.toFixed(5)}|${aerial.toFixed(4)}|${Math.abs(speed) > 0.05}`;
  const moving = key !== lastFrameKey || aerialAnim !== null || diving;
  lastFrameKey = key;
  if (moving || (!reduced && Math.floor(now / 33) % 2 === 0)) {
    night.update(f, dt);
    night.render();
  }
  updatePage(p, f);
  placePins(f.d);
  const fin = clamp01((scrollY() - lapMax()) / (window.innerHeight * 0.7));
  finish.style.setProperty("--fin", fin.toFixed(3));
  // the last stop's card and the HUD give way to the tail page as it comes up
  const under = 1 - ramp(fin, 0, 0.3);
  stopEl.style.opacity = String(under);
  if (under < 1) hud.style.opacity = String(Number(hud.style.opacity || 1) * under);
  document.body.classList.toggle("in-finish", fin > 0.3);
  maybeSnap(now, p);
  maybeLoop();
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);

// dev only: jump to a point of the lap from the console, for checking shots
if (import.meta.env.DEV) Object.assign(window, { __go: (p: number) => scrollToP(p, true), __lenis: lenis, __lapMax: lapMax });
