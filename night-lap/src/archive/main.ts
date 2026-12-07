import "./archive.css";
import { ALL_ENTRIES, FILTERS, GATES, STATUS_LABEL, TIMELINE, type Entry } from "./registry";
import { drawVisual, fitCanvas, setGateData } from "./visuals";
import { DESTINATIONS } from "../links";

// The archive page: Parth's archive (cards, filters, search, detail view) on the portal's look, with the cards in a ring
// that turns one card per flick, swipe or key. The archive computes no numbers and shows none that an entry's named
// source does not hold.

setGateData(GATES);

const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const phoneMq = matchMedia("(max-width: 719px)");
const $ = <T extends Element = HTMLElement>(s: string, root: ParentNode = document) => root.querySelector(s) as T;
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// ———————————— navigation pill, menu, mark ————————————
const nav = $(".nav");
const pill = $("#pill");
pill.innerHTML = DESTINATIONS.map((d) => {
  const here = d.href === "/archive.html";
  return `<a href="${esc(d.href)}"${here ? ' aria-current="page"' : ""}>${esc(d.navLabel)}</a>`;
}).join("");
const menuBtn = $<HTMLButtonElement>("#menu-btn");
function setMenu(open: boolean) {
  nav.classList.toggle("open", open);
  menuBtn.setAttribute("aria-expanded", String(open));
}
menuBtn.addEventListener("click", () => setMenu(menuBtn.getAttribute("aria-expanded") !== "true"));

// ———————————— cards ————————————
// labels for the placeholder graphs (Meridian and the Swarm stay placeholders until documented)
const WORKSHOP_LABELS: Record<string, string[]> = {
  meridian: ["KNOWLEDGE", "RETRIEVE", "MEMORY", "MERIDIAN", "CONTEXT", "STATE", "AGENT"],
  swarm: ["BRIEF", "W6 BUILDER", "W3 BUILDER", "ORCHESTRATOR", "W5 BUILDER", "HPC", "REVIEW"],
  "the-workshop": ["MERIDIAN", "SWARM", "AGENTS", "ORCHESTRATE", "COMPUTE", "VERIFY", "ARCHIVE"],
};

const GROUP_ORDER: Entry["group"][] = ["section", "workshop", "case", "data", "model", "method", "result"];
const order: Entry[] = GROUP_ORDER.flatMap((g) => ALL_ENTRIES.filter((e) => e.group === g));

const ring = $("#ring");
const cardEls = new Map<string, HTMLButtonElement>();
const cardArts: { canvas: HTMLCanvasElement; entry: Entry }[] = [];
for (const e of order) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "card";
  el.dataset.tint = e.tint;
  el.dataset.group = e.group;
  el.dataset.slug = e.slug;
  el.setAttribute("aria-label", `${e.title}: ${e.summary}`);
  el.innerHTML = `
    ${e.image ? `<img class="card-art photo" src="${esc(e.image.src)}" alt="" />` : `<canvas class="card-art" width="640" height="400"></canvas>`}
    <span class="scan"></span>
    <span class="content">
      <span class="eyebrow">${esc(e.index)} / ${esc(e.kicker)}</span>
      <span class="title"><span class="glitch" data-text="${esc(e.title)}"><span class="core">${esc(e.title)}</span></span></span>
    </span>
    <span class="foot"><span class="status" data-s="${e.status}">${esc(STATUS_LABEL[e.status])}</span><span>Open ↗</span></span>`;
  const canvas = el.querySelector("canvas");
  if (canvas) cardArts.push({ canvas, entry: e });
  el.addEventListener("click", () => {
    if (detail.classList.contains("open")) return;
    const i = shown.indexOf(e);
    if (i < 0) return;
    if (Math.round(pos) === i) openDetail(e.slug);
    else goal = i; // a card off to the side turns to the front first
  });
  cardEls.set(e.slug, el);
  ring.append(el);
}
// the card art is motion design drawn once, still; it needs the fonts
document.fonts.ready.then(() => {
  for (const a of cardArts) drawVisual(a.canvas, a.entry.visual, 4, a.entry.tint, WORKSHOP_LABELS[a.entry.slug]);
});

// ———————————— the ring: a continuous position, one card per gesture ————————————
let shown: Entry[] = order.slice();
let activeGroup: Entry["group"] | "all" = "all";
let goal = 0;
let pos = 0;
let vel = 0;
const OMEGA = 3.0; // the portal's spring stiffness: about 1.5 s from one card to the next
const STEP_ANGLE = 0.5; // radians between neighbouring cards
let cs = 0.8;
let lockedUntil = 0;
let wheelAcc = 0;
let lastWheel = 0;
const counterPos = $("[data-pos]");
const counterTotal = $("[data-total]");
const pad = (n: number) => String(n).padStart(2, "0");

