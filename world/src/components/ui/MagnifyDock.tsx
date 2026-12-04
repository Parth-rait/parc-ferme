// New in Parc Fermé (design): a magnifying dock, after the owner's reference (a macOS-style dock): items grow toward the
// pointer and show their label above. Plain React and CSS (no animation library): each item's size follows its distance
// from the pointer on a cosine curve; CSS transitions give the spring. Buttons, so keys and controllers reach every item.
"use client";

import React, { useCallback, useRef, useState } from "react";
import { focusOnHover } from "@/components/menu/useFocusNav";
import { cx } from "./styles";

export interface DockEntry {
  id: string;
  label: string;
  /** What the item shows (an icon, a swatch, a crest) */
  face: React.ReactNode;
  active?: boolean;
  onSelect: () => void;
}

export const MagnifyDock: React.FC<{
  items: readonly DockEntry[];
  "aria-label": string;
  /** Item size at rest and at the pointer (px) */
  base?: number;
  magnified?: number;
  /** How far from the pointer an item still grows (px) */
  reach?: number;
  className?: string;
}> = ({ items, "aria-label": label, base = 52, magnified = 82, reach = 170, className }) => {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const [x, setX] = useState<number | null>(null);
  const sizeOf = useCallback(
    (i: number) => {
      const el = refs.current[i];
      if (x === null || !el) return base;
      const r = el.getBoundingClientRect();
      const d = Math.abs(x - (r.left + r.width / 2));
      if (d >= reach) return base;
      const t = 0.5 + 0.5 * Math.cos((Math.PI * d) / reach);
      return base + (magnified - base) * t;
    },
    [x, base, magnified, reach]
  );
  return (
    <div
      role="group"
      aria-label={label}
      className={cx("pf-dock", className)}
      style={{ height: base + 22 }}
      onPointerMove={(e) => e.pointerType === "mouse" && setX(e.clientX)}
      onPointerLeave={() => setX(null)}
    >
      {items.map((it, i) => {
        const size = sizeOf(i);
        return (
          <button
            key={it.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            aria-pressed={it.active === true}
            aria-label={it.label}
            data-selected={it.active ? "" : undefined}
            data-nav-default={it.active ? "" : undefined}
            onClick={it.onSelect}
            onPointerEnter={focusOnHover}
            className="pf-dock-item"
            style={{ width: size, height: size }}
          >
            {it.face}
            <span aria-hidden className="pf-dock-label">
              {it.label}
            </span>
          </button>
        );
      })}
    </div>
  );
};
