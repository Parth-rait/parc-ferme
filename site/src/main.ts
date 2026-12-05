import "./styles.css";
import { ENTRIES, FILTERS, GATES, STATUS_LABEL, TIMELINE, type Entry } from "./registry";
import { createStage, P, span } from "./scene";
import { drawVisual, fitCanvas, setGateData } from "./visuals";

setGateData(GATES);
import { createAmbience } from "./audio";

const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = <T extends Element = HTMLElement>(s: string, root: ParentNode = document) => root.querySelector(s) as T;
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// ———————————— preloader ————————————
const loader = $(".loader");
const countEl = $("[data-count]");
(function buildLoaderArt() {
  const petals = $("svg .petals", loader);
  const hatch = $("svg .hatch", loader);
  let d = "";
  // twelve petals, one per car on the grid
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

// ———————————— stage ————————————
const stage = createStage($("#gl"), $("#css3d"), reduced);
if (!stage.webgl) document.body.classList.add("no-webgl");

// ———————————— cards ————————————
// labels for the placeholder graphs (Meridian and the Swarm stay placeholders until documented)
const WORKSHOP_LABELS: Record<string, string[]> = {
  meridian: ["KNOWLEDGE", "RETRIEVE", "MEMORY", "MERIDIAN", "CONTEXT", "STATE", "AGENT"],
  swarm: ["BRIEF", "W6 BUILDER", "W3 BUILDER", "ORCHESTRATOR", "W5 BUILDER", "HPC", "REVIEW"],
  "the-workshop": ["MERIDIAN", "SWARM", "AGENTS", "ORCHESTRATE", "COMPUTE", "VERIFY", "ARCHIVE"],
};

let dragMoved = false;
const order: Entry[] = [
  ...ENTRIES.filter((e) => e.group === "section"),
  ...ENTRIES.filter((e) => e.group === "workshop"),
  ...ENTRIES.filter((e) => e.group === "case"),
];
const cardArts: { canvas: HTMLCanvasElement; entry: Entry; hot: boolean }[] = [];
const cardEls = order.map((e) => {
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
  const canvas = (el.querySelector("canvas") as HTMLCanvasElement | null) ?? document.createElement("canvas");
  const art = { canvas, entry: e, hot: false };
  if (!e.image) {
    cardArts.push(art);
    drawVisual(canvas, e.visual, 3 + cardArts.length, e.tint, WORKSHOP_LABELS[e.slug]);
  }
  el.addEventListener("pointerenter", () => (art.hot = true));
  el.addEventListener("pointerleave", () => (art.hot = false));
  el.addEventListener("focus", () => (art.hot = true));
  el.addEventListener("blur", () => (art.hot = false));
  el.addEventListener("click", (ev) => {
    if (dragMoved) {
      ev.preventDefault();
      return;
    }
    openDetail(e.slug);
  });
  return el;
});
stage.addCards(cardEls);

// ———————————— scroll ————————————
let target = 0;
let current = 0;
const maxScroll = () => document.documentElement.scrollHeight - innerHeight;
const readScroll = () => (target = Math.min(1, Math.max(0, scrollY / Math.max(1, maxScroll()))));
addEventListener("scroll", readScroll, { passive: true });
addEventListener("resize", () => {
  stage.resize();
  readScroll();
});

function scrollToProgress(p: number) {
  scrollTo({ top: p * maxScroll(), behavior: reduced ? "auto" : "smooth" });
}
document.querySelectorAll<HTMLElement>("[data-goto]").forEach((a) =>
  a.addEventListener("click", (ev) => {
    ev.preventDefault();
    closeDetail();
    scrollToProgress(a.dataset.goto === "archive" ? P.archiveIn : 0);
  }),
);

// ———————————— hero copy: scrambled arrival ————————————
const hero = $(".hero");
const outro = $(".outro");
const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/<>_-+=";
let heroShown = false;
function scramble(el: HTMLElement) {
  const final = el.dataset.text ?? "";
  if (reduced) {
    el.textContent = final;
    return;
  }
  const start = performance.now();
  const step = (now: number) => {
    const k = Math.min(1, (now - start) / 900);
    const fixed = Math.floor(k * final.length);
    el.textContent = final
      .split("")
      .map((ch, i) => (i < fixed || ch === " " ? ch : GLYPHS[(Math.random() * GLYPHS.length) | 0]))
      .join("");
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function fadeLayer(el: HTMLElement, o: number) {
  el.style.opacity = o.toFixed(3);
  el.style.visibility = o > 0.01 ? "visible" : "hidden";
}

// ———————————— index panel: filters + search ————————————
const filterList = $("[data-filters]");
let activeGroup: Entry["group"] | "all" = "all";
filterList.innerHTML = FILTERS.map(
  (f) => `<li><button type="button" data-group="${f.group}" aria-pressed="false"><span class="arrow">-&gt;</span>${esc(f.label)}</button></li>`,
).join("");
filterList.querySelectorAll<HTMLButtonElement>("button").forEach((b) =>
  b.addEventListener("click", () => {
    activeGroup = b.dataset.group as typeof activeGroup;
    filterList.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b && activeGroup !== "all")));
    stage.setDimmed((i) => activeGroup !== "all" && order[i].group !== activeGroup);
    const first = activeGroup === "all" ? 0 : order.findIndex((e) => e.group === activeGroup);
    scrollToProgress(stage.archiveProgressFor(Math.max(0, first)));
  }),
);

const askInput = $<HTMLInputElement>("#ask");
const results = $("[data-results]");
function search(q: string) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  return ENTRIES.map((e) => {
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
    ? hits.map(({ e }) => `<li><button type="button" data-slug="${e.slug}">${esc(e.title)}<small>${esc(e.kicker)} · ${esc(STATUS_LABEL[e.status])}</small></button></li>`).join("")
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
  const first = results.querySelector<HTMLButtonElement>("button[data-slug]");
  first?.click();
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
  const e = ENTRIES.find((x) => x.slug === slug);
  if (!e) return;
  detailEntry = e;
  lastFocus = document.activeElement as HTMLElement;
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
    mountEmbed(e);
  } else if (e.visual === "timeline") {
    media.innerHTML = `<ol class="timeline">${TIMELINE.map(
      (t) => `<li><span class="ph">${t.phase}</span><span><span class="t">${esc(t.title)}</span><span class="n">${esc(t.note)}</span>${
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
  document.documentElement.style.overflow = "hidden";
  openedAt = performance.now();
  if (push) history.pushState({ slug }, "", `#/archive/${slug}`);
  requestAnimationFrame(() => (meta.querySelector(".close") as HTMLElement).focus({ preventScroll: true }));
}

// An existing page, embedded unchanged. If the file is not in the repository yet, say so instead of showing a
// broken frame.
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
  document.documentElement.style.overflow = "";
  detailEntry = null;
  setTimeout(() => {
    if (!detailEntry) media.innerHTML = "";
  }, 700);
  if (push && location.hash.startsWith("#/archive/")) history.pushState({}, "", location.pathname);
  lastFocus?.focus({ preventScroll: true });
}

// "scroll to close", as on the reference; ignore the first moment so the opening click's momentum doesn't close it
detail.addEventListener(
  "wheel",
  (ev) => {
    const m = ev.target instanceof Node && meta.contains(ev.target) && meta.scrollHeight > meta.clientHeight;
    const inTimeline = (ev.target as HTMLElement).closest?.(".timeline");
    if (m || inTimeline) return;
    if (performance.now() - openedAt > 600 && Math.abs(ev.deltaY) > 8) closeDetail();
  },
  { passive: true },
);
addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") closeDetail();
  // the ring turns one card at a time with the arrow keys, as with a drag
  if (detail.classList.contains("open") || (ev.target as HTMLElement).closest?.("input")) return;
  if ((ev.key === "ArrowRight" || ev.key === "ArrowLeft") && inArchive()) {
    ev.preventDefault();
    const i = Math.round(currentIndex()) + (ev.key === "ArrowRight" ? 1 : -1);
    scrollToProgress(stage.archiveProgressFor(Math.max(0, Math.min(order.length - 1, i))));
  }
});

