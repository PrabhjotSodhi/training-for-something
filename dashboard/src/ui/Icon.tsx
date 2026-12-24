import { Sparkle, type LucideIcon } from "lucide-react";
import "./ui.css";

/** Every icon in the app: a Lucide glyph at one stroke. 16 sits beside text, 20 in navigation and buttons, 24 as a feature. */
export function Icon({ of: Glyph, size = 16, label, className }: { of: LucideIcon; size?: 16 | 20 | 24; label?: string; className?: string }) {
  return <Glyph size={size} strokeWidth={1.5} className={className} aria-label={label} aria-hidden={label ? undefined : true} />;
}

/** The star on everything the coach wrote. */
export function CoachStar({ size = 20 }: { size?: 16 | 20 }) {
  return <Icon of={Sparkle} size={size} className="coach-star" />;
}
