import type { ReactNode } from "react";
import type { Card } from "../catalogue";
import { STAGES, type SleepProps } from "../cards/Sleep";
import type { TrendProps } from "../cards/Trend";
import type { WeekProps } from "../cards/Week";
import type { Totals } from "../food/types";
import "../cards/sleep.css";
import "./tiles.css";

/** Phone Today: small tiles in place of the Week and Food cards and the plate's Today list. Names, numbers and units only. */
export function TodayTiles({ cards }: { cards: Card[] }) {
  const week = pick(cards, "week") as WeekProps | undefined;
  const sleep = pick(cards, "sleep") as SleepProps | undefined;
  const food = pick(cards, "food") as Totals | undefined;
  const trends = TREND_ORDER.flatMap((metric) => {
    const card = cards.find((card) => card.type === "trend" && card.metric === metric);
    const data = card && "data" in card ? (card.data as TrendProps | null | undefined) : undefined;
    return data?.parts[0]?.value != null ? [data] : [];
  });
  const night = sleep?.nights.filter((night) => night.hours != null).at(-1);

  return (
    <div className="today-tiles">
      {week && <SessionTile week={week} />}
      {(night || food?.kcal != null) && (
        <div className="tiles-2">
          {night && <SleepTile night={night} />}
          {food?.kcal != null && <FoodTile food={food} />}
        </div>
      )}
      {week && <WeekTile week={week} />}
      {trends.length > 0 && <div className="tiles-2">{trends.map((trend) => <TrendTile key={trend.title} trend={trend} />)}</div>}
    </div>
  );
}

const TREND_ORDER = ["resting_hr", "hrv_sdnn", "weight", "vo2_max"];

function pick(cards: Card[], type: string) {
  const card = cards.find((card) => card.type === type);
  return card && "data" in card ? card.data ?? undefined : undefined;
}

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

export function Label({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <div className="tile-label">
      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {icon}
      </svg>
      {children}
    </div>
  );
}

export const icons = {
  run: <path d="M13.5 4.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 0 0-3 0M6 21l3.5-5.5 3 2L14 21M9.5 15.5l1-5 4 1.5 3 3M10.5 10.5 7 12" />,
  lift: <path d="M6.5 7v10M3.5 9.5v5M17.5 7v10M20.5 9.5v5M6.5 12h11" />,
  moon: <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />,
  fork: <path d="M7 3v18M4.5 3v5a2.5 2.5 0 0 0 5 0V3M17 21V3c-2.2 1.2-3.5 4-3.5 8H17" />,
  heart: <path d="M12 20.5s-8-4.7-8-10.7A4.4 4.4 0 0 1 12 7a4.4 4.4 0 0 1 8 2.8c0 6-8 10.7-8 10.7Z" />,
  wave: <path d="M3 12h4l2-5 4 10 2-5h6" />,
  scale: <path d="M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM9 9.5a4 4 0 0 1 6 0L12.5 12" />,
};

const TREND_ICONS: Record<string, ReactNode> = { "Resting heart rate": icons.heart, HRV: icons.wave, Weight: icons.scale };

/** Today's first session. Not a link: its numbers are all TFS has to show. */
function SessionTile({ week }: { week: WeekProps }) {
  const session = week.days.find((day) => day.date === week.today)?.sessions[0];
  return (
    <div className="tile tile-session">
      <Label icon={session?.sport === "strength" ? icons.lift : icons.run}>Today</Label>
      <div className="tile-name">{session?.name ?? "Rest"}</div>
      {session && (
        <div className="tile-numbers">
          {session.amount > 0 && <Value value={number(session.amount)} unit={session.unit} />}
          {session.minutes != null && <Value value={String(Math.round(session.minutes))} unit="min" />}
        </div>
      )}
    </div>
  );
}

function Value({ value, unit }: { value: string; unit?: string | null }) {
  return (
    <div className="tile-value">
      {value}
      {unit && <span> {unit}</span>}
    </div>
  );
}

