import { createContext, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ease, play } from "./motion";
import "./glass.css";
import "./ui.css";
import { X } from "lucide-react";
import { Icon } from "./Icon";

type Props = {
  open: boolean;
  title: string;
  onClose: () => void;
  /** A sheet that saves something: a child can put a confirm button in the toolbar and swap the title for a field. */
  saves?: boolean;
  /** Full height, with the last child pinned to the bottom. */
  tall?: boolean;
  /** An Apple alert: small, centred on every screen and without a close button, since its own buttons close it. */
  alert?: boolean;
  /** Content starts at the top edge, under the close button, with its own picture and heading. The title names the sheet for screen readers. */
  cover?: boolean;
  children: ReactNode;
};

/** The toolbar of a sheet that saves, for a child to portal its confirm button into. */
export const SheetHeader = createContext<HTMLElement | null>(null);

const phone = () => matchMedia("(max-width: 599px)").matches;

/** A modal panel: a bottom sheet on a phone, a centred panel on wider screens.
    A toolbar of glass buttons (close left, confirm right), then a large title at the top of the content. */
export function Sheet({ open, title, onClose, saves, tall, alert, cover, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [header, setHeader] = useState<HTMLElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const element = dialog.current!;
    const rise = phone() && !alert
      ? [{ transform: "translateY(100%)" }, { transform: "none" }]
      : [{ opacity: 0, transform: "translateY(24px)" }, { opacity: 1, transform: "none" }];
    const dim = [{ opacity: 0 }, { opacity: 1 }];
    if (open && !element.open) {
      // The native modal dialog keeps focus inside, makes the page behind inert and restores focus on close.
      element.showModal();
      play(element, rise, { duration: 260, easing: ease.standard });
      play(element, dim, { duration: 150, easing: "linear", pseudoElement: "::backdrop" });
    } else if (!open && element.open) {
      const leave = { direction: "reverse", easing: ease.exit } as const;
      Promise.all([
        play(element, rise, { ...leave, duration: 180 }),
        play(element, dim, { ...leave, duration: 150, pseudoElement: "::backdrop" }),
      ]).then(() => {
        element.getAnimations({ subtree: true }).forEach((animation) => animation.cancel());
        element.close();
      });
    }
  }, [open]);

  return (
    <dialog
      ref={dialog}
      className={["sheet scroll-hover", saves && "saves", tall && "tall", alert && "alert", cover && "cover"].filter(Boolean).join(" ")}
      aria-labelledby={titleId}
      onCancel={(event) => {
        // React passes a sheet's cancel up to the sheet it opened from, even through a portal.
        if (event.target !== event.currentTarget) return;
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
      {!alert && (
        <header ref={setHeader} className="sheet-header">
          <button type="button" className="sheet-close glass" aria-label="Close" onClick={onClose}>
            <Icon of={X} />
          </button>
        </header>
      )}
      <div className="sheet-body">
        <h2 id={titleId} className="sheet-title">{title}</h2>
        <SheetHeader.Provider value={saves ? header : null}>{children}</SheetHeader.Provider>
      </div>
    </dialog>
  );
}
