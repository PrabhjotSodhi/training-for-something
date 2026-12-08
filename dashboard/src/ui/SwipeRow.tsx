import { useEffect, useRef, useState, type CSSProperties, type MouseEvent, type PointerEvent, type ReactNode } from "react";
import "./ui.css";

// The red button's width when a row rests half swiped, as in Apple's lists.
const ACTION = 76;

const trash = (
  <svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden="true">
    <path d="M9.2 2.5h5.6l.8 2H20a1 1 0 0 1 0 2H4a1 1 0 0 1 0-2h4.4l.8-2Z" />
    <path d="M5.6 8h12.8l-.9 12.1a2 2 0 0 1-2 1.9H8.5a2 2 0 0 1-2-1.9L5.6 8Z" />
  </svg>
);

/** A list row. Swipe left for the red trash button, swipe all the way to drop it. A mouse gets the trash button on hover.
    A tap on a swiped row closes the swipe instead of reaching the row. */
export function SwipeRow({ label, onDrop, className, children }: { label: string; onDrop: () => void; className?: string; children: ReactNode }) {
  const [shift, setShift] = useState(0);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ x: number; y: number; from: number; width: number; moved: boolean } | null>(null);
  const swiped = useRef(false);
  const dropping = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(dropping.current), []);

  function drop() {
    setShift(-(drag.current?.width ?? 400));
    dropping.current = setTimeout(onDrop, 200);
  }

  function down(event: PointerEvent<HTMLDivElement>) {
    swiped.current = false;
    // A mouse gets the trash button on hover instead, and a drag in a field selects its text.
    if (event.pointerType === "mouse" || (event.target as Element).closest("input, select, textarea")) return;
    drag.current = { x: event.clientX, y: event.clientY, from: shift, width: event.currentTarget.offsetWidth, moved: false };
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const start = drag.current;
    if (!start) return;
    const dx = event.clientX - start.x;
    const dy = event.clientY - start.y;
    if (!start.moved) {
      if (Math.abs(dy) > 8 && Math.abs(dy) > Math.abs(dx)) drag.current = null;
      if (Math.abs(dx) < 8 || Math.abs(dx) < Math.abs(dy)) return;
      start.moved = swiped.current = true;
      event.currentTarget.setPointerCapture(event.pointerId);
      setDragging(true);
    }
    setShift(Math.min(0, Math.max(-start.width, start.from + dx)));
  }

  function up() {
    const start = drag.current;
    setDragging(false);
    if (!start?.moved) return (drag.current = null);
    if (shift < -start.width * 0.6) return drop();
    drag.current = null;
    setShift(shift < -ACTION / 2 ? -ACTION : 0);
  }

  function tap(event: MouseEvent) {
    if (!swiped.current && !shift) return;
    event.stopPropagation();
    if (swiped.current) swiped.current = false;
    else setShift(0);
  }

  const classes = ["swipe-row", className, shift && "moved", dragging && "dragging"];
  return (
    <li className={classes.filter(Boolean).join(" ")} style={{ "--shift": `${shift}px` } as CSSProperties}>
      <button type="button" className="swipe-drop" aria-label={label} onClick={drop}>
        {trash}
      </button>
      <div className="swipe-slide" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onClickCapture={tap}>
        {children}
      </div>
    </li>
  );
}
