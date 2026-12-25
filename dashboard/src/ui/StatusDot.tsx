import "./ui.css";

/** Coloured while data arrives, red when it stopped, grey before it starts. */
export function StatusDot({ active, quiet }: { active: boolean; quiet?: boolean }) {
  return <span className={quiet ? "status-dot quiet" : active ? "status-dot active" : "status-dot"} aria-hidden="true" />;
}

/** How long ago something last happened, such as "Last data 5 min ago". */
export function arrival(timestamp: string, label = "Last data") {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(timestamp)) / 60000));
  if (minutes < 1) return `${label} just now`;
  if (minutes < 60) return `${label} ${minutes} min ago`;
  if (minutes < 1440) return `${label} ${Math.floor(minutes / 60)} h ago`;
  const days = Math.floor(minutes / 1440);
  return `${label} ${days} ${days === 1 ? "day" : "days"} ago`;
}
