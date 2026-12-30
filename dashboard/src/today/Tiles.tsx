import type { ReactNode } from "react";
import { hm } from "../body/groups";
import type { Card } from "../catalogue";
import { STAGES, type SleepProps } from "../cards/Sleep";
import type { TrendProps } from "../cards/Trend";
import { Week, type WeekProps } from "../cards/Week";
import { macroShares } from "../food/MacroBars";
import type { Totals } from "../food/types";
import "../cards/sleep.css";
import "./tiles.css";
import { Activity, Dumbbell, Heart, Moon, PersonRunning, Scale, Utensils, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";

/** Phone Today: the week, then small tiles in place of the Food card and the plate's Today list. Names, numbers and units only. */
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
  // The state is last night's, so an older night shows none.
  const sleepState = night && night === sleep?.nights.at(-1) ? sleep.state : null;

  return (
    <div className="today-tiles">
      {week && <div className="card"><Week week={week} /></div>}
      {(night || food?.kcal != null) && (
        <div className="grid tiles-2">
          {night && <SleepTile night={night} state={sleepState} need={sleep?.need?.hours} />}
          {food?.kcal != null && <FoodTile food={food} />}
        </div>
      )}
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

function Value({ value, unit }: { value: string; unit?: string | null }) {
  return (
    <div className="tile-value big-number">
      {value}
      {unit && <span> {unit}</span>}
    </div>
  );
}

/** The state word of a reading outside its normal band. A normal reading shows nothing. */
export function OutState({ state }: { state?: string | null }) {
  if (!state || state === "Normal") return null;
  return <span className="out-state">{/^(Below|Slower)/.test(state) ? "↓" : "↑"} {state}</span>;
}

function SleepTile({ night, state, need }: { night: SleepProps["nights"][number]; state?: string | null; need?: number }) {
  const total = Math.round((night.hours ?? 0) * 60);
  const [h, m] = [Math.floor(total / 60), total % 60];
  return (
    <a className="tile sleep" href="#body">
      <Label icon={icons.moon}>Sleep</Label>
      <div className="tile-value big-number">
        {h}<span> h </span>{m > 0 && <>{m}<span> min</span></>}
      </div>
      <OutState state={state} />
      <div className="tile-stages" aria-hidden="true">
        {STAGES.filter((name) => night.stages[name]).map((name) => (
          <i key={name} className={`part-${name}`} style={{ flexGrow: night.stages[name] }} />
        ))}
      </div>
      {need != null && <span className="card-note">Need {hm(need)} tonight</span>}
    </a>
  );
}

const MACROS = [
  ["protein_g", "P"],
  ["carbs_g", "C"],
  ["fat_g", "F"],
] as const;

function FoodTile({ food }: { food: Totals }) {
  const shares = macroShares(food);
  return (
    <a className="tile" href="#food">
      <Label icon={icons.fork}>Food</Label>
      <Value value={number(food.kcal ?? 0)} unit="kcal" />
      <div className="tile-macros">
        {MACROS.map(([key, letter], index) => (
          <div key={key}>
            <span>{letter}</span>
            <b><i className={`macro-bar macro-${key}`} style={{ width: `${shares[index] * 100}%` }} /></b>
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
      <OutState state={part.state} />
      <Spark values={values} />
    </a>
  );
}

/** A plain line of the last values, over the normal band when there is one. */
export function Spark({ values, band }: { values: number[]; band?: { low: number; high: number } | null }) {
  if (values.length < 2) return null;
  const all = band ? [...values, band.low, band.high] : values;
  const [low, high] = [Math.min(...all), Math.max(...all)];
  // A reading that never changes runs through the middle.
  const y = (value: number) => high === low ? 13 : 22 - ((value - low) / (high - low)) * 18;
  const x = (index: number) => 2 + (index / (values.length - 1)) * 96;
  const points = values.map((value, index) => `${x(index).toFixed(1)},${y(value).toFixed(1)}`).join(" ");
  return (
    <svg className="tile-spark" viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden="true">
      {band && <rect x="0" y={y(band.high)} width="100" height={y(band.low) - y(band.high)} rx="2" fill="var(--goal-band)" />}
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.8" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}
