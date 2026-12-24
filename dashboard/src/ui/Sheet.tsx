import { createContext, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ease, play } from "./motion";
import { phoneSheet } from "./sheetMotion";
import { touch } from "./spring";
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

let openSheets = 0;
let pinnedAt = 0;

/** Keeps the page still behind open sheets. Phone Home Screen apps ignore overflow: hidden, so under 900 px
    the body is pinned in place instead. Wider screens keep the sticky sidebar where it is. */
function holdPage(hold: boolean) {
  const body = document.body.style;
  const pin = matchMedia("(max-width: 899px)").matches;
  if (hold && openSheets++ === 0) {
    pinnedAt = scrollY;
    document.documentElement.style.overflow = "hidden";
    if (pin) Object.assign(body, { position: "fixed", top: `-${pinnedAt}px`, left: "0", right: "0" });
  } else if (!hold && --openSheets === 0) {
    document.documentElement.style.overflow = "";
    if (body.position === "fixed") {
      Object.assign(body, { position: "", top: "", left: "", right: "" });
      scrollTo(0, pinnedAt);
    }
  }
}

/** A modal panel: a bottom sheet on a phone, a centred panel on wider screens.
    A toolbar of glass buttons (close left, confirm right), then a large title at the top of the content. */
export function Sheet({ open, title, onClose, saves, tall, alert, cover, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [header, setHeader] = useState<HTMLElement | null>(null);
  const titleId = useId();
  const motion = useRef<ReturnType<typeof phoneSheet>>(undefined);
  const latest = useRef({ open, onClose });
  latest.current = { open, onClose };

  // A page can leave the screen with its sheet open. An open dialog would block the page that follows.
  useLayoutEffect(() => {
    const element = dialog.current!;
    return () => {
      motion.current?.stop();
      motion.current = undefined;
      if (!element.open) return;
      element.close();
      if (latest.current.open) latest.current.onClose();
    };
  }, []);

  useLayoutEffect(() => {
    const element = dialog.current!;
    if (phone() && touch() && !alert) {
      if (open) {
        motion.current ??= phoneSheet(element, () => latest.current.onClose());
        motion.current.rise();
        element.focus({ preventScroll: true });
      } else if (element.open) {
        motion.current!.fall().then((left) => { if (left && !latest.current.open) element.close(); });
      }
      return;
    }
    const rise = phone() && !alert
      ? [{ transform: "translateY(100%)" }, { transform: "none" }]
      : [{ opacity: 0, transform: "translateY(24px)" }, { opacity: 1, transform: "none" }];
    const dim = [{ opacity: 0 }, { opacity: 1 }];
    if (open && !element.open) {
      // The native modal dialog keeps focus inside, makes the page behind inert and restores focus on close.
      element.showModal();
      // The browser focuses the first control, which iOS draws as if picked from a keyboard. The sheet takes focus
      // instead: screen readers read its title and Tab reaches Close next.
      element.focus({ preventScroll: true });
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

  useLayoutEffect(() => {
    if (!open) return;
    holdPage(true);
    return () => holdPage(false);
  }, [open]);

  // A phone keyboard covers the bottom of the screen. The sheet sits above it with its toolbar in view, as a native sheet does.
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!open || !viewport || !phone()) return;
    const style = dialog.current!.style;
    const fit = () => {
      style.setProperty("--visible", `${viewport.height}px`);
      style.setProperty("--below", `${Math.max(0, innerHeight - viewport.height - viewport.offsetTop)}px`);
    };
    fit();
    viewport.addEventListener("resize", fit);
    viewport.addEventListener("scroll", fit);
    return () => {
      viewport.removeEventListener("resize", fit);
      viewport.removeEventListener("scroll", fit);
    };
  }, [open]);

  return (
    <dialog
      ref={dialog}
      tabIndex={-1}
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
        const sheet = event.currentTarget;
        const passes = motion.current?.passes(event.target as Element);
        if (open && event.target === sheet) onClose();
        if (!passes) return;
        // The tap was for the page behind, so it does not wait for the sheet to be gone.
        sheet.close();
        document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>("a, button, label, input")?.click();
      }}
    >
      {!alert && (
        <header ref={setHeader} className="sheet-header">
          <button type="button" className="sheet-close glass" aria-label="Close" onClick={onClose}>
            <Icon of={X} />
          </button>
          <span className="sheet-name" aria-hidden="true">{title}</span>
        </header>
      )}
      <div className="sheet-body">
        <h2 id={titleId} className="sheet-title">{title}</h2>
        <SheetHeader.Provider value={saves ? header : null}>{children}</SheetHeader.Provider>
      </div>
    </dialog>
  );
}
