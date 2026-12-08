import { useCallback, useEffect, useState } from "react";
import { getJson } from "../http";
import { Toast } from "../ui/Toast";
import { SuggestionSheet } from "./SuggestionSheet";
import type { Suggestion } from "./types";
import "./suggestions.css";

/** A floating button in the bottom left while a coach suggestion is open. `onSaved` lets the Overview reload. */
export function Suggestions({ onSaved }: { onSaved: () => void }) {
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [open, setOpen] = useState(false);
  const [toast, setToast] = useState<string>();

  useEffect(() => {
    getJson<Suggestion[]>("/api/proposals").then(setSuggestions, () => setSuggestions([]));
  }, []);

  const hideToast = useCallback(() => setToast(undefined), []);
  const [first] = suggestions;

  return (
    <>
      {first && (
        <button type="button" className="suggestion-float" onClick={() => setOpen(true)}>
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 2.5 14.6 8.9 21.5 9.4 16.3 13.9 17.9 20.6 12 17 6.1 20.6 7.7 13.9 2.5 9.4 9.4 8.9Z" />
          </svg>
          {suggestions.length > 1 ? `${suggestions.length} coach suggestions` : "Coach suggestion"}
        </button>
      )}
      {first && (
        <SuggestionSheet
          key={first.id}
          suggestion={first}
          open={open}
          onClose={() => setOpen(false)}
          onSaved={() => {
            setToast("Saved");
            onSaved();
          }}
          onGone={() => {
            setOpen(false);
            setSuggestions((left) => left.filter((item) => item.id !== first.id));
          }}
        />
      )}
      <Toast message={toast} onDone={hideToast} />
    </>
  );
}
