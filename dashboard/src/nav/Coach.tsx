import { useEffect, useRef, useState, type ReactNode } from "react";
import { getJson, HttpError, postJson } from "../http";
import type { Change, Suggestion } from "../suggestions/types";
import { AppLogo } from "../ui/AppLogo";
import { SwipeRow } from "../ui/SwipeRow";
import "../suggestions/suggestions.css";

const POPOVER = "coach-popover";

const spark = (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true">
    <path d="M12 2.5l1.8 5.2 5.2 1.8-5.2 1.8L12 16.5l-1.8-5.2L5 9.5l5.2-1.8Z" />
    <path d="M18.5 14l.9 2.6 2.6.9-2.6.9-.9 2.6-.9-2.6-2.6-.9 2.6-.9Z" />
  </svg>
);

const SPORTS: Record<string, ReactNode> = {
  run: <path d="M13.5 4.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 0 0-3 0M6 21l3.5-5.5 3 2L14 21M9.5 15.5l1-5 4 1.5 3 3M10.5 10.5 7 12" />,
  strength: <path d="M6.5 7v10M3.5 9.5v5M17.5 7v10M20.5 9.5v5M6.5 12h11" />,
};
const OTHER = <path d="M3 12h4l2-5 4 10 2-5h6" />;
const GOAL = <path d="M5 21V4h11l-2 4 2 4H5" />;

/** Open coach suggestions. `gone` drops the first once it is saved, dismissed or deleted. */
export function useSuggestions() {
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  useEffect(() => {
    getJson<Suggestion[]>("/api/proposals").then(setSuggestions, () => setSuggestions([]));
  }, []);
  return { first: suggestions[0], gone: () => setSuggestions((left) => left.slice(1)) };
}

/** The coach button with its dot. It shows only while a suggestion waits. */
export function CoachButton({ row }: { row?: boolean }) {
  return (
    <button type="button" className={row ? "sidebar-coach" : "coach-button"} popoverTarget={POPOVER} aria-label={row ? undefined : "Coach suggestion"}>
      {spark}
      {row && "Coach suggestion"}
      <i className="coach-dot" aria-hidden="true" />
    </button>
  );
}

const km = (metres: number) => (metres / 1000).toLocaleString(undefined, { maximumFractionDigits: 1 });
const minutes = (seconds: number) => String(Math.round(seconds / 60));

/** Distance, time and the apps it goes to. An old value that differs is struck before the new one. */
function details(change: Change): [string, ReactNode][] {
  const rows: [string, ReactNode][] = [];
  const pair = (now: number, was: number | null | undefined, show: (value: number) => string, unit: string) => (
    <>
      {was != null && show(was) !== show(now) && <del>{show(was)}</del>} {show(now)} {unit}
    </>
  );
  if (change.distance_m) rows.push(["Distance", pair(change.distance_m, change.was_distance_m, km, "km")]);
  if (change.duration_s) rows.push(["Time", pair(change.duration_s, change.was_duration_s, minutes, "min")]);
  if (change.apps?.length)
    rows.push([
      "Sends to",
      change.apps.map((app) => (
        <span key={app} className="coach-app">
          <AppLogo label={app} />
          {app}
        </span>
      )),
    ]);
  return rows;
}

/** The line under a change's name: the old value struck, then the new one. */
function Line({ change }: { change: Change }) {
  if (change.kind === "move")
    return (
      <>
        <del>{change.was_day}</del>
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-label="to">
          <path d="M5 12h14M13 6l6 6-6 6" />
        </svg>
        <b>{change.day}</b>
      </>
    );
  if (change.kind === "remove") return <del>{change.day}</del>;
  return (
    <>
      {change.was_label && <del>{change.was_label}</del>}
      <span>{change.day}</span>
    </>
  );
}

/** One change, in a swipe row that drops it. Tap for its details. */
function Row({ change, onDrop }: { change: Change; onDrop: () => void }) {
  const [open, setOpen] = useState(false);
  const more = details(change);
  const icon = change.kind === "goal" ? GOAL : (SPORTS[change.family ?? ""] ?? OTHER);
  return (
    <SwipeRow className={`coach-row ${change.kind}`} label={`Drop ${change.label}`} onDrop={onDrop}>
      <button type="button" className="coach-main" aria-expanded={more.length ? open : undefined} onClick={() => more.length && setOpen(!open)}>
        <span className="coach-icon">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {icon}
          </svg>
        </span>
        <span className="coach-text">
          <span className="coach-name">{change.label}</span>
          <span className="coach-line">
            <Line change={change} />
          </span>
        </span>
        {more.length > 0 && (
          <svg className="coach-chevron" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m6 9 6 6 6-6" />
          </svg>
        )}
      </button>
      {open && (
        <dl className="coach-details">
          {more.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </SwipeRow>
  );
}

type State = "open" | "saving" | "dismissing" | "stale";

/** One suggestion's changes, with Not now and Save. Save applies the changes left. Closing brings dropped ones back. */
export function CoachPopover({ suggestion, onSaved, onGone }: { suggestion: Suggestion; onSaved: () => void; onGone: () => void }) {
  const [state, setState] = useState<State>("open");
  const [error, setError] = useState<string>();
  const [dropped, setDropped] = useState<number[]>([]);
  const [opens, setOpens] = useState(0);
  const popover = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = popover.current;
    const reset = (event: Event) => {
      if ((event as ToggleEvent).newState !== "closed") return;
      setDropped([]);
      setOpens((count) => count + 1);
    };
    element?.addEventListener("beforetoggle", reset);
    return () => element?.removeEventListener("beforetoggle", reset);
  }, []);

  async function act(action: "save" | "dismiss") {
    setError(undefined);
    setState(action === "save" ? "saving" : "dismissing");
    try {
      await postJson(`/api/proposals/${suggestion.id}/${action}`, action === "save" ? { drop: dropped } : undefined);
    } catch (reason) {
      if (reason instanceof HttpError && reason.status === 409) {
        setError(reason.message);
        return setState("stale");
      }
      if (reason instanceof HttpError && reason.status === 404) return onGone();
      setError(reason instanceof Error ? reason.message : String(reason));
      return setState("open");
    }
    popover.current?.hidePopover();
    if (action === "save") onSaved();
    onGone();
  }

  const left = suggestion.changes.map((change, index) => ({ change, index })).filter(({ index }) => !dropped.includes(index));
  const busy = state === "saving" || state === "dismissing";
  return (
    <div ref={popover} id={POPOVER} popover="auto" className="coach-popover glass glass-text" role="dialog" aria-labelledby="coach-title">
      <h2 id="coach-title">{spark}Coach suggestion</h2>
      {left.length > 0 && (
        <ul className="coach-rows">
          {left.map(({ change, index }) => (
            <Row key={`${opens}-${index}`} change={change} onDrop={() => setDropped((list) => [...list, index])} />
          ))}
        </ul>
      )}
      {state === "stale" && <p className="suggestion-stale" role="alert">{error}</p>}
      {error && state !== "stale" && <p className="suggestion-error" role="alert">{error}</p>}
      <div className="coach-actions">
        {state === "stale" ? (
          <button type="button" onClick={onGone}>Close</button>
        ) : (
          <>
            <button type="button" disabled={busy} onClick={() => act("dismiss")}>
              {state === "dismissing" ? "Dismissing…" : "Not now"}
            </button>
            <button type="button" className="coach-save" disabled={busy || !left.length} onClick={() => act("save")}>
              {state === "saving" ? "Saving…" : dropped.length ? `Save ${left.length}` : "Save"}
            </button>
          </>
        )}
      </div>
    </div>
  );
}
