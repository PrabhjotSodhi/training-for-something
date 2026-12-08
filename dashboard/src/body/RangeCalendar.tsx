import { useState } from "react";

const LETTERS = ["M", "T", "W", "T", "F", "S", "S"];

export const Chevron = ({ next }: { next?: boolean }) => (
  <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2"
    strokeLinecap="round" strokeLinejoin="round">
    <path d={next ? "M9 5l7 7-7 7" : "M15 5l-7 7 7 7"} />
  </svg>
);

const iso = (year: number, month: number, date: number) => new Date(Date.UTC(year, month, date)).toISOString().slice(0, 10);

type Props = { first: string; today: string; start: string; end: string; onPick: (from: string, to: string) => void };

/** A month grid. The first tap sets the start, the second the end. Days without data or after today are off. */
export function RangeCalendar({ first, today, start, end, onPick }: Props) {
  const [month, setMonth] = useState(end.slice(0, 7));
  const [from, setFrom] = useState(start);
  const [to, setTo] = useState<string | undefined>(end);
  const [year, index] = month.split("-").map(Number);
  const offset = (new Date(Date.UTC(year, index - 1, 1)).getUTCDay() + 6) % 7;
  const days = Array.from({ length: new Date(Date.UTC(year, index, 0)).getUTCDate() }, (_, n) => iso(year, index - 1, n + 1));
  const move = (by: number) => setMonth(iso(year, index - 1 + by, 1).slice(0, 7));
  const label = (date: string) => new Date(`${date}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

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
      <div className="calendar-head">
        <button type="button" className="metric-arrow" aria-label="Earlier month" disabled={month <= first.slice(0, 7)}
          onClick={() => move(-1)}><Chevron /></button>
        <b aria-live="polite">{new Date(`${month}-01T12:00`).toLocaleDateString(undefined, { month: "long", year: "numeric" })}</b>
        <button type="button" className="metric-arrow" aria-label="Later month" disabled={month >= today.slice(0, 7)}
          onClick={() => move(1)}><Chevron next /></button>
      </div>
      <div className="calendar-grid">
        {LETTERS.map((letter, n) => <span key={n} className="calendar-letter" aria-hidden="true">{letter}</span>)}
        {days.map((date, n) => {
          const ends = date === from || date === to;
          const within = to !== undefined && date > from && date < to;
          const edge = to === undefined || from === to ? "" : date === from ? " is-start" : date === to ? " is-stop" : "";
          return (
            <button key={date} type="button" style={n ? undefined : { gridColumnStart: offset + 1 }}
              className={`calendar-day${ends ? " is-end" : within ? " is-within" : ""}${edge}${date === today ? " is-today" : ""}`}
              aria-pressed={ends || within} aria-label={label(date)} disabled={date < first || date > today}
              onClick={() => pick(date)}><span>{n + 1}</span></button>
          );
        })}
      </div>
      <div className="food-actions">
        <button type="button" className="food-button food-primary" disabled={!to} onClick={() => to && onPick(from, to)}>
          {to ? `Show ${from === to ? label(to) : `${label(from)} – ${label(to)}`}` : "Pick the last day"}
        </button>
      </div>
    </div>
  );
}
