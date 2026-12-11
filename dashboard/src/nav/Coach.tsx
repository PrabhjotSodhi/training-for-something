import { useEffect, useRef, useState, type ReactNode } from "react";
import { getJson, HttpError, postJson } from "../http";
import type { Change, Suggestion } from "../suggestions/types";
import { AppLogo } from "../ui/AppLogo";
import { SwipeRow } from "../ui/SwipeRow";
import "../suggestions/suggestions.css";
import { Spinner } from "../ui/Spinner";
import { Activity, ArrowRight, ChevronDown, Dumbbell, Flag, PersonRunning, Sparkles, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";

const POPOVER = "coach-popover";

const spark = <Icon of={Sparkles} size={20} />;

const SPORTS: Record<string, LucideIcon> = { run: PersonRunning, strength: Dumbbell };

/** Open coach suggestions. `gone` drops one once it is saved or deleted.
    `hold` takes one out while its Undo shows, `undo` puts it back and `dismiss` drops it for good. */
export function useSuggestions() {
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [held, setHeld] = useState<Suggestion>();
  useEffect(() => {
    getJson<Suggestion[]>("/api/proposals").then(setSuggestions, () => setSuggestions([]));
  }, []);
  const gone = (id: number) => setSuggestions((left) => left.filter((other) => other.id !== id));
  // A dismiss that fails for any reason but "already gone" puts the suggestion back, so the person can drop it again.
  const send = (suggestion: Suggestion) =>
    postJson(`/api/proposals/${suggestion.id}/dismiss`).catch((reason) => {
      if (!(reason instanceof HttpError && reason.status === 404)) setSuggestions((left) => [suggestion, ...left]);
    });
  return {
    first: suggestions[0],
    held,
    gone,
    hold: (suggestion: Suggestion) => {
      // A second hold inside the first one's Undo time settles the first.
      if (held) send(held);
      gone(suggestion.id);
      setHeld(suggestion);
    },
    undo: () => {
      setSuggestions((left) => [held!, ...left]);
      setHeld(undefined);
    },
    dismiss: () => {
      send(held!);
      setHeld(undefined);
    },
  };
}

/** The coach button with its dot. It shows only while a suggestion waits. */
export function CoachButton({ row }: { row?: boolean }) {
  return (
    <button type="button" className={row ? "sidebar-coach" : "round-button coach-button"} popoverTarget={POPOVER} aria-label={row ? undefined : "Coach suggestion"}>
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
        <Icon of={ArrowRight} label="to" />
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
  // Drop asks first, like deleting a meal.
  const [dropping, setDropping] = useState(false);
  const more = details(change);
  const icon = change.kind === "goal" ? Flag : (SPORTS[change.family ?? ""] ?? Activity);
  return (
    <SwipeRow className={`coach-row ${change.kind}`} label={`Drop ${change.label}`} onDrop={onDrop}>
      <div className="coach-head">
      <button type="button" className="coach-main" aria-expanded={more.length ? open : undefined} onClick={() => more.length && setOpen(!open)}>
        <span className="coach-icon">
          <Icon of={icon} size={20} />
        </span>
        <span className="coach-text">
          <span className="coach-name">{change.label}</span>
          <span className="coach-line">
            <Line change={change} />
          </span>
        </span>
        {more.length > 0 && (
          <Icon of={ChevronDown} size={20} className="coach-chevron" />
        )}
      </button>
      {!dropping && <button type="button" className="button text coach-drop" aria-label={`Drop ${change.label}`} onClick={() => setDropping(true)}>Drop</button>}
      </div>
      {dropping && (
        <div className="food-actions">
          <button type="button" className="button" onClick={() => setDropping(false)}>Keep</button>
          <button type="button" className="button primary" onClick={onDrop}>Drop {change.label}</button>
        </div>
      )}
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

type State = "open" | "saving" | "stale";

/** One suggestion's changes and Save. Save applies the changes left, and dropping the last one dismisses it.
    Closing brings dropped ones back. */
export function CoachPopover({ suggestion, onSaved, onGone, onDropAll }: { suggestion: Suggestion; onSaved: () => void; onGone: () => void; onDropAll: () => void }) {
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

  async function save() {
    setError(undefined);
    setState("saving");
    try {
      await postJson(`/api/proposals/${suggestion.id}/save`, { drop: dropped });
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
    onSaved();
    onGone();
  }

  const drop = (index: number) => {
    if (dropped.length + 1 < suggestion.changes.length) return setDropped((list) => [...list, index]);
    popover.current?.hidePopover();
    onDropAll();
  };

  const left = suggestion.changes.map((change, index) => ({ change, index })).filter(({ index }) => !dropped.includes(index));
  return (
    <div ref={popover} id={POPOVER} popover="auto" className="coach-popover glass glass-text" role="dialog" aria-labelledby="coach-title">
      <h2 id="coach-title">{spark}Coach suggestion</h2>
      {left.length > 0 && (
        <ul className="coach-rows">
          {left.map(({ change, index }) => (
            <Row key={`${opens}-${index}`} change={change} onDrop={() => drop(index)} />
          ))}
        </ul>
      )}
      {state === "stale" && <p className="suggestion-stale" role="alert">{error}</p>}
      {error && state !== "stale" && <p className="suggestion-error" role="alert">{error}</p>}
      <div className="coach-actions">
        {state === "stale" ? (
          <button type="button" className="button" onClick={onGone}>Close</button>
        ) : (
          <button type="button" className="button primary" disabled={state === "saving"} aria-busy={state === "saving"} onClick={save}>
            {state === "saving" && <Spinner />}
            {state === "saving" ? "Saving…" : dropped.length ? `Save ${left.length}` : "Save"}
          </button>
        )}
      </div>
    </div>
  );
}
