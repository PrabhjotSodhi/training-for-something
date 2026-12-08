import { useState } from "react";
import { HttpError, postJson } from "../http";
import { Sheet } from "../ui/Sheet";
import { ChangeRows } from "./ChangeRows";
import type { Suggestion } from "./types";

type Props = {
  suggestion: Suggestion;
  open: boolean;
  title?: string;
  onClose: () => void;
  onSaved: () => void;
  onGone: () => void;
};
type State = "open" | "saving" | "dismissing" | "stale";

/** One coach suggestion in a sheet: why, what changes, sources, with Save and Dismiss. */
export function SuggestionSheet({ suggestion, open, title = "Coach suggestion", onClose, onSaved, onGone }: Props) {
  const [state, setState] = useState<State>("open");
  const [error, setError] = useState<string>();

  async function act(action: "save" | "dismiss") {
    setError(undefined);
    setState(action === "save" ? "saving" : "dismissing");
    try {
      await postJson(`/api/proposals/${suggestion.id}/${action}`);
    } catch (reason) {
      if (reason instanceof HttpError && reason.status === 409) {
        setError(reason.message);
        return setState("stale");
      }
      if (reason instanceof HttpError && reason.status === 404) return onGone();
      setError(reason instanceof Error ? reason.message : String(reason));
      return setState("open");
    }
    onClose();
    if (action === "save") onSaved();
    onGone();
  }

  const busy = state === "saving" || state === "dismissing";
  return (
    <Sheet open={open} title={title} onClose={onClose}>
      <p className="suggestion-why">{suggestion.why}</p>
      <h3 className="suggestion-heading">Changes</h3>
      <ChangeRows changes={suggestion.changes} />
      {suggestion.apps.length > 0 && (
        <>
          <h3 className="suggestion-heading">Also updates</h3>
          <ul className="suggestion-list">
            {suggestion.apps.map((app) => <li key={app}>{app}</li>)}
          </ul>
        </>
      )}
      <h3 className="suggestion-heading">Sources</h3>
      {suggestion.sources.length > 0 ? (
        <ul className="suggestion-list suggestion-sources">
          {suggestion.sources.map((source) => (
            <li key={source.url}>
              <a href={source.url} target="_blank" rel="noopener noreferrer">{new URL(source.url).hostname}</a>
              <span className="card-note">{source.type}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="card-note">Your coach named no sources.</p>
      )}
      {state === "stale" && (
        <p className="suggestion-stale" role="alert">{error}</p>
      )}
      {error && state !== "stale" && <p className="suggestion-error" role="alert">{error}</p>}
      <div className="suggestion-actions">
        {state === "stale" ? (
          <button type="button" className="suggestion-button" onClick={onGone}>Close</button>
        ) : (
          <>
            <button type="button" className="suggestion-button suggestion-save" disabled={busy} onClick={() => act("save")}>
              {state === "saving" ? "Saving…" : "Save"}
            </button>
            <button type="button" className="suggestion-button" disabled={busy} onClick={() => act("dismiss")}>
              {state === "dismissing" ? "Dismissing…" : "Dismiss"}
            </button>
          </>
        )}
      </div>
    </Sheet>
  );
}
