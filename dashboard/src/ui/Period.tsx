import { CalendarDays } from "lucide-react";
import { createContext, useState } from "react";
import "../cards/trend.css";
import { DateControl } from "./DateControl";
import { useGlide } from "./glide";
import { RangeCalendar } from "./RangeCalendar";

const DAY = 86_400_000;
const shift = (date: string, days: number) => new Date(Date.parse(date) + days * DAY).toISOString().slice(0, 10);

/** Body and Training's periods. Today shows the latest readings; the rest show averages and totals. YTD starts on 1 January. */
export const PRESETS = [
  { key: "today", label: "Today", name: "Today", days: 7 },
  { key: "1m", label: "1M", name: "Last month", days: 30 },
  { key: "3m", label: "3M", name: "Last 3 months", days: 91 },
  { key: "6m", label: "6M", name: "Last 6 months", days: 182 },
  { key: "1y", label: "1Y", name: "Last year", days: 364 },
  { key: "ytd", label: "YTD", name: "Year to date", days: 0 },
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
  const start = period.preset === "ytd" ? `${today.slice(0, 4)}-01-01` : shift(today, 1 - days);
  return { start, end: today, latest: period.preset === "today" };
}

/** "6 Nov – 5 Dec" for picked dates, with years when they are not this year's. */
function rangeLabel({ start, end }: { start: string; end: string }, today: string) {
  const years = start.slice(0, 4) !== end.slice(0, 4) || end.slice(0, 4) !== today.slice(0, 4);
  const label = (date: string) =>
    new Date(`${date}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", ...(years && { year: "numeric" }) });
  return start === end ? label(end) : `${label(start)} – ${label(end)}`;
}

/** The period switch: preset chips with a sliding highlight, then a calendar button for Custom dates that shows the picked range. */
export function PeriodSwitch({ period, today, first = shift(today, -730), onPick }: {
  period: Period;
  today: string;
  /** The oldest day Custom dates can pick: two years back unless the page knows its first reading. */
  first?: string;
  onPick: (next: Period) => void;
}) {
  const custom = "start" in period;
  const chips = useGlide<HTMLDivElement>(custom ? -1 : PRESETS.findIndex((preset) => preset.key === period.preset));
  const dates = datesOf(period, today);
  return (
    <div className="period-switch">
      <div ref={chips} className="trend-chips" role="tablist" aria-label="Period">
        <span className="glider" />
        {PRESETS.map((preset) => (
          <button key={preset.key} data-glide type="button" role="tab" className="trend-chip" aria-label={preset.name}
            aria-selected={!custom && period.preset === preset.key} onClick={() => onPick({ preset: preset.key })}>
            {preset.label}
          </button>
        ))}
      </div>
      <DateControl icon={CalendarDays} name="Custom dates" label={custom ? rangeLabel(period, today) : ""} title="Custom dates">
        {(close) => (
          <div className="calendar">
            <RangeCalendar key={dates.start + dates.end} first={first} today={today} start={dates.start} end={dates.end} onPick={(start, end) => { onPick({ start, end }); close(); }} />
          </div>
        )}
      </DateControl>
    </div>
  );
}
