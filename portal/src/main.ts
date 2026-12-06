import "@fontsource/chakra-petch/300.css";
import "@fontsource/chakra-petch/400.css";
import "@fontsource/chakra-petch/500.css";
import "@fontsource/share-tech-mono/400.css";
import "./styles.css";
import { createDrive } from "./drive";
import { DESTINATIONS } from "./links";
import { stopFrames, type Frame } from "./track";
import { ART_BY_INDEX, TINT_RGB, createCardArt } from "./visuals";

// The page layer: Parth's site (preloader, mark, pill, hero, glass card, finish) over the 3D lap, driven by the timeline.
// The lap itself, and where the car is, comes from `timeline` and `drive`; this file only reads the frame and moves
// the page elements to match it.

// Copy the owner may edit: the principles (also the radio lines, one per leg), the two tracks, and the team.
const RADIO = [
  "The simulator makes the numbers. The agents explain them.",
  "Nothing from after the lap leaks into a call.",
  "Every number says where it came from: measured, inferred, modelled, cited or assumed.",
  "Wet and red-flagged races are refused, not guessed.",
  "Box, box. A person makes the call.",
];
const TRACKS = [
  {
    name: "Track A",
    text: "Real races. A Pit Wall Replay that only knows what was known at each lap, a what-if engine and decision auditor, and FIA rules with checked citations.",
  },
  { name: "Track B", text: "Simulation. A simulated 2026 world, and the Lab that optimises strategy against it." },
];
const MEETING = "They meet at one interface: the strategy backend.";
const TEAM = [
  { name: "Neeti", role: "Track A · telemetry and real-race investigation" },
  { name: "Parth", role: "Track B · simulation: the World and the Lab" },
];
const ARCHIVE_NOTE = "Built with AI build teams; see the Archive.";
const ARCHIVE_HREF = "/archive.html";
const PROJECT =
  "Parc Fermé is a small F1 strategy team of AI agents built around a lap-by-lap race simulator. It recommends dry-race pit and tyre strategy using only what was known at the time, reviews past decisions as good call, mistake, unlucky, lucky or too close to call, reports how far it can be trusted, and leaves the final call to a person.";

const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const phoneMq = window.matchMedia("(max-width: 719px)");

const $ = <T extends Element = HTMLElement>(s: string, root: ParentNode = document) => root.querySelector(s) as T;
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
/** Smoothstep from a to b. */
const ss = (x: number, a: number, b: number) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};

// ———————————— preloader ————————————
const loader = $(".loader");
const countEl = $("[data-count]");
(function buildLoaderArt() {
  const petals = $("svg .petals", loader);
  const hatch = $("svg .hatch", loader);
  let d = "";
  // twelve petals
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2;
    const r0 = 92;
    const r1 = 128 + (i % 3 === 0 ? 14 : 0);
    const w = 0.09;
    const p = (r: number, aa: number) => `${(150 + Math.cos(aa) * r).toFixed(1)} ${(150 + Math.sin(aa) * r).toFixed(1)}`;
    d += `<path d="M ${p(r0, a - w)} Q ${p(r1 + 10, a)} ${p(r0, a + w)}"/>`;
  }
  petals.innerHTML = d;
  let h = "";
  for (let y = -46; y <= 46; y += 7) {
    const half = Math.sqrt(52 * 52 - y * y);
    for (let x = -half; x < half - 6; x += 12) h += `<line x1="${150 + x}" y1="${150 + y + 3}" x2="${150 + x + 6}" y2="${150 + y - 3}"/>`;
  }
  hatch.innerHTML = h;
})();
let loaded = 0;
const bump = (n = 1) => {
  loaded = Math.min(12, loaded + n);
  countEl.textContent = String(loaded).padStart(2, "0");
};
const ticker = setInterval(() => loaded < 10 && bump(), 90);

// ———————————— the 3D stage ————————————
// Checkpoints sit close together on the opening part of the lap; parc fermé (then "Where to next") is one more
// checkpoint-spacing past the last one, not the full lap.
const AT = DESTINATIONS.map((d) => d.at);
const PARK_LAP = AT[AT.length - 1] + (AT[AT.length - 1] - AT[0]) / Math.max(1, AT.length - 1);
const drive = createDrive({
  canvas: $<HTMLCanvasElement>("#gl"),
  reduced,
  gates: DESTINATIONS.map((d) => ({ at: d.at, tint: d.tint })),
  parkLap: PARK_LAP,
});
const driveReady = drive.ready.catch((err) => console.error("Could not load the models", err));
const stops = stopFrames(AT, PARK_LAP);
const LAST = stops.count - 1; // the finish

