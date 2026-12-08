import { useCallback, useEffect, useState } from "react";
import { getJson } from "../http";
import { Toast } from "../ui/Toast";
import { SuggestionCard } from "./SuggestionCard";
import type { Suggestion } from "./types";
import "./suggestions.css";

/** Open coach suggestions under the plate. `onSaved` lets the Overview reload the changed plan. */
export function Suggestions({ onSaved }: { onSaved: () => void }) {
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [toast, setToast] = useState<string>();

  useEffect(() => {
    getJson<Suggestion[]>("/api/proposals").then(setSuggestions, () => setSuggestions([]));
  }, []);

  const leave = (id: number) => setSuggestions((open) => open.filter((item) => item.id !== id));
  const hideToast = useCallback(() => setToast(undefined), []);

  return (
    <>
      {suggestions.map((suggestion) => (
        <SuggestionCard
          key={suggestion.id}
          suggestion={suggestion}
          onSaved={() => {
            setToast("Saved");
            onSaved();
          }}
          onGone={() => leave(suggestion.id)}
        />
      ))}
      <Toast message={toast} onDone={hideToast} />
    </>
  );
}
