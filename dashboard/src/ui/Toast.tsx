import { useEffect, useRef } from "react";
import { ease, play } from "./motion";
import "./ui.css";
import { Check } from "lucide-react";
import { Icon } from "./Icon";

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
          <Icon of={Check} />
          {message}
        </p>
      )}
    </div>
  );
}