// ———————————— scramble (Parth's glyph arrival) ————————————
const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/<>_-+=";
const scrambleToken = new WeakMap<HTMLElement, number>();
function scramble(el: HTMLElement, final: string, mirror?: HTMLElement) {
  const token = (scrambleToken.get(el) ?? 0) + 1;
  scrambleToken.set(el, token);
  const set = (s: string) => {
    el.textContent = s;
    mirror?.setAttribute("data-text", s);
  };
  if (reduced) {
    set(final);
    return;
  }
  const start = performance.now();
  const step = (now: number) => {
    if (scrambleToken.get(el) !== token) return;
    const k = Math.min(1, (now - start) / 900);
    const fixed = Math.floor(k * final.length);
    set(
      final
        .split("")
        .map((ch, i) => (i < fixed || ch === " " ? ch : GLYPHS[(Math.random() * GLYPHS.length) | 0]))
        .join(""),
    );
    if (k < 1) requestAnimationFrame(step);
    else set(final);
  };
  requestAnimationFrame(step);
}

// ———————————— navigation pill, menu, mark ————————————
const nav = $(".nav");
const pill = $("#pill");
pill.innerHTML = `<button type="button" id="about-btn" class="pill-about" aria-haspopup="dialog">About</button>` + DESTINATIONS.map((d) => `<a href="${esc(d.href)}">${esc(d.navLabel)}</a>`).join("");
const pillLinks = Array.from(pill.querySelectorAll<HTMLAnchorElement>("a"));
const aboutBtn = $<HTMLButtonElement>("#about-btn");
const menuBtn = $<HTMLButtonElement>("#menu-btn");
function setMenu(open: boolean) {
  nav.classList.toggle("open", open);
  menuBtn.setAttribute("aria-expanded", String(open));
}
menuBtn.addEventListener("click", () => setMenu(menuBtn.getAttribute("aria-expanded") !== "true"));
pillLinks.forEach((a) => a.addEventListener("click", () => setMenu(false)));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && menuBtn.getAttribute("aria-expanded") === "true") {
    setMenu(false);
    menuBtn.focus();
  }
});
$("[data-goto]").addEventListener("click", (ev) => {
  ev.preventDefault();
  goTo(0);
});

// ———————————— radio captions, parc fermé panels, About overlay ————————————
const radioEl = $("#radio");
const radioLine = $("#radio-line");
let radioLeg = -2;
let radioChars = -1;
function applyRadio(fr: Frame) {
  const leg = fr.leg >= 0 && fr.leg < RADIO.length ? fr.leg : -1;
  if (leg < 0) {
    if (radioLeg !== -1) {
      radioLeg = -1;
      radioEl.style.opacity = "0";
      radioEl.style.visibility = "hidden";
    }
    return;
  }
  const text = RADIO[leg];
  const o = ss(fr.legT, 0.05, 0.15) * (1 - ss(fr.legT, 0.85, 0.95));
  const n = Math.round(text.length * ss(fr.legT, 0.08, 0.45));
  if (leg !== radioLeg || n !== radioChars) {
    radioLeg = leg;
    radioChars = n;
    radioLine.textContent = text.slice(0, n);
  }
  radioEl.style.visibility = "visible";
  radioEl.style.opacity = o.toFixed(3);
}

const teamRows = (cls: string) =>
  TEAM.map((m) => `<div class="${cls}"><span class="member">${esc(m.name)}</span><span class="role">${esc(m.role)}</span></div>`).join("");
const parkLeft = $("#park-left");
const parkRight = $("#park-right");
parkLeft.innerHTML =
  `<div class="kicker">PARC FERMÉ</div><h2>Two tracks</h2>` +
  TRACKS.map((t) => `<div class="park-item"><span class="park-name">${esc(t.name)}</span><p>${esc(t.text)}</p></div>`).join("") +
  `<p class="park-meet">${esc(MEETING)}</p>`;
