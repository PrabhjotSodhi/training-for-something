import { type CSSProperties, type ReactNode, useEffect, useState } from "react";
import { Calendar } from "lucide-react";
import type { components } from "../api";
import { getJson } from "../http";
import { useAgain } from "../pages/useOverview";
import { CopyMessage } from "../ui/CopyMessage";
import { Empty } from "../ui/Empty";
import { Chevron } from "../ui/MonthGrid";
import { periodLabel, shift } from "../ui/Period";
import { useBack, useLost } from "../ui/Reach";
import { type Session, SessionSheet, sizeOf, states } from "./SessionSheet";
import "./week.css";

export type WeekProps = NonNullable<components["schemas"]["WeekOverviewCard"]["data"]>;

const sports: Record<string, string> = {
  run: "Run",
  ride: "Ride",
  swim: "Swim",
  strength: "Strength",
};

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });
// Minutes read as whole minutes. Kilometres keep one decimal.
const amountOf = (value: number, unit: string) => (unit === "min" ? Math.round(value).toLocaleString() : number(value));
const sportName = (sport: string) => sports[sport] ?? sport[0].toUpperCase() + sport.slice(1);

const tileClass = (session: Session, now: boolean) => `week-tile ${session.sport} ${now && session.state === "planned" ? "today" : session.state}`;

/** A done session opens its workout. Any other opens its sheet. */
function SessionTile({ session, onOpen, ...tile }: { session: Session; onOpen: () => void; className: string; style?: CSSProperties; "aria-label": string; children: ReactNode }) {
  return session.workout ? <a href={`#training/${encodeURIComponent(session.workout)}`} {...tile} />
    : <button type="button" onClick={onOpen} {...tile} />;
}

const mondayOf = (week: WeekProps) => week.days[0].date;

function weekName({ days, today }: WeekProps) {
  const holds = (day: string) => days.some(({ date }) => date === day);
  if (holds(today)) return "This week";
  if (holds(shift(today, -7))) return "Last week";
  if (holds(shift(today, 7))) return "Next week";
  return periodLabel(days[0].date, days[6].date, today);
}