function layout() {
  const phone = phoneMq.matches;
  cs = phone ? Math.min(1, (0.86 * innerWidth) / 640, (0.5 * innerHeight) / 400) : Math.min(1, (0.42 * innerWidth) / 640, (0.55 * innerHeight) / 400);
  document.documentElement.style.setProperty("--cs", cs.toFixed(4));
  if (!phone) setMenu(false);
  render();
}

function render() {
  const W = 640 * cs;
  const R = (1.25 * W) / STEP_ANGLE;
  const shownSet = new Set(shown);
  for (const e of order) {
    const el = cardEls.get(e.slug)!;
    if (!shownSet.has(e)) {
      el.style.display = "none";
      continue;
    }
    const d = shown.indexOf(e) - pos;
    const ad = Math.abs(d);
    if (ad > 3.2) {
      el.style.display = "none";
      continue;
    }
    el.style.display = "";
    const a = Math.max(-1.5, Math.min(1.5, d * STEP_ANGLE));
    const x = R * Math.sin(a);
    const z = R * (Math.cos(a) - 1);
    el.style.transform = `translate3d(${x.toFixed(1)}px,0,${z.toFixed(1)}px) rotateY(${(-a).toFixed(4)}rad) scale(${cs.toFixed(4)}) translate(-50%,-50%)`;
    const o = Math.max(0, 1 - Math.pow(ad / 3.2, 1.3));
    el.style.opacity = o.toFixed(3);
    el.style.pointerEvents = o < 0.2 ? "none" : "auto";
    el.classList.toggle("front", ad < 0.5);
    el.tabIndex = ad < 1.5 ? 0 : -1;
  }
  const idx = Math.max(0, Math.min(shown.length - 1, Math.round(pos)));
  counterPos.textContent = pad(shown.length ? idx + 1 : 0);
  counterTotal.textContent = pad(shown.length);
}

function step(dir: 1 | -1) {
  const now = performance.now();
  if (now < lockedUntil || detail.classList.contains("open")) return;
  const next = Math.min(shown.length - 1, Math.max(0, goal + dir));
  if (next === goal) return;
  goal = next;
  lockedUntil = now + 900; // one card per gesture: hold further input until the turn is well under way
}

function setFilter(group: Entry["group"] | "all") {
  activeGroup = group;
  shown = group === "all" ? order.slice() : order.filter((e) => e.group === group);
  goal = 0;
  pos = 0;
  vel = 0;
  render();
}

window.addEventListener(
  "wheel",
  (e) => {
    if (detail.classList.contains("open")) return; // the detail view handles its own wheel
    if (e.target instanceof Element && e.target.closest(".index-panel")) return; // search results scroll on their own
    e.preventDefault();
    const now = performance.now();
    if (now - lastWheel > 220) wheelAcc = 0; // a pause starts a new gesture
    lastWheel = now;
    const raw = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    const px = e.deltaMode === 1 ? raw * 16 : e.deltaMode === 2 ? raw * innerHeight : raw;
    wheelAcc += px;
    if (Math.abs(wheelAcc) >= 40) {
      step(wheelAcc > 0 ? 1 : -1);
      wheelAcc = 0;
    }
  },
  { passive: false },
);

let touch: { x: number; y: number } | null = null;
window.addEventListener(
  "touchstart",
  (e) => {
    const t = e.target;
    touch = t instanceof Element && t.closest(".index-panel, .detail, .nav") ? null : { x: e.touches[0].clientX, y: e.touches[0].clientY };
  },
  { passive: true },
);
window.addEventListener(
  "touchmove",
  (e) => {
    if (!touch) return;
    const dx = touch.x - e.touches[0].clientX;
    const dy = touch.y - e.touches[0].clientY;
    const d = Math.abs(dx) > Math.abs(dy) ? dx : dy;
    if (Math.abs(d) > 40) {
      step(d > 0 ? 1 : -1);
      touch = null;
    }
  },
  { passive: true },
);
window.addEventListener("touchend", () => (touch = null));

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (detail.classList.contains("open")) closeDetail();
    else if (menuBtn.getAttribute("aria-expanded") === "true") {
      setMenu(false);
      menuBtn.focus();
    }
    return;
  }
  if (detail.classList.contains("open")) return;
  if (e.target instanceof HTMLElement && e.target.closest("input, textarea, select")) return;
  if (["ArrowRight", "ArrowDown", "PageDown"].includes(e.key)) {
    e.preventDefault();
    step(1);
  } else if (["ArrowLeft", "ArrowUp", "PageUp"].includes(e.key)) {
    e.preventDefault();
    step(-1);
  } else if (e.key === "Home") {
    e.preventDefault();
    goal = 0;
  } else if (e.key === "End") {
    e.preventDefault();
    goal = Math.max(0, shown.length - 1);
  }
});