parkRight.innerHTML =
  `<h2>The team</h2>${teamRows("team-row")}` +
  `<a class="park-link" href="${esc(ARCHIVE_HREF)}" tabindex="-1">${esc(ARCHIVE_NOTE)}</a>`;
const parkLink = $<HTMLAnchorElement>("a", parkRight);
let parkLive = false;
function applyPark(p: number) {
  const on = p > 0.003;
  for (const el of [parkLeft, parkRight]) {
    el.style.visibility = on ? "visible" : "hidden";
    el.style.opacity = p.toFixed(3);
    el.style.transform = reduced ? "none" : `translate3d(0, ${((1 - p) * 30).toFixed(2)}px, 0)`;
  }
  const live = p > 0.6;
  if (live !== parkLive) {
    parkLive = live;
    parkLink.tabIndex = live ? 0 : -1;
    parkLeft.setAttribute("aria-hidden", String(!live));
    parkRight.setAttribute("aria-hidden", String(!live));
  }
}

const aboutEl = $("#about");
const aboutSheet = $(".about-sheet", aboutEl);
aboutSheet.innerHTML =
  `<button type="button" class="about-close" aria-label="Close">Close</button>` +
  `<div class="kicker">ABOUT</div><h2 id="about-title">Parc Fermé</h2>` +
  `<section><h3>The project</h3><p>${esc(PROJECT)}</p></section>` +
  `<section><h3>Principles</h3><ul>${RADIO.map((l) => `<li>${esc(l)}</li>`).join("")}</ul></section>` +
  `<section><h3>Two tracks</h3>${TRACKS.map((t) => `<div class="park-item"><span class="park-name">${esc(t.name)}</span><p>${esc(t.text)}</p></div>`).join("")}<p class="park-meet">${esc(MEETING)}</p></section>` +
  `<section><h3>The team</h3>${teamRows("team-row")}</section>` +
  `<section><a class="park-link" href="${esc(ARCHIVE_HREF)}">${esc(ARCHIVE_NOTE)}</a></section>`;
const aboutClose = $<HTMLButtonElement>(".about-close", aboutEl);
let aboutOpen = false;
let aboutTimer = 0;
function setAbout(open: boolean) {
  if (open === aboutOpen) return;
  aboutOpen = open;
  window.clearTimeout(aboutTimer);
  setMenu(false);
  if (open) {
    aboutEl.hidden = false;
    aboutEl.setAttribute("aria-hidden", "false");
    void aboutEl.offsetWidth; // let the fade start from the hidden state
    aboutEl.classList.add("open");
    aboutSheet.scrollTop = 0;
    aboutClose.focus({ preventScroll: true });
  } else {
    aboutEl.classList.remove("open");
    aboutEl.setAttribute("aria-hidden", "true");
    aboutBtn.focus({ preventScroll: true });
    aboutTimer = window.setTimeout(() => (aboutEl.hidden = true), reduced ? 0 : 520);
  }
}
aboutBtn.addEventListener("click", () => setAbout(true));
aboutClose.addEventListener("click", () => setAbout(false));
$("[data-about-close]", aboutEl).addEventListener("click", () => setAbout(false));
document.addEventListener("keydown", (e) => {
  if (!aboutOpen) return;
  if (e.key === "Escape") {
    e.preventDefault();
    setAbout(false);
  } else if (e.key === "Tab") {
    // keep focus inside the sheet
    const f = Array.from(aboutSheet.querySelectorAll<HTMLElement>("button, a[href]"));
    const first = f[0];
    const lastEl = f[f.length - 1];
    if (!aboutSheet.contains(document.activeElement)) {
      e.preventDefault();
      first.focus();
    } else if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      lastEl.focus();
    } else if (!e.shiftKey && document.activeElement === lastEl) {
      e.preventDefault();
      first.focus();
    }
  }
});

