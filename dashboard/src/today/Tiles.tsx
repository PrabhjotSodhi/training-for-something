import { type ReactNode, useState } from "react";
import type { Card } from "../catalogue";
import { STAGES, type SleepProps } from "../cards/Sleep";
import type { TrendProps } from "../cards/Trend";
import { NoPlan, NoSessions } from "../cards/NoSessions";
import { SessionSheet } from "../cards/SessionSheet";
import type { WeekProps } from "../cards/Week";
import type { Totals } from "../food/types";
import "../cards/sleep.css";
import "./tiles.css";
import { Activity, Dumbbell, Heart, Moon, PersonRunning, Scale, Utensils, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";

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
        <div className="grid tiles-2">
          {night && <SleepTile night={night} />}
          {food?.kcal != null && <FoodTile food={food} />}
        </div>
      )}
      {week && <WeekTile week={week} />}
      {trends.length > 0 && <div className="grid tiles-2">{trends.map((trend) => <TrendTile key={trend.title} trend={trend} />)}</div>}
    </div>
  );
}

const TREND_ORDER = ["resting_hr", "hrv_sdnn", "weight", "vo2_max"];

function pick(cards: Card[], type: string) {
  const card = cards.find((card) => card.type === type);
  return card && "data" in card ? card.data ?? undefined : undefined;
}

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

export function Label({ icon, children }: { icon: LucideIcon; children: ReactNode }) {
  return (
    <div className="tile-label">
      <Icon of={icon} />
      {children}
    </div>
  );
}

export const icons = { run: PersonRunning, lift: Dumbbell, moon: Moon, fork: Utensils, heart: Heart, wave: Activity, scale: Scale };

const TREND_ICONS: Record<string, LucideIcon> = { "Resting heart rate": icons.heart, HRV: icons.wave, Weight: icons.scale };

/** Today's first session. A session an app takes opens its sheet, others only show their numbers. */
function SessionTile({ week }: { week: WeekProps }) {
  const [open, setOpen] = useState(false);
  const session = week.days.find((day) => day.date === week.today)?.sessions[0];
  if (!session && week.plan_message) return null;
  const sendable = session?.state === "planned" && !!session.sends?.length;
  const Tile = sendable ? "button" : "div";
  const today = new Date(`${week.today}T12:00`);
  return (
    <>
    <Tile className="tile tile-session" type={sendable ? "button" : undefined} onClick={sendable ? () => setOpen(true) : undefined}>
      <Label icon={session?.sport === "strength" ? icons.lift : icons.run}>Today</Label>
      <div className="tile-name">{session?.name ?? "Rest"}</div>
      {session?.exercises?.length ? <Exercises exercises={session.exercises} /> : session && (
        <div className="tile-numbers">
          {session.amount > 0 && <Value value={number(session.amount)} unit={session.unit} />}
          {session.minutes != null && session.unit !== "min" && <Value value={String(Math.round(session.minutes))} unit="min" />}
        </div>
      )}
    </Tile>
    {sendable && (
      <SessionSheet
        open={open ? session : undefined}
        day={`${today.toLocaleDateString(undefined, { weekday: "short" })} ${today.getDate()}`}
        onClose={() => setOpen(false)}
      />
    )}
    </>
  );
}

type WorkingSet = { reps: number | null; weight_kg: number | null; rpe: number | null };
type Exercise = NonNullable<WeekProps["days"][number]["sessions"][number]["exercises"]>[number] & { entries?: WorkingSet[] };

/** Show the total when a single rep count and weight cannot describe every set. */
function sets({ sets, reps, weight_kg, volume_kg }: Exercise) {
  const size = reps == null ? (sets === 1 ? "1 set" : `${sets} sets`) : `${sets} × ${reps}`;
  const label = weight_kg == null ? size : `${size} at ${number(weight_kg)} kg`;
  return (reps == null || weight_kg == null) && volume_kg > 0 ? `${label} · ${number(volume_kg)} kg total` : label;
}

function SetRows({ exercise }: { exercise: Exercise }) {
  const { entries } = exercise;
  const effort = entries?.some((entry) => entry.rpe != null);
  const varied = entries?.some((entry) => entry.reps !== entries[0].reps || entry.weight_kg !== entries[0].weight_kg);
  if (!entries?.length || (!varied && !effort)) {
    return <span>{sets(exercise)}</span>;
  }
  const reps = entries.some((entry) => entry.reps != null);
  const weight = entries.some((entry) => entry.weight_kg != null);
  return (
    <table className="exercise-sets" aria-label={exercise.name}>
      {varied && exercise.volume_kg > 0 && <caption>{number(exercise.volume_kg)} kg total</caption>}
      <thead>
        <tr>
          <th>Set</th>
          {reps && <th>Reps</th>}
          {weight && <th>kg</th>}
          {effort && <th>Effort / 10</th>}
        </tr>
      </thead>
      <tbody>
        {entries.map((entry, index) => (
          <tr key={index}>
            <td>{index + 1}</td>
            {reps && <td>{entry.reps ?? "—"}</td>}
            {weight && <td>{entry.weight_kg == null ? "—" : number(entry.weight_kg)}</td>}
            {effort && <td>{entry.rpe == null ? "—" : number(entry.rpe)}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Feed style: totals first, then the first `shown` exercises. */
export function Exercises({ exercises, shown = 4 }: { exercises: Exercise[]; shown?: number }) {
  const volume = exercises.reduce((sum, e) => sum + (e.volume_kg ?? 0), 0);
  const stats: [string, string, string?][] = [["Exercises", String(exercises.length)], ["Sets", String(exercises.reduce((sum, e) => sum + e.sets, 0))]];
  if (volume > 0) stats.push(["Volume", number(volume), "kg"]);
  return (
    <>
      <TileStats stats={stats} />
      <ul className="rows">
        {exercises.slice(0, shown).map((exercise, index) => (
          <li key={`${index}-${exercise.name}`} className="row">
            <div className="row-text"><span>{exercise.name}</span><SetRows exercise={exercise} /></div>
          </li>
        ))}
      </ul>
      {exercises.length > shown && <div className="tile-more">{exercises.length - shown} more</div>}
    </>
  );
}

export function TileStats({ stats }: { stats: [string, string, string?][] }) {
  return (
    <dl className="tile-stats">
      {stats.map(([name, value, unit]) => (
        <div key={name}><dt>{name}</dt><dd>{value}{unit && <span> {unit}</span>}</dd></div>
      ))}
    </dl>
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
        <div className="tile-count">{week.planned_sessions > 0 ? `${done} of ${sessions.length}` : sessions.length > 0 && done}</div>
      </div>
      {!sessions.length ? <NoSessions week={week} /> : <div className="tile-week">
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
      </div>}
      {sessions.length > 0 && week.plan_message && <NoPlan message={week.plan_message} />}
    </div>
  );
}

export function TileReading({ icon, name, value, unit }: { icon: LucideIcon; name: string; value: string; unit?: string | null }) {
  return (
    <>
      <Label icon={icon}>{name}</Label>
      <Value value={value} unit={unit} />
    </>
  );
}

function TrendTile({ trend }: { trend: TrendProps }) {
  const part = trend.parts[0];
  const values = part.points.flatMap((point) => (point.value == null ? [] : [point.value]));
  return (
    <a className="tile" href="#body">
      <TileReading icon={TREND_ICONS[trend.title] ?? icons.wave} name={trend.title} value={number(part.value ?? 0)} unit={trend.unit} />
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
