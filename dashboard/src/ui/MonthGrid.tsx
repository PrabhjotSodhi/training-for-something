import { useState, type ReactNode } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Icon } from "./Icon";

const LETTERS = ["M", "T", "W", "T", "F", "S", "S"];

export const Chevron = ({ next }: { next?: boolean }) => (
  <Icon of={next ? ChevronRight : ChevronLeft} size={20} />
);

const iso = (year: number, month: number, date: number) => new Date(Date.UTC(year, month, date)).toISOString().slice(0, 10);

/** A date as a short label, like 5 Dec. */
export const dayLabel = (date: string, withYear = false) =>
  new Date(`${date}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: withYear ? "numeric" : undefined });

type Day = { className?: string; pressed: boolean; onClick: () => void; below?: ReactNode };

/** A month of day buttons with arrows between months. Days before first or after today are off. */
export function MonthGrid({ first, today, start, day }: { first: string; today: string; start: string; day: (date: string) => Day }) {
  const [month, setMonth] = useState(start.slice(0, 7));
  const [year, index] = month.split("-").map(Number);
  const offset = (new Date(Date.UTC(year, index - 1, 1)).getUTCDay() + 6) % 7;
  const days = Array.from({ length: new Date(Date.UTC(year, index, 0)).getUTCDate() }, (_, n) => iso(year, index - 1, n + 1));
  const move = (by: number) => setMonth(iso(year, index - 1 + by, 1).slice(0, 7));

  return (
    <>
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
          const shown = day(date);
          return (
            <button key={date} type="button" style={n ? undefined : { gridColumnStart: offset + 1 }}
              className={`calendar-day${shown.className ? ` ${shown.className}` : ""}${date === today ? " is-today" : ""}`}
              aria-pressed={shown.pressed} aria-label={dayLabel(date)} disabled={date < first || date > today}
              onClick={shown.onClick}><span>{n + 1}</span>{shown.below}</button>
          );
        })}
      </div>
    </>
  );
}