// ———————————— checkpoint cards ————————————
const cardsHost = $("#cards");
const arts: { draw: (t: number) => void }[] = [];
const slots = DESTINATIONS.map((d, i) => {
  const slot = document.createElement("div");
  slot.className = "slot";
  slot.innerHTML =
    `<a class="card" href="${esc(d.href)}" data-tint="${d.tint}" style="--tint:${TINT_RGB[d.tint].join(", ")}" ` +
    `tabindex="-1" aria-hidden="true" aria-label="${esc(d.title)}: ${esc(d.desc)}">` +
    `<canvas class="card-art" aria-hidden="true"></canvas><span class="scan"></span>` +
    `<div class="content"><div class="eyebrow">${esc(d.tag)}</div>` +
    `<div class="title"><span class="glitch" data-text="${esc(d.title)}"><span class="core">${esc(d.title)}</span></span></div>` +
    `<div class="desc">${esc(d.desc)}</div></div>` +
    `<div class="foot"><span class="status">Open</span><span aria-hidden="true">↗</span></div></a>`;
  const cap = document.createElement("div");
  cap.className = "cap-line";
  cap.setAttribute("aria-hidden", "true");
  cap.innerHTML = `CHECKPOINT<b>${esc(d.tag)}</b>`;
  cardsHost.append(slot, cap);

  const card = slot.querySelector<HTMLAnchorElement>(".card")!;
  const art = createCardArt(slot.querySelector<HTMLCanvasElement>(".card-art")!, ART_BY_INDEX[i % ART_BY_INDEX.length], d.tint);
  art.draw(3 + i);
  arts.push(art);
  return {
    slot,
    card,
    cap,
    glitch: slot.querySelector<HTMLElement>(".glitch")!,
    core: slot.querySelector<HTMLElement>(".core")!,
    title: d.title,
    shown: false,
    live: false,
    armed: false,
  };
});

function applyCards(fr: Frame) {
  slots.forEach((s, i) => {
    const on = fr.card === i && fr.presence > 0.003;
    if (!on) {
      if (s.shown) {
        s.shown = false;
        s.slot.style.visibility = "hidden";
        s.cap.style.visibility = "hidden";
        s.cap.style.opacity = "0";
        s.card.style.opacity = "0";
      }
      if (s.live) {
        s.live = false;
        s.card.classList.remove("live");
        s.card.tabIndex = -1;
        s.card.setAttribute("aria-hidden", "true");
      }
      s.armed = false;
      return;
    }
    if (!s.shown) {
      s.shown = true;
      s.slot.style.visibility = "visible";
      s.cap.style.visibility = "visible";
    }
    const p = fr.presence;
    // continuous with scroll: the card drifts steadily upward through its whole window (cardT −1..1), so every
    // scroll moves it; it arrives from below, passes its rest point at the checkpoint, and leaves upward
    let ty = 0;
    let sc = 1;
    if (!reduced) {
      ty = -fr.cardT * 48;
      sc = 0.97 + 0.03 * p;
    }
    s.card.style.opacity = p.toFixed(3);
    s.card.style.transform = `translate3d(0, ${ty.toFixed(2)}px, 0) scale(${sc.toFixed(4)})`;
    s.cap.style.opacity = p.toFixed(3);

    const live = p > 0.6;
    if (live !== s.live) {
      s.live = live;
      s.card.classList.toggle("live", live);
      s.card.tabIndex = live ? 0 : -1;
      s.card.setAttribute("aria-hidden", String(!live));
    }
    if (p > 0.1 && !s.armed) {
      s.armed = true;
      scramble(s.core, s.title, s.glitch);
    }
  });
}

// ———————————— hero, pill state, rail, finish ————————————
const hero = $(".hero");
const heroRows = Array.from(hero.querySelectorAll<HTMLElement>(".row > span"));
const heroCopy = $(".copy", hero);
let heroShown = false;

function applyHero(intro: number, arrive: number) {
  const o = reduced ? intro : ss(intro, 0, 0.5);
  hero.style.opacity = o.toFixed(3);
  hero.style.visibility = o > 0.005 ? "visible" : "hidden";
  const exit = 1 - intro;
  heroRows.forEach((row, i) => {
    if (reduced) {
      row.style.transform = "none";
      return;
    }
    const arrived = ss(arrive, 0.05 + i * 0.12, 0.85 + i * 0.12);
    const leaving = ss(exit, i * 0.1, 0.8 + i * 0.1);
    row.style.transform = `translateY(${((1 - arrived) * 110 - leaving * 110).toFixed(2)}%)`;
  });
  const copyIn = reduced ? 1 : ss(arrive, 0.45, 1.2);
  heroCopy.style.opacity = (copyIn * ss(intro, 0, 0.6)).toFixed(3);
  heroCopy.style.transform = reduced ? "none" : `translateY(${((1 - copyIn) * 18 - exit * 26).toFixed(2)}px)`;
  if (o > 0.3 && arrive > 0.1 && !heroShown) {
    heroShown = true;
    hero.querySelectorAll<HTMLElement>(".scramble").forEach((s) => scramble(s, s.dataset.text ?? ""));
  } else if (o < 0.02) heroShown = false;
}

