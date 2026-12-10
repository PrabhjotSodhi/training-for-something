import { createContext, useEffect, useRef, useState } from "react";
import { RangeCalendar } from "./RangeCalendar";

const DAY = 86_400_000;
const shift = (date: string, days: number) => new Date(Date.parse(date) + days * DAY).toISOString().slice(0, 10);

/** Body and Training's periods. Today shows the latest readings; the rest show averages and totals. */
export const PRESETS = [
  { key: "today", label: "Today", days: 7 },
  { key: "7d", label: "Last 7 days", days: 7 },
  { key: "30d", label: "Last 30 days", days: 30 },
  { key: "90d", label: "Last 90 days", days: 90 },
  { key: "6m", label: "Last 6 months", days: 182 },
  { key: "12m", label: "Last 12 months", days: 364 },
] as const;

/** True inside a page showing a picked period, so a card's empty text says "in this period". */
export const InPeriod = createContext(false);

export type Period = { preset: (typeof PRESETS)[number]["key"] } | { start: string; end: string };

// One period for every page that has one, so it carries from Body to a metric and to Training.
let shared: Period = { preset: "today" };

export function usePeriod(): [Period, (next: Period) => void] {
  const [period, setPeriod] = useState(shared);
  return [period, (next) => setPeriod((shared = next))];
}

/** The days a period covers, and whether it is Today (latest readings, no averages). */
export function datesOf(period: Period, today: string) {
  if ("start" in period) return { start: period.start, end: period.end, latest: false };
  const days = PRESETS.find((preset) => preset.key === period.preset)!.days;
  return { start: shift(today, 1 - days), end: today, latest: period.preset === "today" };
}

/** "Last 30 days", or "6 Nov – 5 Dec" for picked dates, with years when they are not this year's. */
export function labelOf(period: Period, today: string) {
  if (!("start" in period)) return PRESETS.find((preset) => preset.key === period.preset)!.label;
  const { start, end } = period;
  const years = start.slice(0, 4) !== end.slice(0, 4) || end.slice(0, 4) !== today.slice(0, 4);
  const label = (date: string) =>
    new Date(`${date}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", ...(years && { year: "numeric" }) });
  return start === end ? label(end) : `${label(start)} – ${label(end)}`;
}

/** The period sheet: the presets as picker rows, then Custom dates on a month grid. */
export function PeriodChoices({ period, today, first = shift(today, -730), onPick }: {
  period: Period;
  today: string;
  /** The oldest day Custom dates can pick: two years back unless the page knows its first reading. */
  first?: string;
  onPick: (next: Period) => void;
}) {
  const [custom, setCustom] = useState("start" in period);
  const calendar = useRef<HTMLDivElement>(null);
  const dates = datesOf(period, today);
  // The presets push the calendar below a short sheet's fold, so bring it into view when it opens.
  useEffect(() => {
    if (custom) calendar.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [custom]);
  return (
    <>
      <ul className="date-rows">
        {PRESETS.map((preset) => (
          <li key={preset.key}>
            <button type="button" className="row" aria-current={"preset" in period && period.preset === preset.key ? "true" : undefined}
              onClick={() => onPick({ preset: preset.key })}>
              <span>{preset.label}</span>
            </button>
          </li>
        ))}
        <li>
          <button type="button" className="row" aria-current={"start" in period ? "true" : undefined} aria-expanded={custom}
            onClick={() => setCustom(!custom)}>
            <span>Custom dates</span>
          </button>
        </li>
      </ul>
      {custom && (
        <div ref={calendar} className="calendar">
          <RangeCalendar first={first} today={today} start={dates.start} end={dates.end} onPick={(start, end) => onPick({ start, end })} />
        </div>
      )}
    </>
  );
}