/** The overview's week until an arrow picks another. The week on screen stays up while the next one loads. */
function useWeek(current: WeekProps) {
  const [picked, setPicked] = useState<{ monday: string }>();
  const [loaded, setLoaded] = useState<WeekProps>();
  const [error, setError] = useState<Error>();
  const { again, wait } = useAgain();
  const back = useBack();
  useEffect(() => {
    if (!picked) return;
    // Not aborted: the server counts dropped requests for a while, and quick taps would reach its limit.
    let live = true;
    let timer: number | undefined;
    getJson<WeekProps>(`/api/training/week?day=${picked.monday}`).then(
      (fresh) => {
        if (!live) return;
        setLoaded(fresh);
        setError(undefined);
        timer = wait([fresh]);
      },
      (reason: Error) => { if (live) setError(reason); },
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [picked, current, again, back]);
  useLost(error);
  const week = loaded ?? current;
  // A week that did not load is not where the arrows stand.
  const monday = error || !picked ? mondayOf(week) : picked.monday;
  const flip = (weeks: number) => {
    const next = shift(monday, weeks * 7);
    const home = next === mondayOf(current);
    setPicked(home ? undefined : { monday: next });
    if (home) setLoaded(undefined);
    setError(undefined);
  };
  return { week, flip, earlier: monday > current.first, later: monday < current.last, failed: picked?.monday !== mondayOf(week) ? error : undefined };
}

export function Week({ week: current }: { week: WeekProps }) {
  const { week, flip, earlier, later, failed } = useWeek(current);
  const [open, setOpen] = useState<{ date: string; index: number }>();
  const sessions = week.days.flatMap((day) => day.sessions);
  const done = sessions.filter((session) => session.state === "done").length;
  const planned = week.planned_sessions > 0;
  const count = planned ? sessions.length : done;
  const head = (
    <>
      <div className="week-head">
        <div className="card-title">{weekName(week)}</div>
        <button type="button" className="metric-arrow" aria-label="Earlier week" disabled={!earlier} onClick={() => flip(-1)}><Chevron /></button>
        <button type="button" className="metric-arrow" aria-label="Later week" disabled={!later} onClick={() => flip(1)}><Chevron next /></button>
      </div>
      {failed && <p className="error kept" role="alert">{failed.message}</p>}
    </>
  );
  if (!week.days.some((day) => day.sessions.length > 0 || day.rest)) {
    return (
      <div className="week">
        {head}
        <Empty icon={Calendar} title={week.plan_message ? "No sessions this week" : "No sessions"}>
          {week.plan_message && <CopyMessage message={week.plan_message} label="Copy message" />}
        </Empty>
      </div>
    );
  }
  return (
    <div className="week">
      {head}
      <div className="week-body">
        <div className="week-days">
          {week.days.map((day) => {
            const when = new Date(`${day.date}T00:00`);
            const weekday = when.toLocaleDateString(undefined, { weekday: "short" });
            const now = day.date === week.today;
            return (
              <div key={day.date} className={now ? "week-day now" : "week-day"}>
                <span className="week-label">{weekday} <span>{when.getDate()}</span></span>
                {day.rest && <div className="week-rest">Rest</div>}
                {day.sessions.map((session, index) => {
                  const amount = `${amountOf(session.amount, session.unit)} ${session.unit}`;
                  const time = session.minutes ? `${Math.round(session.minutes)} min` : "No time";
                  const tile = {
                    className: tileClass(session, now),
                    style: { "--tile-height": `${Math.max(46, (session.minutes ?? 0) * 1.05)}px` } as CSSProperties,
                    "aria-label": `${weekday} ${when.getDate()}, ${session.name}, ${amount}, ${time}, ${states[session.state]}`,
                    children: <>
                      <div className="week-name">{session.name}</div>
                      <div className="week-amount">{session.state === "missed" ? "Missed" : amount}</div>
                      <div className="week-hover hover" role="tooltip">
                        <b>
                          {weekday} {when.getDate()}, {session.name}
                        </b>
                        <span>
                          {states[session.state]}
                          <i>{amount}</i>
                        </span>
                        <span>
                          Time<i>{time}</i>
                        </span>
                      </div>
                    </>,
                  };
                  return <SessionTile key={index} session={session} onOpen={() => setOpen({ date: day.date, index })} {...tile} />;
                })}
              </div>
            );
          })}
        </div>
        <div className="week-totals">
          <div className="big-number">
            {done}
            {planned && <span> of {sessions.length}</span>}
          </div>
          <div className="card-note">{count === 1 ? "session" : "sessions"}</div>
          {week.totals.map((total) => (
            <div key={`${total.sport}-${total.unit}`} className={`week-total ${total.sport}`}>
              <div className="week-total-head">
                <span>
                  <i className="week-swatch" />
                  {sportName(total.sport)}
                </span>
                <span>
                  <b>{amountOf(total.done, total.unit)}</b> {total.planned > 0 && `of ${amountOf(total.planned, total.unit)} `}
                  {total.unit}
                </span>
              </div>
              {total.planned > 0 && (
                <div className="week-bar">
                  <span style={{ width: `${Math.min(100, (total.done / total.planned) * 100)}%` }} />
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
      <PhoneWeek week={week} onOpen={(date, index) => setOpen({ date, index })} />
      <SessionSheet
        open={open && week.days.find((day) => day.date === open.date)?.sessions[open.index]}
        day={open?.date ?? week.today}
        onClose={() => setOpen(undefined)}
      />
    </div>
  );
}

/** The week on a phone: every day in one strip, and the picked day's sessions under it. */
function PhoneWeek({ week, onOpen }: { week: WeekProps; onOpen: (date: string, index: number) => void }) {
  const [date, setDate] = useState<string>();
  const { days, today } = week;
  const picked = days.find((day) => day.date === (date ?? today)) ?? days.find((day) => day.sessions.length > 0) ?? days[0];
  const emptyWords = (day: WeekProps["days"][number]) => (day.rest ? "Rest" : day.date < today ? "No sessions" : "Nothing planned");
  const line = (session: Session) => (session.state === "missed" ? "Missed" : sizeOf(session).map(([, value, unit]) => `${value} ${unit}`).join(" · "));
  const spoken = (session: Session) => [session.name, line(session), session.state !== "missed" && states[session.state]].filter(Boolean).join(", ");
  return (
    <div className="week-phone">
      <div className="week-sums">
        {week.totals.map((total) => (
          <span key={`${total.sport}-${total.unit}`} className={`week-total ${total.sport}`}>
            <i className="week-swatch" role="img" aria-label={sportName(total.sport)} />
            <b>{amountOf(total.done, total.unit)}</b> {total.planned > 0 && `of ${amountOf(total.planned, total.unit)} `}
            {total.unit}
          </span>
        ))}
      </div>
      <div className="week-strip">
        {days.map((day) => {
          const when = new Date(`${day.date}T00:00`);
          const now = day.date === today;
          return (
            <button
              key={day.date}
              type="button"
              className={now ? "now" : undefined}
              aria-pressed={day === picked}
              aria-label={`${now ? "Today, " : ""}${when.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}: ${day.sessions.map(spoken).join("; ") || emptyWords(day)}`}
              onClick={() => setDate(day.date)}
            >
              {when.toLocaleDateString(undefined, { weekday: "short" })}
              <b>{when.getDate()}</b>
              {day.sessions.map((session, index) => <i key={index} className={tileClass(session, now)} />)}
            </button>
          );
        })}
      </div>
      <div className="week-picked">
        {picked.sessions.length === 0 && <p>{emptyWords(picked)}</p>}
        {picked.sessions.map((session, index) => {
          const tile = {
            className: tileClass(session, picked.date === today),
            "aria-label": spoken(session),
            children: <><b>{session.name}</b>{line(session)}</>,
          };
          return <SessionTile key={index} session={session} onOpen={() => onOpen(picked.date, index)} {...tile} />;
        })}
      </div>
    </div>
  );
}