function SleepTile({ night }: { night: SleepProps["nights"][number] }) {
  const total = Math.round((night.hours ?? 0) * 60);
  const [h, m] = [Math.floor(total / 60), total % 60];
  return (
    <a className="tile sleep" href="#body">
      <Label icon={icons.moon}>Sleep</Label>
      <div className="tile-value">
        {h}<span> h </span>{m > 0 && <>{m}<span> min</span></>}
      </div>
      <div className="tile-stages" aria-hidden="true">
        {STAGES.filter((name) => night.stages[name]).map((name) => (
          <i key={name} className={`part-${name}`} style={{ flexGrow: night.stages[name] }} />
        ))}
      </div>
    </a>
  );
}

const MACROS = [
  ["protein_g", "P"],
  ["carbs_g", "C"],
  ["fat_g", "F"],
] as const;

function FoodTile({ food }: { food: Totals }) {
  const most = Math.max(...MACROS.map(([key]) => food[key] ?? 0), 1);
  return (
    <a className="tile" href="#food">
      <Label icon={icons.fork}>Food</Label>
      <Value value={number(food.kcal ?? 0)} unit="kcal" />
      <div className="tile-macros">
        {MACROS.map(([key, letter]) => (
          <div key={key}>
            <span>{letter}</span>
            <b><i className={`macro-bar macro-${key}`} style={{ width: `${((food[key] ?? 0) / most) * 100}%` }} /></b>
            <span>{Math.round(food[key] ?? 0)} g</span>
          </div>
        ))}
      </div>
    </a>
  );
}

function WeekTile({ week }: { week: WeekProps }) {
  const sessions = week.days.flatMap((day) => day.sessions);
  const done = sessions.filter((session) => session.state === "done").length;
  return (
    <div className="tile">
      <div className="tile-head">
        <div className="tile-label">{week.next_week ? "Next week" : "This week"}</div>
        <div className="tile-count">{week.planned_sessions > 0 ? `${done} of ${sessions.length}` : done}</div>
      </div>
      <div className="tile-week">
        {week.days.map((day) => {
          const now = day.date === week.today;
          return (
            <div key={day.date} className={now ? "now" : undefined}>
              {new Date(`${day.date}T12:00`).toLocaleDateString(undefined, { weekday: "short" })}
              <span className="tile-week-bars">
                {day.sessions.slice(0, 2).map((session, index) => (
                  <i key={index} className={`week-tile ${session.sport} ${now && session.state === "planned" ? "today" : session.state}`} />
                ))}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function TrendTile({ trend }: { trend: TrendProps }) {
  const part = trend.parts[0];
  const values = part.points.flatMap((point) => (point.value == null ? [] : [point.value]));
  return (
    <a className="tile" href="#body">
      <Label icon={TREND_ICONS[trend.title] ?? icons.wave}>{trend.title}</Label>
      <Value value={number(part.value ?? 0)} unit={trend.unit} />
      <Spark values={values} />
    </a>
  );
}

/** A plain line of the last values, over the normal band when there is one. */
export function Spark({ values, band }: { values: number[]; band?: { low: number; high: number } | null }) {
  if (values.length < 2) return null;
  const all = band ? [...values, band.low, band.high] : values;
  const [low, high] = [Math.min(...all), Math.max(...all)];
  const y = (value: number) => 22 - ((value - low) / (high - low || 1)) * 18;
  const x = (index: number) => 2 + (index / (values.length - 1)) * 96;
  const points = values.map((value, index) => `${x(index).toFixed(1)},${y(value).toFixed(1)}`).join(" ");
  return (
    <svg className="tile-spark" viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden="true">
      {band && <rect x="0" y={y(band.high)} width="100" height={y(band.low) - y(band.high)} rx="2" fill="var(--band)" />}
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.8" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}
