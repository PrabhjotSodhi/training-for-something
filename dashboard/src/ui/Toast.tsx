import { useEffect, useRef } from "react";
import { ease, play } from "./motion";
import "./ui.css";

const SHOWN_MS = 2400;

/** A short note at the bottom of the screen. A new message replaces the old one. */
export function Toast({ message, onDone }: { message?: string; onDone: () => void }) {
  const note = useRef<HTMLParagraphElement>(null);
  const done = useRef(onDone);
  done.current = onDone;

  useEffect(() => {
    if (!message) return;
    const element = note.current!;
    const shown = [{ opacity: 0, transform: "translateY(16px)" }, { opacity: 1, transform: "none" }];
    play(element, shown, { duration: 400, easing: ease.punch });
    const hide = { duration: 200, direction: "reverse", easing: ease.exit } as const;
    const timer = setTimeout(() => play(element, shown, hide).then(() => done.current()), SHOWN_MS);
    return () => clearTimeout(timer);
  }, [message]);

  // The live region stays mounted so screen readers hear each new message.
  return (
    <div className="toast-region" role="status">
      {message && (
        <p ref={note} className="toast">
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="m5 12.5 4.5 4.5L19 7.5" />
          </svg>
          {message}
        </p>
      )}
    </div>
  );
}
