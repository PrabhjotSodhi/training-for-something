import { type ReactNode, useState } from "react";
import type { Card } from "../catalogue";
import { STAGES, type SleepProps } from "../cards/Sleep";
import type { TrendProps } from "../cards/Trend";
import { SessionLink, SessionSheet } from "../cards/SessionSheet";
import { Week, type WeekProps } from "../cards/Week";
import type { Totals } from "../food/types";
import "../cards/sleep.css";
import "./tiles.css";
import { Activity, Dumbbell, Heart, Moon, PersonRunning, Scale, Utensils, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";
import { Exercises } from "./Exercises";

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
      {week && <div className="card"><Week week={week} /></div>}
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

/** Today's first session. It opens like its row in the week does. */
function SessionTile({ week }: { week: WeekProps }) {
  const [open, setOpen] = useState(false);
  const session = week.days.find((day) => day.date === week.today)?.sessions[0];
  if (!session && week.plan_message) return null;
  const inside = (
    <>
      <Label icon={session?.sport === "strength" ? icons.lift : icons.run}>Today</Label>
      <div className="tile-name">{session?.name ?? "Rest"}</div>
      {session?.exercises?.length ? <Exercises exercises={session.exercises} shown={4} /> : session && (
        <div className="tile-numbers">
          {session.amount > 0 && <Value value={number(session.amount)} unit={session.unit} />}
          {session.minutes != null && session.unit !== "min" && <Value value={String(Math.round(session.minutes))} unit="min" />}
        </div>
      )}
    </>
  );
  if (!session) return <div className="tile">{inside}</div>;
  return (
    <>
      <SessionLink session={session} className="tile" onOpen={() => setOpen(true)}>{inside}</SessionLink>
      <SessionSheet open={open ? session : undefined} day={week.today} onClose={() => setOpen(false)} />
    </>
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
