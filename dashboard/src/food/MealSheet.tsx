import { useState } from "react";
import { postJson } from "../http";
import { Sheet } from "../ui/Sheet";
import { MealEditor } from "./MealEditor";
import type { Meal, MealChange, Saved } from "./types";

type Props = {
  meal: Meal | undefined;
  onClose: () => void;
  onChanged: (message: string, date: string) => void;
};

/** A saved meal: change its rows, title or time, or delete it. */
export function MealSheet({ meal, onClose, onChanged }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [shown, setShown] = useState(meal);
  const [last, setLast] = useState(meal);
  const [opens, setOpens] = useState(0);
  // Keep the last meal on screen while the sheet slides away, and start a fresh editor on each open.
  if (meal !== last) {
    setLast(meal);
    if (meal) {
      setShown(meal);
      setOpens((count) => count + 1);
      setBusy(false);
      setError(undefined);
    }
  }

  const send = (url: string, body: MealChange | undefined, message: string) => {
    setBusy(true);
    postJson<Saved | { ok: boolean }>(url, body).then(
      (saved) => {
        onChanged(message, "date" in saved ? saved.date : shown!.eaten_at.slice(0, 10));
        onClose();
      },
      (reason: Error) => {
        setError(reason.message);
        setBusy(false);
      },
    );
  };

  return (
    <Sheet open={!!meal} title={shown?.title ?? "Meal"} onClose={onClose}>
      {shown && (
        <MealEditor
          key={`${shown.id}-${opens}`}
          base={shown.items}
          title={shown.title}
          time={shown.eaten_at.slice(0, 16)}
          photo={shown.photo === null ? undefined : `/api/uploads/${shown.photo}/file`}
          primary="Save changes"
          secondary="Delete meal"
          busy={busy}
          error={error}
          onPrimary={(change) => send(`/api/food/meals/${shown.id}`, change, "Meal saved")}
          onSecondary={() => send(`/api/food/meals/${shown.id}/delete`, undefined, "Meal deleted")}
        />
      )}
    </Sheet>
  );
}
