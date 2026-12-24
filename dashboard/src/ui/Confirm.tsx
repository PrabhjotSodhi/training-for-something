import { Sheet } from "./Sheet";
import { Spinner } from "./Spinner";

/** Asks before an action that deletes or removes something, like an Apple alert: a question, an optional short line, then Cancel and the action. */
export function Confirm({ open, title, body, action, busy, onConfirm, onCancel }: {
  open: boolean;
  title: string;
  body?: string;
  /** The action's button label, such as "Delete meal". */
  action: string;
  /** The action's label while it runs, such as "Deleting…". It shows a spinner and locks both buttons. */
  busy?: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Sheet alert open={open} title={title} onClose={() => { if (!busy) onCancel(); }}>
      {body && <p className="card-note">{body}</p>}
      <div className="food-actions">
        <button type="button" className="button" disabled={!!busy} onClick={onCancel}>Cancel</button>
        <button type="button" className="button destructive" disabled={!!busy} aria-busy={!!busy} onClick={onConfirm}>
          {busy && <Spinner />}
          {busy ?? action}
        </button>
      </div>
    </Sheet>
  );
}
