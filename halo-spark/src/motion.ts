// Scroll motion: Lenis smooths the wheel, one frame loop reads the scroll once and hands it to every
// scroll-linked piece (the 3D stages, the pinned gallery, the drawn speed trace, parallax). Elements
// marked [data-reveal] rise into place once as they enter. With reduced motion there is no smoothing,
// no pinning and no reveal: the page is a plain scrolling page.
import Lenis from "lenis";

type Tick = () => void;
const ticks: Tick[] = [];
export const onScrollFrame = (fn: Tick) => ticks.push(fn);

/** Progress of an element's scroll track: 0 when its top meets the viewport top, 1 when its bottom meets the viewport bottom. */
export function trackProgress(el: HTMLElement) {
  const r = el.getBoundingClientRect();
  const span = r.height - innerHeight;
  return span > 0 ? Math.min(1, Math.max(0, -r.top / span)) : 0;
}

export function startMotion(reduced: boolean) {
  document.documentElement.classList.toggle("motion", !reduced);
  let lenis: Lenis | null = null;
  if (!reduced) {
    lenis = new Lenis({ lerp: 0.085, wheelMultiplier: 0.9, smoothWheel: true });
    if (import.meta.env.DEV) (window as unknown as { __lenis: Lenis }).__lenis = lenis; // for browser checks only
    // In-page links scroll through Lenis, so they ease like the wheel does.
    document.querySelectorAll<HTMLAnchorElement>('a[href^="#"]').forEach((a) => a.addEventListener("click", (e) => {
      const id = a.getAttribute("href")!.slice(1);
      const target = id && id !== "workbench" ? document.getElementById(id) : null;
      if (!target) return;
      e.preventDefault();
      lenis!.scrollTo(target, { offset: id === "top" ? 0 : -64, duration: 1.4 });
      history.replaceState(null, "", `#${id}`);
    }));
  }

  let dirty = true;
  const mark = () => (dirty = true);
  addEventListener("scroll", mark, { passive: true });
  addEventListener("resize", mark);
  const frame = (time: number) => {
    lenis?.raf(time);
    if (dirty) { dirty = false; for (const t of ticks) t(); }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);

  // Reveal once, as each piece comes into view.
  const items = document.querySelectorAll<HTMLElement>("[data-reveal]");
  if (reduced || !("IntersectionObserver" in window)) items.forEach((i) => i.classList.add("in"));
  else {
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (!e.isIntersecting) return;
      (e.target as HTMLElement).classList.add("in");
      io.unobserve(e.target);
    }), { rootMargin: "0px 0px -12% 0px" });
    items.forEach((i) => io.observe(i));
  }

  return {
    stop: () => lenis?.stop(),
    start: () => lenis?.start(),
    refresh: mark,
  };
}

/** The heritage gallery: vertical scroll moves the strip sideways while the section is pinned. */
export function pinGallery(section: HTMLElement, strip: HTMLElement, enabled: () => boolean) {
  const size = () => {
    if (!enabled()) { section.style.height = ""; strip.style.transform = ""; return; }
    const travel = Math.max(0, strip.scrollWidth - innerWidth);
    section.style.height = `${innerHeight + travel}px`;
  };
  addEventListener("resize", size);
  new ResizeObserver(size).observe(strip);
  size();
  onScrollFrame(() => {
    if (!enabled()) return;
    const travel = Math.max(0, strip.scrollWidth - innerWidth);
    strip.style.transform = `translate3d(${-trackProgress(section) * travel}px,0,0)`;
  });
}
