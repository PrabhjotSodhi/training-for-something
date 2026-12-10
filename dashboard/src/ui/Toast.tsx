import { useEffect, useRef, useState } from "react";
import { ease, play } from "./motion";
import "./ui.css";
import { Check } from "lucide-react";
import { Icon } from "./Icon";

const SHOWN_MS = 2400;
// Long enough to read the note and reach Undo.
const UNDO_MS = 5000;
const SHOWN = [{ opacity: 0, transform: "translateY(16px)" }, { opacity: 1, transform: "none" }];
const HIDE = { duration: 200, direction: "reverse", easing: ease.exit } as const;

/** A short note at the bottom of the screen, with an optional action like Undo. A new message replaces the old one.
    An action takes focus so a keyboard can reach it, and the note waits while a pointer is on it. */
export function Toast({ message, action, onDone }: { message?: string; action?: { label: string; run: () => void }; onDone: () => void }) {
  const shownMs = action ? UNDO_MS : SHOWN_MS;
  const hasAction = !!action;
  const note = useRef<HTMLParagraphElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const done = useRef(onDone);
  done.current = onDone;
  const [hovered, setHovered] = useState(false);

  useEffect(() => {
    if (message) play(note.current!, SHOWN, { duration: 400, easing: ease.punch });
  }, [message]);

  useEffect(() => {
    if (!message || hovered) return;
    // A note replaced or removed mid fade must not finish for the next one.
    let live = true;
    const timer = setTimeout(() => play(note.current!, SHOWN, HIDE).then(() => live && done.current()), shownMs);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [message, shownMs, hovered]);

  useEffect(() => {
    if (!message || !hasAction) return;
    const before = document.activeElement as HTMLElement | null;
    button.current!.focus({ preventScroll: true });
    return () => {
      if (before?.isConnected) before.focus({ preventScroll: true });
    };
  }, [message, hasAction]);

  // The live region stays mounted so screen readers hear each new message.
  return (
    <div className="toast-region" role="status">
      {message && (
        <p ref={note} className="toast" onPointerEnter={() => setHovered(true)} onPointerLeave={() => setHovered(false)}>
          <Icon key={message} of={Check} />
          {message}
          {action && <button ref={button} type="button" className="button text toast-action" onClick={action.run}>{action.label}</button>}
        </p>
      )}
    </div>
  );
}
