import { ChevronDown } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Icon } from "./Icon";
import { Sheet } from "./Sheet";

/** The page's date or period: one pill at the top right that opens one sheet. Food picks a day there, Body and Training a period. */
export function DateControl({ label, title, disabled, children }: {
  label: string;
  title: string;
  disabled?: boolean;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return (
    <>
      <button type="button" className="date-control" onClick={() => setOpen(true)} disabled={disabled}>
        {label}
        <Icon of={ChevronDown} />
      </button>
      <Sheet open={open} title={title} onClose={close}>
        {children(close)}
      </Sheet>
    </>
  );
}
