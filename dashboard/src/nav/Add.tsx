import { useState } from "react";
import { LogFood } from "../food/LogFood";
import { AddReport } from "../labs/AddReport";

const MENU = "add-menu";

const plus = (
  <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <path d="M12 5v14M5 12h14" />
  </svg>
);

/** Phone: the round "+" beside the tab bar. */
export function AddButton() {
  return (
    <button type="button" className="add-button glass" popoverTarget={MENU} aria-label="Add">
      {plus}
    </button>
  );
}

/** Desktop: the Add row in the sidebar. */
export function AddRow() {
  return (
    <button type="button" className="sidebar-add" popoverTarget={MENU}>
      {plus}
      Add
    </button>
  );
}

/** The two things a person adds, in a menu that rises from "+". Each opens its own sheet. */
export function AddMenu({ onSaved }: { onSaved: (message: string) => void }) {
  const [flow, setFlow] = useState<"meal" | "lab">();
  const start = (next: "meal" | "lab") => {
    document.getElementById(MENU)?.hidePopover();
    setFlow(next);
  };
  return (
    <>
      <div id={MENU} popover="auto" className="add-menu glass glass-text">
        <button type="button" onClick={() => start("meal")}>
          Log a meal
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M7 3v18M4.5 3v5a2.5 2.5 0 0 0 5 0V3M17 21V3c-2.2 1.2-3.5 4-3.5 8H17" />
          </svg>
        </button>
        <button type="button" onClick={() => start("lab")}>
          Lab report
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M6 3h8l4 4v14H6ZM14 3v4h4M9 12h6M9 16h6" />
          </svg>
        </button>
      </div>
      <LogFood open={flow === "meal"} onClose={() => setFlow(undefined)} onSaved={() => onSaved("Meal saved")} />
      <AddReport open={flow === "lab"} onClose={() => setFlow(undefined)} />
    </>
  );
}
