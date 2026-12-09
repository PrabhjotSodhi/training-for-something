import { useState } from "react";
import { dayLabel, MonthGrid } from "../ui/MonthGrid";

type Props = { first: string; today: string; start: string; end: string; onPick: (from: string, to: string) => void };

/** A month grid. The first tap sets the start, the second the end. Days without data or after today are off. */
export function RangeCalendar({ first, today, start, end, onPick }: Props) {
  const [from, setFrom] = useState(start);
  const [to, setTo] = useState<string | undefined>(end);

  function pick(date: string) {
    if (to || date < from) {
      setFrom(date);
      setTo(undefined);
    } else {
      setTo(date);
    }
  }

  return (
    <div className="calendar">
      <MonthGrid first={first} today={today} start={end} day={(date) => {
        const ends = date === from || date === to;
        const within = to !== undefined && date > from && date < to;
        const edge = to === undefined || from === to ? "" : date === from ? " is-start" : date === to ? " is-stop" : "";
        return { className: `${ends ? "is-end" : within ? "is-within" : ""}${edge}`.trim(), pressed: ends || within, onClick: () => pick(date) };
      }} />
      <div className="food-actions">
        <button type="button" className="button primary" disabled={!to} onClick={() => to && onPick(from, to)}>
          {to ? `Show ${from === to ? dayLabel(to) : `${dayLabel(from)} – ${dayLabel(to)}`}` : "Pick the last day"}
        </button>
      </div>
    </div>
  );
}
