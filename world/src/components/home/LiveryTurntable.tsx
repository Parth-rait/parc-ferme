// New in Parc Fermé (design, Horizon pass): the Blender studio car in a livery, on a turntable. 36 rendered frames
// (src/data/livery-renders.ts); drag to turn it, and when nobody holds it it turns slowly by itself (not under reduced
// motion). Pictures only: no game state is read or written.
"use client";

import React, { useEffect, useRef, useState } from "react";
import { TURN_FRAMES, hasLiveryRender, turnFrame } from "@/data/livery-renders";

/** Pixels of drag per frame (10 degrees) */
const DRAG_PX = 14;
/** Time between frames while it turns by itself */
const SPIN_MS = 140;
/** How long a let-go car waits before it turns by itself again */
const REST_MS = 2600;

export const LiveryTurntable: React.FC<{
  liveryId: string;
  /** What the picture shows, for screen readers */
  label: string;
  className?: string;
  /** Turn by itself when idle (default on) */
  spin?: boolean;
  /** The first frame shown (0 = front three-quarter) */
  start?: number;
}> = ({ liveryId, label, className = "", spin = true, start = 0 }) => {
  const [frame, setFrame] = useState(start);
  const drag = useRef<{ x: number; f: number } | null>(null);
  const restUntil = useRef(0);

  // Every frame of this livery, fetched up front so turning never waits on the network
  useEffect(() => {
    if (!hasLiveryRender(liveryId)) return;
    const imgs: HTMLImageElement[] = [];
    for (let i = 0; i < TURN_FRAMES; i++) {
      const img = new Image();
      img.decoding = "async";
      img.src = turnFrame(liveryId, i);
      imgs.push(img);
    }
    return () => {
      for (const img of imgs) img.src = "";
    };
  }, [liveryId]);

  useEffect(() => {
    if (!spin || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const id = window.setInterval(() => {
      if (drag.current || performance.now() < restUntil.current) return;
      setFrame((f) => f + 1);
    }, SPIN_MS);
    return () => window.clearInterval(id);
  }, [spin]);

  if (!hasLiveryRender(liveryId)) return null;
  return (
    <div
      role="img"
      aria-label={label}
      className={`relative cursor-grab touch-none select-none active:cursor-grabbing ${className}`}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = { x: e.clientX, f: frame };
      }}
      onPointerMove={(e) => {
        const d = drag.current;
        if (!d) return;
        setFrame(d.f - Math.round((e.clientX - d.x) / DRAG_PX));
      }}
      onPointerUp={() => {
        drag.current = null;
        restUntil.current = performance.now() + REST_MS;
      }}
      onPointerCancel={() => {
        drag.current = null;
      }}
    >
      <span aria-hidden className="fh-turn-shadow" />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={turnFrame(liveryId, frame)}
        alt=""
        width={960}
        height={418}
        draggable={false}
        className="pointer-events-none relative h-full w-full object-contain"
      />
    </div>
  );
};