addEventListener("resize", layout);

// ———————————— index panel: filters + search ————————————
const filterList = $("[data-filters]");
filterList.innerHTML = FILTERS.map(
  (f) => `<li><button type="button" data-group="${f.group}" aria-pressed="false"><span class="arrow">-&gt;</span>${esc(f.label)}</button></li>`,
).join("");
filterList.querySelectorAll<HTMLButtonElement>("button").forEach((b) =>
  b.addEventListener("click", () => {
    const g = b.dataset.group as Entry["group"] | "all";
    setFilter(g);
    filterList.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b && activeGroup !== "all")));
  }),
);

const askInput = $<HTMLInputElement>("#ask");
const results = $("[data-results]");
function search(q: string) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  return ALL_ENTRIES.map((e) => {
    const hay = [e.title, e.kicker, e.summary, ...e.body, e.source].join(" ").toLowerCase();
    const score = words.reduce((s, w) => s + (hay.includes(w) ? 1 + (e.title.toLowerCase().includes(w) ? 2 : 0) : -10), 0);
    return { e, score };
  })
    .filter((r) => r.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 6);
}
askInput.addEventListener("input", () => {
  const hits = search(askInput.value);
  results.innerHTML = hits.length
    ? hits.map(({ e }) => `<li><button type="button" data-slug="${esc(e.slug)}">${esc(e.title)}<small>${esc(e.kicker)} · ${esc(STATUS_LABEL[e.status])}</small></button></li>`).join("")
    : askInput.value.trim()
      ? `<li><button type="button" disabled>Nothing in the archive matches<small>The archive only holds what the repository documents</small></button></li>`
      : "";
});
results.addEventListener("click", (ev) => {
  const b = (ev.target as HTMLElement).closest("button[data-slug]") as HTMLButtonElement | null;
  if (!b) return;
  openDetail(b.dataset.slug!);
  askInput.value = "";
  results.innerHTML = "";
});
$(".ask").addEventListener("submit", (ev) => {
  ev.preventDefault();
  results.querySelector<HTMLButtonElement>("button[data-slug]")?.click();
});

// ———————————— detail ————————————
const detail = $(".detail");
const meta = $("[data-meta]", detail);
const media = $("[data-media]", detail);
const prov = $("[data-prov]", detail);
let detailCanvas: HTMLCanvasElement | null = null;
let detailEntry: Entry | null = null;
let openedAt = 0;
let lastFocus: HTMLElement | null = null;

function openDetail(slug: string, push = true) {
  const e = ALL_ENTRIES.find((x) => x.slug === slug);
  if (!e) return;
  detailEntry = e;
  lastFocus = document.activeElement as HTMLElement;
  const at = shown.indexOf(e);
  if (at >= 0) {
    goal = at;
    pos = at;
    vel = 0;
    render();
  }
  meta.innerHTML = `
    <h2 id="detail-title">${esc(e.title)}</h2>
    <div class="sub">${esc(e.index)} / ${esc(e.kicker)} / <span class="status" data-s="${e.status}">${esc(STATUS_LABEL[e.status])}</span></div>
    ${e.body.map((p) => `<p>${esc(p)}</p>`).join("")}
    ${e.facts ? `<dl>${e.facts.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : ""}
    ${e.links ? `<div class="links">${e.links.map((l) => `<a href="${esc(l.href)}" target="_blank" rel="noopener">${esc(l.label)} ↗${l.note ? `<small>${esc(l.note)}</small>` : ""}</a>`).join("")}</div>` : ""}
    <div class="source">Source: ${esc(e.source)}</div>
    <button class="close" type="button">&lt;- Close</button>`;
  meta.querySelector(".close")!.addEventListener("click", () => closeDetail());

  media.innerHTML = "";
  detailCanvas = null;
  if (e.image) {
    media.innerHTML = `<figure class="shot"><img src="${esc(e.image.src)}" alt="${esc(e.image.caption)}" /><figcaption>${esc(e.image.caption)}</figcaption></figure>`;
  } else if (e.embed) {
    void mountEmbed(e);
  } else if (e.visual === "timeline") {
    media.innerHTML = `<ol class="timeline">${TIMELINE.map(
      (t) => `<li><span class="ph">${esc(t.phase)}</span><span><span class="t">${esc(t.title)}</span><span class="n">${esc(t.note)}</span>${
        t.image ? `<img class="evidence" src="${esc(t.image)}" alt="${esc(t.phase)} evidence: the World running" />` : ""
      }</span><span class="d"><span class="status" data-s="${t.status}">${esc(STATUS_LABEL[t.status])}</span><br>${esc(t.date)}</span></li>`,
    ).join("")}</ol>`;
  } else {
    detailCanvas = document.createElement("canvas");
    media.append(detailCanvas);
  }
  prov.textContent = `${e.provenance}${e.provNote ? ` · ${e.provNote}` : ""}`;
  prov.dataset.p = e.provenance;

  detail.classList.add("open");
  detail.setAttribute("aria-hidden", "false");
  openedAt = performance.now();
  if (push) history.pushState({ slug }, "", `#/archive/${slug}`);
  requestAnimationFrame(() => (meta.querySelector(".close") as HTMLElement).focus({ preventScroll: true }));
}

