import { useEffect, useRef } from "react";

const TARGETS = "a[href], button:not(:disabled), summary, [role='button']";
const TEXT = "input:not([type='button'], [type='submit'], [type='checkbox'], [type='radio'], [type='range']), textarea, [contenteditable]";
const TOP_LAYER = "dialog[open], [popover]:popover-open";
// Tiles and cards are too big to wear the pointer. They keep their own hover tint.
const BIGGEST = { width: 400, height: 96 };

/** The item the pointer sits on. Inside a group of close items (data-snap) the pointer keeps the current
    item across the gaps and moves on only once it reaches the next one. Anything else takes the pointer
    only while it is over it. */
function itemAt(x: number, y: number, current: HTMLElement | null) {
  const under = document.elementFromPoint(x, y);
  if (!under || under.closest(TEXT)) return null;
  const hit = under.closest<HTMLElement>(TARGETS);
  const group = under.closest<HTMLElement>("[data-snap]");
  if (hit && (group?.contains(hit) || (hit.offsetWidth <= BIGGEST.width && hit.offsetHeight <= BIGGEST.height))) return hit;
  if (!group) return null;
  if (current && group.contains(current)) return current;
  let best: HTMLElement | null = null;
  let bestGap = Infinity;
  for (const item of group.querySelectorAll<HTMLElement>(TARGETS)) {
    const r = item.getBoundingClientRect();
    const gap = Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom));
    if (gap < bestGap) {
      best = item;
      bestGap = gap;
    }
  }
  return best;
}

/** A soft round pointer for mice that grows into a highlight around the item under it, like a tablet
    pointer. Touch, pen, keyboards and reduced motion keep the system cursor. */
export function Pointer() {
  const blob = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const fine = matchMedia("(hover: hover) and (pointer: fine)");
    const still = matchMedia("(prefers-reduced-motion: reduce)");
    if (!fine.matches || still.matches) return;
    const el = blob.current!;
    const root = document.documentElement;
    let over: HTMLElement | null = null;
    let at = { x: -100, y: -100 };
    let raisedFor: Element | null = null;
    let settle = 0;

    const show = (on: boolean) => {
      el.classList.toggle("shown", on);
      root.classList.toggle("pointer-on", on);
    };
    const lean = (item: HTMLElement | null, x = 0, y = 0) => {
      // Items under a sliding highlight stay put, so they never slip off it.
      if (item && !item.closest("[data-glide]")) item.style.translate = x || y ? `${x}px ${y}px` : "";
    };
    const place = () => {
      const next = itemAt(at.x, at.y, over);
      if (over && over !== next) {
        lean(over);
        if (!next) {
          // Leaving an item: shrink back to the dot on the same curve, then follow the pointer directly.
          el.classList.add("settle");
          clearTimeout(settle);
          settle = window.setTimeout(() => el.classList.remove("settle"), 450);
        }
      }
      over = next;
      el.classList.toggle("on", !!over);
      if (over) {
        const r = over.getBoundingClientRect();
        const [lx, ly] = (over.style.translate || "0 0").split(" ").map(parseFloat);
        const left = r.left - (lx || 0);
        const top = r.top - (ly || 0);
        const dx = (at.x - (left + r.width / 2)) * 0.06;
        const dy = (at.y - (top + r.height / 2)) * 0.06;
        el.style.translate = `${left + dx}px ${top + dy}px`;
        el.style.width = `${r.width}px`;
        el.style.height = `${r.height}px`;
        el.style.borderRadius = getComputedStyle(over).borderRadius;
        lean(over, dx, dy);
      } else {
        el.style.translate = `${at.x - 9}px ${at.y - 9}px`;
        el.style.width = el.style.height = "18px";
        el.style.borderRadius = "9px";
      }
    };

    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return show(false);
      at = { x: e.clientX, y: e.clientY };
      const target = e.target as Element;
      // Text keeps the system text cursor.
      if (target.closest(TEXT)) {
        lean(over);
        over = null;
        return show(false);
      }
      // Sheets and popovers sit in the top layer, above the pointer, so the pointer rejoins it on top.
      const layer = target.closest(TOP_LAYER);
      if (layer && layer !== raisedFor) {
        el.hidePopover();
        el.showPopover();
      }
      raisedFor = layer;
      show(true);
      place();
    };
    const leave = (e: MouseEvent) => {
      if (!e.relatedTarget) show(false);
    };
    const scroll = () => over && place();
    // A click in a gap inside a group goes to the item the pointer has snapped to.
    const click = (e: MouseEvent) => {
      const target = e.target as Element;
      if (!over || target.closest(TARGETS) || !target.closest("[data-snap]")?.contains(over)) return;
      e.preventDefault();
      e.stopPropagation();
      over.click();
    };

    el.showPopover();
    window.addEventListener("pointermove", move);
    document.addEventListener("mouseout", leave);
    window.addEventListener("scroll", scroll, true);
    document.addEventListener("click", click, true);
    return () => {
      show(false);
      lean(over);
      clearTimeout(settle);
      window.removeEventListener("pointermove", move);
      document.removeEventListener("mouseout", leave);
      window.removeEventListener("scroll", scroll, true);
      document.removeEventListener("click", click, true);
    };
  }, []);
  return <div ref={blob} className="pointer" popover="manual" aria-hidden="true" />;
}
