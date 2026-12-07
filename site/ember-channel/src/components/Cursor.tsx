import { useEffect, useRef } from "react";
import styles from "./Cursor.module.css";

export function Cursor() {
  const disc = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const fine = matchMedia("(hover: hover) and (pointer: fine)").matches;
    if (!fine || !disc.current) return;
    const node = disc.current;
    const pointer = { x: -100, y: -100, tx: -100, ty: -100, seen: false };
    let raf = 0;
    let last = performance.now();
    const move = (event: PointerEvent) => {
      pointer.tx = event.clientX; pointer.ty = event.clientY; pointer.seen = true;
      node.classList.add(styles.visible);
    };
    const leave = (event: MouseEvent) => {
      if (event.relatedTarget === null) { pointer.seen = false; node.classList.remove(styles.visible); }
    };
    const frame = (now: number) => {
      const dt = now - last; last = now;
      const k = 1 - Math.pow(.7, dt / 16.67);
      pointer.x += (pointer.tx - pointer.x) * k;
      pointer.y += (pointer.ty - pointer.y) * k;
      node.style.transform = `translate3d(${pointer.x}px, ${pointer.y}px, 0)`;
      raf = requestAnimationFrame(frame);
    };
    window.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("mouseout", leave);
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("mouseout", leave);
    };
  }, []);
  return <div className={styles.cursor} ref={disc} aria-hidden="true" />;
}
