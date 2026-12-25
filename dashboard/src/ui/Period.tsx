import { CalendarDays } from "lucide-react";
import { createContext, useLayoutEffect, useState, type ReactNode } from "react";
import { useGlide } from "./glide";
import { Chevron, MonthGrid } from "./MonthGrid";
import { RangeCalendar } from "./RangeCalendar";
import { Sheet } from "./Sheet";
import { Spinner } from "./Spinner";

const DAY = 86_400_000;
export const shift = (date: string, days: number) => new Date(Date.parse(date) + days * DAY).toISOString().slice(0, 10);
const span = (start: string, end: string) => Math.round((Date.parse(end) - Date.parse(start)) / DAY) + 1;

export const RANGES = ["1M", "3M", "6M", "1Y"] as const;
export type Range = (typeof RANGES)[number];
export const RANGE_NAMES: Record<Range, string> = { "1M": "Month", "3M": "3 months", "6M": "6 months", "1Y": "Year" };
const RANGE_DAYS: Record<Range, number> = { "1M": 30, "3M": 91, "6M": 182, "1Y": 364 };

/** "year" when a span of days is a quick pick's length, else "40 days". */
export function spanName(days: number) {
  const range = RANGES.find((name) => RANGE_DAYS[name] === days);
  return range ? RANGE_NAMES[range].toLowerCase() : `${days} days`;
}

/** Today's latest readings, a range ending on a day (today when missing), or picked dates. */
export type Period = { latest: true } | { range: Range; end?: string } | { start: string; end: string };

/** True inside a page showing a picked period, so a card's empty text says "in this period". */
export const InPeriod = createContext(false);

// One period for every page that has one, so it carries from Body to a metric and to Training.
let shared: Period = { latest: true };

export function usePeriod(): [Period, (next: Period) => void] {
  const [period, setPeriod] = useState(shared);
  // A kept page may come back after another one changed the period.
  useLayoutEffect(() => setPeriod(shared), []);
  return [period, (next) => setPeriod((shared = next))];
}

/** The days a period covers. Today covers the last 7 days and shows readings, not averages. */
export function datesOf(period: Period, today: string) {
  if ("latest" in period) return { start: shift(today, -6), end: today, latest: true };
  if ("start" in period) return { start: period.start, end: period.end, latest: false };
  const end = period.end && period.end < today ? period.end : today;
  return { start: shift(end, 1 - RANGE_DAYS[period.range]), end, latest: false };
}

