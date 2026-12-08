import type { Change } from "./types";

const marks: Partial<Record<Change["kind"], string>> = { add: "+", remove: "−", move: "→" };
const icons: Partial<Record<Change["kind"], string>> = { goal: "M5 21V4h11l-2 4 2 4H5", change: "M4 20h4L19 9l-4-4L4 16v4Z" };
const spoken: Record<Change["kind"], string> = { goal: "Goal", add: "Add", remove: "Remove", move: "Move", change: "Change" };

/** Changes as diff rows: added with a plus, removed struck through, moved and changed with the old value struck. */
export function ChangeRows({ changes }: { changes: (Change & { detail?: string })[] }) {
  return (
    <ul className="change-rows">
      {changes.map((change) => (
        <li key={`${change.kind}-${change.label}-${change.day}`} className={`change-row ${change.kind}`}>
          <span className="change-mark" aria-label={spoken[change.kind]}>
            {icons[change.kind] ? (
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d={icons[change.kind]} />
              </svg>
            ) : marks[change.kind]}
          </span>
          <span className="change-what">
            {change.was_label && <del>{change.was_label}</del>}
            <span className="change-label">{change.label}</span>
            {change.detail && <span className="change-detail">{change.detail}</span>}
          </span>
          <span className="change-day">
            {change.was_day && <del>{change.was_day}</del>}
            {change.day}
          </span>
        </li>
      ))}
    </ul>
  );
}