const scrollHint = $(".scroll-hint");
const rail = $(".rail");
const railDots = $("#rail-dots");
railDots.innerHTML = DESTINATIONS.map((d) => `<i role="button" tabindex="0" aria-label="Go to ${esc(d.navLabel)}"></i>`).join("");
const dotEls = Array.from(railDots.querySelectorAll<HTMLElement>("i"));
dotEls.forEach((dot, i) => {
  dot.addEventListener("click", () => goTo(i + 1));
  dot.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      goTo(i + 1);
    }
  });
});
const dotOn = DESTINATIONS.map(() => false);
const railLabel = $("#rail-label");
let railText = "START";
let navCurrent = -2;

function applyRail(fr: Frame) {
  rail.style.opacity = ((1 - fr.intro) * (1 - fr.outro)).toFixed(3);
  let passed = -1;
  DESTINATIONS.forEach((d, i) => {
    if (fr.lap >= d.at - 1e-6) passed = i;
  });
  const current = fr.card >= 0 ? fr.card : passed;
  DESTINATIONS.forEach((_, i) => {
    const on = i <= passed || i === current;
    if (on !== dotOn[i]) {
      dotOn[i] = on;
      dotEls[i].classList.toggle("on", on);
    }
  });
  const text =
    fr.phase === "outro" ? "FINISH" : fr.parkPanel > 0.5 ? "PARC FERMÉ" : current >= 0 ? DESTINATIONS[current].navLabel : "START";
  if (text !== railText) {
    railText = text;
    railLabel.textContent = text;
  }
  if (fr.card !== navCurrent) {
    navCurrent = fr.card;
    pillLinks.forEach((a, i) => (i === fr.card ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current")));
  }
}

const outro = $(".outro");
$("#finish-links").innerHTML = DESTINATIONS.map(
  (d) => `<a href="${esc(d.href)}"><span class="tag">${esc(d.tag)}</span><span class="name">${esc(d.title)}</span></a>`,
).join("");
let outroLive = false;
function applyOutro(o: number) {
  outro.style.opacity = o.toFixed(3);
  outro.style.visibility = o > 0.01 ? "visible" : "hidden";
  const live = o > 0.6;
  if (live !== outroLive) {
    outroLive = live;
    outro.classList.toggle("live", live);
    outro.setAttribute("aria-hidden", String(!live));
  }
}

// ———————————— layout ————————————
const root = document.documentElement;
function layout() {
  const phone = phoneMq.matches;
  const cs = phone ? 1 : Math.min(1, (0.42 * window.innerWidth) / 640, (0.55 * window.innerHeight) / 400);
  root.style.setProperty("--cs", cs.toFixed(4));
  root.style.setProperty("--ch", `${(200 * cs).toFixed(1)}px`);
  if (!phone) setMenu(false);
}

// ———————————— virtual scroll: one flick, one stop ————————————
// As on activetheory.net, the page itself never scrolls. A wheel flick, a swipe or a key moves the goal one stop on,
// and a critically damped spring carries the position there: it eases out of the stop, cruises, and settles exactly
// on the next one, and a second flick mid-drive retargets it without a jolt.
let goal = 0; // the stop we are heading for (0 = start, 1..4 = checkpoints, LAST = finish)
let pos = 0; // continuous position along the stops
let vel = 0;
const OMEGA = 3.0; // spring stiffness: about 1.5 s from one stop to the next
let ready = false;
let lockedUntil = 0;
let wheelAcc = 0;
let lastWheel = 0;

function goTo(stop: number) {
  if (aboutOpen) return;
  goal = Math.min(LAST, Math.max(0, Math.round(stop)));
}
function step(dir: 1 | -1) {
  const now = performance.now();
  if (!ready || aboutOpen || now < lockedUntil) return;
  const next = Math.min(LAST, Math.max(0, goal + dir));
  if (next === goal) return;
  goal = next;
  // one stop per gesture: hold further input until the drive is well under way
  lockedUntil = now + 900;
}

window.addEventListener(
  "wheel",
  (e) => {
    if (aboutOpen) {
      wheelAcc = 0;
      return; // the overlay scrolls itself
    }
    e.preventDefault();
    const now = performance.now();
    if (now - lastWheel > 220) wheelAcc = 0; // a pause starts a new gesture
    lastWheel = now;
    const px = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * window.innerHeight : e.deltaY;
    wheelAcc += px;
    if (Math.abs(wheelAcc) >= 40) {
      step(wheelAcc > 0 ? 1 : -1);
      wheelAcc = 0;
    }
  },
  { passive: false },
);

let touchY: number | null = null;
window.addEventListener("touchstart", (e) => (touchY = e.touches[0].clientY), { passive: true });
window.addEventListener(
  "touchmove",
  (e) => {
    if (touchY === null) return;
    const dy = touchY - e.touches[0].clientY;
    if (Math.abs(dy) > 40) {
      step(dy > 0 ? 1 : -1);
      touchY = null;
    }
  },
  { passive: true },
);
window.addEventListener("touchend", () => (touchY = null));

document.addEventListener("keydown", (e) => {
  if (aboutOpen) return;
  if (e.target instanceof HTMLElement && e.target.closest("input, textarea, select")) return;
  if (["ArrowDown", "ArrowRight", "PageDown", " "].includes(e.key)) {
    e.preventDefault();
    step(1);
  } else if (["ArrowUp", "ArrowLeft", "PageUp"].includes(e.key)) {
    e.preventDefault();
    step(-1);
  } else if (e.key === "Home") {
    e.preventDefault();
    goTo(0);
  } else if (e.key === "End") {
    e.preventDefault();
    goTo(LAST);
  }
});

window.addEventListener("resize", () => {
  layout();
  drive.resize();
});
layout();

const t0 = performance.now();
let last = t0;
let heroT0 = 0;
let lastArt = 0;
let pastIntro = false;
let warned = false;

function frame(now: number) {
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  if (reduced) {
    pos = goal;
    vel = 0;
  } else {
    // critically damped spring toward the goal (semi-implicit Euler, substepped for stability)
    for (let k = 0; k < 4; k++) {
      const h = dt / 4;
      vel += (OMEGA * OMEGA * (goal - pos) - 2 * OMEGA * vel) * h;
      pos += vel * h;
    }
    if (Math.abs(goal - pos) < 1e-4 && Math.abs(vel) < 1e-4) {
      pos = goal;
      vel = 0;
    }
  }

  const fr = stops.frameAt(pos);
  try {
    drive.setFrame(fr.lap, (now - t0) / 1000, fr.card, fr.presence, fr.park);
  } catch (err) {
    if (!warned) {
      warned = true;
      console.error("drive.setFrame failed", err);
    }
  }

  const past = fr.intro < 0.05;
  if (past !== pastIntro) {
    pastIntro = past;
    document.body.classList.toggle("past-intro", past);
  }
  scrollHint.style.opacity = fr.intro.toFixed(3);
  applyHero(fr.intro, Math.max(0, (now - heroT0) / 1000));
  applyCards(fr);
  applyRail(fr);
  applyOutro(fr.outro);
  applyRadio(fr);
  applyPark(fr.parkPanel);

  // the shown card's art moves, at most 30 times a second; with reduced motion it stays as first drawn
  if (!reduced && now - lastArt > 33) {
    lastArt = now;
    if (fr.card >= 0 && fr.presence > 0.003) arts[fr.card].draw(now / 1000);
  }
  requestAnimationFrame(frame);
}

// ———————————— boot: the loader finishes when the models are ready (or after a timeout) ————————————
const minWait = new Promise<void>((r) => setTimeout(r, reduced ? 200 : 1300));
const timeout = new Promise<void>((r) => setTimeout(r, 12000));
Promise.race([Promise.all([document.fonts.ready, driveReady, minWait]), timeout]).then(() => {
  clearInterval(ticker);
  bump(12);
  ready = true;
  heroT0 = performance.now() + 300;
  last = performance.now();
  requestAnimationFrame(frame);
  setTimeout(() => loader.classList.add("done"), 250);
});
