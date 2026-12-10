import { useState } from "react";
import { FIRST_MEAL } from "../ui/celebrate";
import { LogFood } from "../food/LogFood";
import { AddReport } from "../labs/AddReport";
import { FileText, Plus, Utensils } from "lucide-react";
import { Icon } from "../ui/Icon";

const MENU = "add-menu";

const plus = (
  <Icon of={Plus} size={24} />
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
          <Icon of={Utensils} size={20} />
        </button>
        <button type="button" onClick={() => start("lab")}>
          Lab report
          <Icon of={FileText} size={20} />
        </button>
      </div>
      <LogFood open={flow === "meal"} onClose={() => setFlow(undefined)} onSaved={(saved) => onSaved(saved.first ? FIRST_MEAL : "Meal saved")} />
      <AddReport open={flow === "lab"} onClose={() => setFlow(undefined)} />
    </>
  );
}
