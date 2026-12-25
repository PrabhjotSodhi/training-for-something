/** Safari draws the phone's own switch and taps back in the hand. Elsewhere ui.css draws one from the same checkbox. */
const native = "switch" in HTMLInputElement.prototype;

export function Switch({ on, disabled, labelledBy, onToggle }: { on: boolean; disabled?: boolean; labelledBy: string; onToggle: () => void }) {
  return (
    <label className={native ? "switch" : "switch drawn"}>
      <input type="checkbox" role="switch" {...{ switch: "" }} checked={on} disabled={disabled} aria-labelledby={labelledBy} onChange={onToggle} />
    </label>
  );
}
