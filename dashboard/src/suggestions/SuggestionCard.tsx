import { useRef, useState } from "react";
import { HttpError, postJson } from "../http";
import { ease, play } from "../ui/motion";
import { Sheet } from "../ui/Sheet";
import type { Suggestion } from "./types";

type Props = { suggestion: Suggestion; onSaved: () => void; onGone: () => void };
type State = "open" | "saving" | "dismissing" | "stale";

const shortDate = (utc: string) =>
  new Date(utc).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

/** One coach suggestion: what changes and why, with Save, Dismiss and a details sheet. */
export function SuggestionCard({ suggestion, onSaved, onGone }: Props) {
  const card = useRef<HTMLElement>(null);
  const [state, setState] = useState<State>("open");
  const [error, setError] = useState<string>();
  const [details, setDetails] = useState(false);

  async function collapse() {
    const element = card.current!;
    const height = `${element.offsetHeight}px`;
    await play(element, [{ opacity: 1 }, { opacity: 0 }], { duration: 200, easing: "linear" });
    await play(
      element,
      [
        { height, marginBottom: "20px", opacity: 0 },
        { height: "0px", marginBottom: "0px", opacity: 0 },
      ],
      { duration: 300, easing: ease.exit },
    );
    onGone();
  }

  async function act(action: "save" | "dismiss") {
    setDetails(false);
    setError(undefined);
    setState(action === "save" ? "saving" : "dismissing");
    try {
      await postJson(`/api/proposals/${suggestion.id}/${action}`);
    } catch (reason) {
      if (reason instanceof HttpError && reason.status === 409) {
        setError(reason.message);
        return setState("stale");
      }
      if (reason instanceof HttpError && reason.status === 404) return collapse();
      setError(reason instanceof Error ? reason.message : String(reason));
      return setState("open");
    }
    if (action === "save") onSaved();
    await collapse();
  }

  const busy = state === "saving" || state === "dismissing";
  const actions =
    state === "stale" ? (
      <div className="suggestion-actions">
        <button type="button" className="suggestion-button" onClick={collapse}>
          Close
        </button>
      </div>
    ) : (
      <div className="suggestion-actions">
        <button
          type="button"
          className="suggestion-button suggestion-save"
          disabled={busy}
          onClick={() => act("save")}
        >
          {state === "saving" ? "Saving…" : "Save"}
        </button>
        <button type="button" className="suggestion-button" disabled={busy} onClick={() => act("dismiss")}>
          {state === "dismissing" ? "Dismissing…" : "Dismiss"}
        </button>
      </div>
    );

  return (
    <section ref={card} className="card full suggestion" aria-labelledby={`suggestion-${suggestion.id}`}>
      <header className="suggestion-header">
        <div>
          <h2 id={`suggestion-${suggestion.id}`} className="card-title">
            Coach suggestion
          </h2>
          <div className="card-note">{shortDate(suggestion.created_at)}</div>
        </div>
        <button type="button" className="suggestion-details" onClick={() => setDetails(true)}>
          Details
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            <path d="m9 5 7 7-7 7" />
          </svg>
        </button>
      </header>
      <p className="suggestion-why">{suggestion.why}</p>
      <Changes changes={suggestion.changes} />
      {state === "stale" && (
        <p className="suggestion-stale" role="alert">
          {error}
        </p>
      )}
      {error && state !== "stale" && (
        <p className="suggestion-error" role="alert">
          {error}
        </p>
      )}
      {actions}
      <Sheet open={details} title="Coach suggestion" onClose={() => setDetails(false)}>
        <p className="suggestion-why">{suggestion.why}</p>
        <h3 className="suggestion-heading">Changes</h3>
        <Changes changes={suggestion.changes} />
        {suggestion.apps.length > 0 && (
          <>
            <h3 className="suggestion-heading">Also updates</h3>
            <ul className="suggestion-list">
              {suggestion.apps.map((app) => (
                <li key={app}>{app}</li>
              ))}
            </ul>
          </>
        )}
        <h3 className="suggestion-heading">Sources</h3>
        {suggestion.sources.length > 0 ? (
          <ul className="suggestion-list suggestion-sources">
            {suggestion.sources.map((source) => (
              <li key={source.url}>
                <a href={source.url} target="_blank" rel="noopener noreferrer">
                  {new URL(source.url).hostname}
                </a>
                <span className="card-note">{source.type}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="card-note">Your coach named no sources.</p>
        )}
        {actions}
      </Sheet>
    </section>
  );
}

function Changes({ changes }: { changes: string[] }) {
  return (
    <ul className="suggestion-list suggestion-changes">
      {changes.map((change) => (
        <li key={change}>{change}</li>
      ))}
    </ul>
  );
}
