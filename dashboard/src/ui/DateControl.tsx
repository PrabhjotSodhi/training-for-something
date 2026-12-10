import { ChevronDown, type LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Icon } from "./Icon";
import { Sheet } from "./Sheet";

/** The page's date or period: one pill at the top right that opens one sheet. Food picks a day there, Body and Training a period. */
export function DateControl({ label, title, disabled, icon, name, children }: {
  label: string;
  /** An icon before the label. With no label it stands alone and `name` says what it does. */
  icon?: LucideIcon;
  name?: string;
  title: string;
  disabled?: boolean;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return (
    <>
      <button type="button" className="date-control" onClick={() => setOpen(true)} disabled={disabled} aria-label={label ? undefined : name}>
        {icon && <Icon of={icon} />}
        {label}
        {(label || !icon) && <Icon of={ChevronDown} />}
      </button>
      <Sheet open={open} title={title} onClose={close}>
        {children(close)}
      </Sheet>
    </>
  );
}
