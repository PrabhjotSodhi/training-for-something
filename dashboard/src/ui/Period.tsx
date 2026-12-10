import { createContext, useState } from "react";
import { useGlide } from "./glide";
import { Chevron } from "./MonthGrid";
import { RangeCalendar } from "./RangeCalendar";
import { Sheet } from "./Sheet";

const DAY = 86_400_000;
const shift = (date: string, days: number) => new Date(Date.parse(date) + days * DAY).toISOString().slice(0, 10);
const span = (start: string, end: string) => Math.round((Date.parse(end) - Date.parse(start)) / DAY) + 1;

export const RANGES = ["W", "M", "6M", "Y"] as const;
export type Range = (typeof RANGES)[number];
export const RANGE_NAMES: Record<Range, string> = { W: "Week", M: "Month", "6M": "6 months", Y: "Year" };
const RANGE_DAYS: Record<Range, number> = { W: 7, M: 30, "6M": 182, Y: 364 };

/** Latest readings, a range ending on a day (today when missing), or picked dates. */
export type Period = { latest: true } | { range: Range; end?: string } | { start: string; end: string };

/** True inside a page showing a picked period, so a card's empty text says "in this period". */
export const InPeriod = createContext(false);

// One period for every page that has one, so it carries from Body to a metric and to Training.
let shared: Period = { latest: true };

export function usePeriod(): [Period, (next: Period) => void] {
  const [period, setPeriod] = useState(shared);
  return [period, (next) => setPeriod((shared = next))];
}

/** The days a period covers. Latest covers the last 7 days and shows readings, not averages. */
export function datesOf(period: Period, today: string) {
  if ("latest" in period) return { start: shift(today, -6), end: today, latest: true };
  if ("start" in period) return { start: period.start, end: period.end, latest: false };
  const end = period.end && period.end < today ? period.end : today;
  return { start: shift(end, 1 - RANGE_DAYS[period.range]), end, latest: false };
}

/** "6 Nov – 5 Dec", with years when the range crosses a year or is not this year. */
function label(start: string, end: string, today: string) {
  const years = start.slice(0, 4) !== end.slice(0, 4) || end.slice(0, 4) !== today.slice(0, 4);
  const day = (date: string) =>
    new Date(`${date}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", ...(years && { year: "numeric" }) });
  return start === end ? day(end) : `${day(start)} – ${day(end)}`;
}

/** The dates between Earlier and Later arrows. Tapping the dates opens their calendar. Food steps days with it. */
export function DateStep({ text, earlier, later, onEarlier, onLater, onOpen }: {
  text: string;
  earlier: boolean;
  later: boolean;
  onEarlier: () => void;
  onLater: () => void;
  onOpen: () => void;
}) {
  return (
    <div className="metric-step">
      <button type="button" className="metric-arrow" aria-label="Earlier" disabled={!earlier} onClick={onEarlier}><Chevron /></button>
      <button type="button" className="metric-dates" onClick={onOpen}>{text}</button>
      <button type="button" className="metric-arrow" aria-label="Later" disabled={!later} onClick={onLater}><Chevron next /></button>
    </div>
  );
}

/** The period control: W, M, 6M and Y, then the dates. Arrows move by the period's own length, never past today. */
export function PeriodSwitch({ period, today, first = shift(today, -730), onPick }: {
  period: Period;
  today: string;
  /** The oldest day with data. Earlier stops there. */
  first?: string;
  onPick: (next: Period) => void;
}) {
  const [picking, setPicking] = useState(false);
  const ranges = useGlide<HTMLDivElement>("range" in period ? RANGES.indexOf(period.range) : -1);
  const { start, end, latest } = datesOf(period, today);
  const length = span(start, end);

  function step(forward: boolean) {
    const moved = forward ? shift(end, length) : shift(start, -1);
    const last = moved > today ? today : moved;
    onPick("start" in period ? { start: shift(last, 1 - length), end: last } : { range: "range" in period ? period.range : "W", end: last });
  }

  return (
    <div className="metric-controls">
      <div ref={ranges} className="metric-ranges" role="group" aria-label="Range">
        <span className="glider" />
        {RANGES.map((choice) => (
          <button key={choice} data-glide type="button" aria-pressed={"range" in period && choice === period.range} aria-label={RANGE_NAMES[choice]}
            onClick={() => onPick({ range: choice, end: "latest" in period ? undefined : end })}>{choice}</button>
        ))}
      </div>
      <DateStep text={latest ? "Today" : label(start, end, today)} earlier={start > first} later={end < today}
        onEarlier={() => step(false)} onLater={() => step(true)} onOpen={() => setPicking(true)} />
      <Sheet open={picking} title="Custom dates" onClose={() => setPicking(false)}>
        <RangeCalendar key={start + end} first={first} today={today} start={start} end={end}
          onPick={(from, to) => { onPick({ start: from, end: to }); setPicking(false); }} />
      </Sheet>
    </div>
  );
}
