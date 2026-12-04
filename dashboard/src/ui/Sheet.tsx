import { useEffect, useId, useRef, type ReactNode } from "react";
import { ease, play } from "./motion";
import "./ui.css";

type Props = { open: boolean; title: string; onClose: () => void; children: ReactNode };

const phone = () => matchMedia("(max-width: 599px)").matches;

/** A modal panel: a bottom sheet on a phone, a centred panel on wider screens. */
export function Sheet({ open, title, onClose, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const element = dialog.current!;
    const rise = phone()
      ? [{ transform: "translateY(100%)" }, { transform: "none" }]
      : [{ opacity: 0, transform: "translateY(24px)" }, { opacity: 1, transform: "none" }];
    const dim = [{ opacity: 0 }, { opacity: 1 }];
    if (open && !element.open) {
      // The native modal dialog keeps focus inside, makes the page behind inert and restores focus on close.
      element.showModal();
      play(element, rise, { duration: 600, easing: ease.open });
      play(element, dim, { duration: 200, easing: "linear", pseudoElement: "::backdrop" });
    } else if (!open && element.open) {
      const leave = { direction: "reverse", easing: ease.exit } as const;
      Promise.all([
        play(element, rise, { ...leave, duration: 350 }),
        play(element, dim, { ...leave, duration: 200, pseudoElement: "::backdrop" }),
      ]).then(() => {
        element.getAnimations({ subtree: true }).forEach((animation) => animation.cancel());
        element.close();
      });
    }
  }, [open]);

  return (
    <dialog
      ref={dialog}
      className="sheet"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onKeyDown={(event) => {
        // Escape closes only the sheet, not the page under it.
        if (event.key === "Escape") event.stopPropagation();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <header className="sheet-header">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="sheet-close" aria-label="Close" onClick={onClose}>
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            <path d="m6 6 12 12M18 6 6 18" />
          </svg>
        </button>
      </header>
      <div className="sheet-body">{children}</div>
    </dialog>
  );
}