/** "6 Nov – 5 Dec", with years when the range crosses a year or is not this year. */
export function periodLabel(start: string, end: string, today: string) {
  const years = start.slice(0, 4) !== end.slice(0, 4) || end.slice(0, 4) !== today.slice(0, 4);
  const day = (date: string) =>
    new Date(`${date}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", ...(years && { year: "numeric" }) });
  return start === end ? day(end) : `${day(start)} – ${day(end)}`;
}

/** Today, Yesterday, or a short date like Thu 3 Dec. */
export function dayName(date: string, today: string): string {
  // Rounded, so a daylight saving day of 23 or 25 hours still counts as one.
  const days = Math.round((Date.parse(`${today}T00:00`) - Date.parse(`${date}T00:00`)) / DAY);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return new Date(`${date}T00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

/** The one date control: the dates written out on a button between Earlier and Later. The button opens the date sheet. */
function DateButton({ text, busy, earlier, later, onEarlier, onLater, onOpen }: {
  text: string;
  busy?: boolean;
  earlier: boolean;
  later: boolean;
  onEarlier: () => void;
  onLater: () => void;
  onOpen: () => void;
}) {
  return (
    <div className="metric-step">
      <button type="button" className="metric-arrow" aria-label="Earlier" disabled={!earlier} onClick={onEarlier}><Chevron /></button>
      <button type="button" className="button" aria-busy={busy} onClick={onOpen}>{busy ? <Spinner /> : <CalendarDays size={18} aria-hidden />}{text}</button>
      <button type="button" className="metric-arrow" aria-label="Later" disabled={!later} onClick={onLater}><Chevron next /></button>
    </div>
  );
}

/** The date sheet's quick picks, above its calendar. */
function QuickPicks({ picks, pressed, onPick }: { picks: { name: string; label?: string }[]; pressed: number; onPick: (index: number) => void }) {
  const group = useGlide<HTMLDivElement>(pressed);
  return (
    <div ref={group} className="metric-ranges" role="group" aria-label="Quick picks">
      <span className="glider" />
      {picks.map((pick, index) => (
        <button key={pick.name} data-glide type="button" aria-pressed={index === pressed} aria-label={pick.label} onClick={() => onPick(index)}>{pick.name}</button>
      ))}
    </div>
  );
}

/** Dates for Training, Body and a metric: quick picks for today and the ranges, or any dates on the calendar. Arrows move by the period's own length. */
export function PeriodSwitch({ period, today, busy, first = shift(today, -730), offerToday = true, daily = false, onPick }: {
  period: Period;
  today: string;
  busy?: boolean;
  /** The oldest day with data. Earlier stops there. */
  first?: string;
  /** False on a chart, which has no today view. */
  offerToday?: boolean;
  /** True where Today shows one day, so the arrows step a day from it. */
  daily?: boolean;
  onPick: (next: Period) => void;
}) {
  const [picking, setPicking] = useState(false);
  const { start, end, latest } = datesOf(period, today);
  const length = span(start, end);
  const from = daily && latest ? today : start;
  const size = daily && latest ? 1 : length;
  const picks: { name: string; label?: string; period: Period }[] = [
    ...(offerToday ? [{ name: "Today", period: { latest: true } as const }] : []),
    ...RANGES.map((range) => ({ name: range, label: RANGE_NAMES[range], period: { range } })),
  ];
  // A range stepped back from today is no longer the quick pick, so nothing lights.
  const pressed = picks.findIndex(({ period: pick }) =>
    "latest" in pick ? latest : "range" in pick && "range" in period && pick.range === period.range && end === today);

  function step(forward: boolean) {
    const moved = forward ? shift(end, size) : shift(from, -1);
    const last = moved > today ? today : moved;
    if ("range" in period) onPick({ range: period.range, end: last });
    // Today covers 7 days, or one where daily, so stepping back there shows readings again.
    else if (last === today && size === (daily ? 1 : 7)) onPick({ latest: true });
    else onPick({ start: shift(last, 1 - size), end: last });
  }

  return (
    <>
      <DateButton busy={busy} text={latest ? "Today" : periodLabel(start, end, today)} earlier={from > first} later={end < today}
        onEarlier={() => step(false)} onLater={() => step(true)} onOpen={() => setPicking(true)} />
      <Sheet open={picking} title="Dates" onClose={() => setPicking(false)}>
        <QuickPicks picks={picks} pressed={pressed} onPick={(index) => { onPick(picks[index].period); setPicking(false); }} />
        <RangeCalendar key={start + end} first={first} today={today} start={start} end={end}
          onPick={(from, to) => { onPick({ start: from, end: to }); setPicking(false); }} />
      </Sheet>
    </>
  );
}

/** Dates for Food, one day at a time, picked on the calendar. */
export function DayPicker({ date, today, first = shift(today, -730), onPick, below }: {
  date: string;
  today: string;
  /** The oldest day with data. Earlier stops there. */
  first?: string;
  onPick: (date: string) => void;
  /** A small value under each day in the calendar. */
  below?: (date: string) => ReactNode;
}) {
  const [picking, setPicking] = useState(false);
  const pick = (day: string) => {
    onPick(day);
    setPicking(false);
  };
  return (
    <>
      <DateButton text={dayName(date, today)} earlier={date > first} later={date < today}
        onEarlier={() => onPick(shift(date, -1))} onLater={() => onPick(shift(date, 1))} onOpen={() => setPicking(true)} />
      <Sheet open={picking} title="Pick a day" onClose={() => setPicking(false)}>
        <div className="calendar">
          <MonthGrid key={date} first={first} today={today} start={date} day={(each) => ({
            className: each === date ? "is-end" : undefined,
            pressed: each === date,
            onClick: () => pick(each),
            below: below?.(each),
          })} />
        </div>
      </Sheet>
    </>
  );
}
