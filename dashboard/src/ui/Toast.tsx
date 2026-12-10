import { useEffect, useRef } from "react";
import { ease, play } from "./motion";
import "./ui.css";
import { Check } from "lucide-react";
import { Icon } from "./Icon";

const SHOWN_MS = 2400;
// Long enough to read the note and reach Undo.
const UNDO_MS = 5000;

/** A short note at the bottom of the screen, with an optional action like Undo. A new message replaces the old one. */
export function Toast({ message, action, onDone }: { message?: string; action?: { label: string; run: () => void }; onDone: () => void }) {
  const shownMs = action ? UNDO_MS : SHOWN_MS;
  const note = useRef<HTMLParagraphElement>(null);
  const done = useRef(onDone);
  done.current = onDone;

  useEffect(() => {
    if (!message) return;
    const element = note.current!;
    const shown = [{ opacity: 0, transform: "translateY(16px)" }, { opacity: 1, transform: "none" }];
    play(element, shown, { duration: 400, easing: ease.punch });
    const hide = { duration: 200, direction: "reverse", easing: ease.exit } as const;
    const timer = setTimeout(() => play(element, shown, hide).then(() => done.current()), shownMs);
    return () => clearTimeout(timer);
  }, [message, shownMs]);

  // The live region stays mounted so screen readers hear each new message.
  return (
    <div className="toast-region" role="status">
      {message && (
        <p ref={note} className="toast">
          <Icon of={Check} />
          {message}
          {action && <button type="button" className="button text toast-action" onClick={action.run}>{action.label}</button>}
        </p>
      )}
    </div>
  );
}
