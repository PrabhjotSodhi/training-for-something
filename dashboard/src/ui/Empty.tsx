import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { Icon } from "./Icon";

/** The centred view for a place with nothing in it yet: an icon, a title, one line and one action. */
export function Empty({ icon, title, line, children }: { icon: LucideIcon; title: string; line?: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-icon"><Icon of={icon} /></span>
      <h2 className="card-title">{title}</h2>
      {line && <p>{line}</p>}
      {children}
    </div>
  );
}
