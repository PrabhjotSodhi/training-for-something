import { CalendarDays, ChevronRight } from "lucide-react";
import { useState, useSyncExternalStore } from "react";
import type { components } from "../api";
import { TileStats } from "../today/Exercises";
import { CopyMessage } from "../ui/CopyMessage";
import { Empty } from "../ui/Empty";
import { Icon } from "../ui/Icon";
import { SessionDetail, SessionLink, SessionSheet, sizeOf, STATES } from "./SessionSheet";
import "./week.css";

export type WeekProps = NonNullable<components["schemas"]["WeekOverviewCard"]["data"]>;

const sports: Record<string, string> = {
  run: "Run",
  ride: "Ride",
  swim: "Swim",
  strength: "Strength",
};

// Minutes read as whole minutes. Kilometres keep one decimal.
const amountOf = (value: number, unit: string) => value.toLocaleString(undefined, { maximumFractionDigits: unit === "min" ? 0 : 1 });
const sportName = (sport: string) => sports[sport] ?? sport[0].toUpperCase() + sport.slice(1);

/** Wide enough for the picked session to sit beside the list. Narrower screens open it in a sheet. */
const wide = matchMedia("(min-width: 1100px)");
const useWide = () => useSyncExternalStore((change) => {
  wide.addEventListener("change", change);
  return () => wide.removeEventListener("change", change);
}, () => wide.matches);

/** The week as a list to read, one row per session. A session opens what to do, or the workout that did it. */
export function Week({ week }: { week: WeekProps }) {
  const beside = useWide();
  const [picked, setPicked] = useState<string>();
  const sessions = week.days.flatMap((day) => day.sessions.map((session, index) => ({ key: `${day.date} ${index}`, date: day.date, session })));
  const done = sessions.filter(({ session }) => session.state === "done").length;
  const chosen = sessions.find(({ key }) => key === picked);
  const next = sessions.find(({ date, session }) => date >= week.today && session.state === "planned");
  const shown = beside ? chosen ?? next : undefined;
  const stats: [string, string, string?][] = [
    ["Sessions", String(done), week.planned_sessions > 0 ? `of ${sessions.length}` : undefined],
    ...week.totals.map((total): [string, string, string] => [
      sportName(total.sport),
      amountOf(total.done, total.unit),
      total.planned > 0 ? `of ${amountOf(total.planned, total.unit)} ${total.unit}` : total.unit,
    ]),
  ];
  return (
    <div className="week">
      <div className="card-title">{week.next_week ? "Next week" : "This week"}</div>
      {sessions.length > 0 && (
        <div className={shown ? "week-split" : undefined}>
          <div>
            <TileStats stats={stats} />
            <ul className="week-days">
              {week.days.filter((day) => day.sessions.length || !week.plan_message).map((day) => {
                const when = new Date(`${day.date}T00:00`);
                return (
                  <li key={day.date} className="week-day" aria-current={day.date === week.today ? "date" : undefined}>
                    <div className="week-date"><b>{when.toLocaleDateString(undefined, { weekday: "short" })}</b> {when.getDate()}</div>
                    {day.sessions.length === 0 && <div className="week-rest">Rest</div>}
                    <div>
                      {sessions.filter(({ date }) => date === day.date).map(({ key, session }) => (
                        <SessionLink key={key} session={session} className="row" current={shown?.key === key} onOpen={() => setPicked(key)}>
                          <span className="row-text">
                            <span>{session.name}</span>
                            <span>{sizeOf(session).map(([, value, unit]) => `${value} ${unit}`).join(" · ")}</span>
                          </span>
                          <span className={`week-state ${session.state}`}><Icon of={STATES[session.state].icon} />{STATES[session.state].word}</span>
                          <Icon of={ChevronRight} />
                        </SessionLink>
                      ))}
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
          {shown && (
            <section className="week-detail" aria-label={shown.session.name}>
              <h2 className="card-title">{shown.session.name}</h2>
              <SessionDetail key={shown.key} session={shown.session} day={shown.date} />
            </section>
          )}
        </div>
      )}
      {(!sessions.length || week.plan_message) && (
        <Empty
          icon={CalendarDays}
          title={sessions.length ? "Nothing planned this week" : "No sessions this week"}
          line={week.plan_message ? "Ask your coach to build your plan." : "Your plan has nothing for this week. Ask your coach if you want to add a session."}
        >
          {week.plan_message && <CopyMessage message={week.plan_message} label="Copy message" />}
        </Empty>
      )}
      <SessionSheet open={beside ? undefined : chosen?.session} day={chosen?.date ?? week.today} onClose={() => setPicked(undefined)} />
    </div>
  );
}