// ———————————— drag: turns the ring in the archive, spins the emblem in the intro ————————————
const inArchive = () => current > P.archiveIn - 0.02 && current < P.archiveOut + 0.01;
const currentIndex = () => (order.length - 1) * span(current, P.archiveIn, P.archiveOut);
let dragX: number | null = null;
let dragStartX = 0;
addEventListener("pointerdown", (ev) => {
  if (ev.button !== 0 || detail.classList.contains("open")) return;
  if ((ev.target as HTMLElement).closest(".index-panel, .nav, .mark, a, input")) return;
  dragX = dragStartX = ev.clientX;
  dragMoved = false;
});
addEventListener("pointermove", (ev) => {
  if (dragX === null) return;
  const dx = ev.clientX - dragX;
  dragX = ev.clientX;
  if (Math.abs(ev.clientX - dragStartX) > 6) {
    dragMoved = true;
    document.body.classList.add("dragging");
  }
  if (inArchive()) {
    // one card per 280 px of drag; dragging left brings the next card round, as on the reference
    const pxPerCard = ((P.archiveOut - P.archiveIn) * maxScroll()) / Math.max(1, order.length - 1);
    scrollTo({ top: scrollY - (dx / 280) * pxPerCard, behavior: "auto" });
  } else if (current < P.heroIn) {
    stage.spinEmblem(dx);
  }
});
const endDrag = () => {
  dragX = null;
  document.body.classList.remove("dragging");
  setTimeout(() => (dragMoved = false), 0);
};
addEventListener("pointerup", endDrag);
addEventListener("pointercancel", endDrag);
addEventListener("popstate", () => routeFromHash(false));
function routeFromHash(push: boolean) {
  const m = location.hash.match(/^#\/archive\/([\w-]+)/);
  if (m) openDetail(m[1], push);
  else closeDetail(false);
}

// ———————————— sound ————————————
const ambience = createAmbience();
const soundBtn = $<HTMLButtonElement>(".sound");
const wavePath = $("path", soundBtn);
const player = $(".player");
const trackEl = $("[data-track]");
let soundOn = false;
let waveAmp = 0;
soundBtn.addEventListener("click", () => {
  soundOn = !soundOn;
  soundBtn.setAttribute("aria-pressed", String(soundOn));
  player.classList.toggle("on", soundOn);
  player.setAttribute("aria-hidden", String(!soundOn));
  if (soundOn) trackEl.textContent = ambience.start();
  else ambience.stop();
});
player.querySelectorAll<HTMLButtonElement>("[data-tone]").forEach((b) =>
  b.addEventListener("click", () => (trackEl.textContent = ambience.next(Number(b.dataset.tone)))),
);

// ———————————— frame loop ————————————
let last = performance.now();
let lastArt = 0;
function frame(now: number) {
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  const t = now / 1000;
  current = reduced ? target : current + (target - current) * (1 - Math.exp(-dt * 5));
  if (Math.abs(target - current) < 1e-5) current = target;

  stage.setProgress(current, dt, t);

  document.body.classList.toggle("past-intro", current > 0.02);
  document.body.classList.toggle("in-archive", current > P.archiveIn - 0.03 && current < P.archiveOut + 0.02);

  const heroO = span(current, P.heroIn - 0.04, P.heroIn) * (1 - span(current, P.heroOut - 0.03, P.heroOut + 0.02));
  fadeLayer(hero, heroO);
  hero.querySelectorAll<HTMLElement>(".row > span").forEach((s, i) => {
    s.style.setProperty("--rise", `${(1 - span(current, P.heroIn - 0.04 + i * 0.01, P.heroIn + i * 0.01)) * 110}%`);
  });
  if (heroO > 0.3 && !heroShown) {
    heroShown = true;
    hero.querySelectorAll<HTMLElement>(".scramble").forEach(scramble);
  } else if (heroO < 0.02) heroShown = false;
  fadeLayer(outro, span(current, P.archiveOut + 0.03, 0.97));
  document.documentElement.style.setProperty("--glow-a", (0.14 + 0.14 * span(current, 0.04, 0.2)).toFixed(3));
  document.documentElement.style.setProperty("--glow-b", (0.1 + 0.22 * span(current, P.heroOut, P.archiveIn)).toFixed(3));

  // card art animates only while hovered, at most 30 times a second
  if (now - lastArt > 33) {
    lastArt = now;
    for (const a of cardArts) if (a.hot) drawVisual(a.canvas, a.entry.visual, t, a.entry.tint);
    if (detailCanvas && detailEntry) {
      fitCanvas(detailCanvas);
      drawVisual(detailCanvas, detailEntry.visual, reduced ? 4 : t, detailEntry.tint, WORKSHOP_LABELS[detailEntry.slug]);
    }
  }

  // nav wave: flat when silent, a moving sine when the ambience plays
  waveAmp += ((soundOn ? 1 : 0) - waveAmp) * (1 - Math.exp(-dt * 6));
  let d = "M0 7";
  for (let x = 0; x <= 64; x += 2) {
    const env = Math.sin((x / 64) * Math.PI);
    d += ` L${x} ${(7 + Math.sin(x * 0.35 - t * 8) * 5 * env * waveAmp).toFixed(2)}`;
  }
  wavePath.setAttribute("d", d);

  requestAnimationFrame(frame);
}

// ———————————— boot ————————————
Promise.all([document.fonts.ready, stage.ready, new Promise((r) => setTimeout(r, reduced ? 200 : 1300))]).then(() => {
  clearInterval(ticker);
  bump(12);
  readScroll();
  current = target;
  requestAnimationFrame(frame);
  setTimeout(() => loader.classList.add("done"), 250);
  routeFromHash(false);
});