// An existing page, embedded unchanged. If the file is not in the repository yet, say so instead of showing a broken frame.
async function mountEmbed(e: Entry) {
  const embed = e.embed!;
  let ok = false;
  try {
    const r = await fetch(embed.src, { method: "HEAD" });
    ok = r.ok && (r.headers.get("content-type") ?? "").includes("html");
  } catch {
    ok = false;
  }
  if (detailEntry !== e) return;
  if (ok) {
    const f = document.createElement("iframe");
    f.src = embed.src;
    f.title = embed.title;
    media.append(f);
    return;
  }
  media.innerHTML = `<div class="missing"><b>This page isn't in the repository yet</b><span>Add <code>${esc(embed.missing)}</code> and it appears here, unchanged, the same way as the car viewer.</span></div>`;
  detailCanvas = document.createElement("canvas");
  media.prepend(detailCanvas);
  prov.textContent = "ILLUSTRATIVE · placeholder until the page is added";
}

function closeDetail(push = true) {
  if (!detail.classList.contains("open")) return;
  detail.classList.remove("open");
  detail.setAttribute("aria-hidden", "true");
  detailEntry = null;
  setTimeout(() => {
    if (!detailEntry) media.innerHTML = "";
  }, 700);
  if (push && location.hash.startsWith("#/archive/")) history.pushState({}, "", location.pathname);
  lastFocus?.focus({ preventScroll: true });
}

// "scroll to close"; ignore the first moment so the opening click's momentum doesn't close it
detail.addEventListener(
  "wheel",
  (ev) => {
    const inMeta = ev.target instanceof Node && meta.contains(ev.target) && meta.scrollHeight > meta.clientHeight;
    const inTimeline = (ev.target as HTMLElement).closest?.(".timeline");
    if (inMeta || inTimeline) return;
    if (performance.now() - openedAt > 600 && Math.abs(ev.deltaY) > 8) closeDetail();
  },
  { passive: true },
);

addEventListener("popstate", () => routeFromHash(false));
function routeFromHash(push: boolean) {
  const m = location.hash.match(/^#\/archive\/([\w-]+)/);
  if (m) openDetail(m[1], push);
  else closeDetail(false);
}

// ———————————— frame loop: the spring, and the detail frame's still-moving art at most 30 times a second ————————————
let last = performance.now();
let lastArt = 0;
function frame(now: number) {
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  const t = now / 1000;

  if (reduced) {
    pos = goal;
    vel = 0;
    render();
  } else if (Math.abs(pos - goal) > 1e-4 || Math.abs(vel) > 1e-4) {
    // critically damped spring toward the goal card
    vel += (-2 * OMEGA * vel - OMEGA * OMEGA * (pos - goal)) * dt;
    pos += vel * dt;
    if (Math.abs(pos - goal) < 1e-3 && Math.abs(vel) < 1e-3) {
      pos = goal;
      vel = 0;
    }
    render();
  }

  if (detailCanvas && detailEntry && now - lastArt > 33) {
    lastArt = now;
    fitCanvas(detailCanvas);
    drawVisual(detailCanvas, detailEntry.visual, reduced ? 4 : t, detailEntry.tint, WORKSHOP_LABELS[detailEntry.slug]);
  }
  requestAnimationFrame(frame);
}

// ———————————— boot ————————————
layout();
document.fonts.ready.then(() => {
  routeFromHash(false);
  requestAnimationFrame(frame);
});
