import type { CSSProperties } from "react";
import { day as dayLabel } from "../charts/ChartFrame";
import { kcal } from "./MealEditor";
import { finishedDays, type Totals } from "./types";
import "./food.css";

const ENERGY = [
  ["protein_g", 4],
  ["carbs_g", 4],
  ["fat_g", 9],
] as const;

const MACROS = [
  ["protein_g", "Protein"],
  ["carbs_g", "Carbs"],
  ["fat_g", "Fat"],
] as const;

const weekday = (date: string) => new Date(`${date}T00:00`).toLocaleDateString(undefined, { weekday: "short" });

/** One bar per macro, sized by its energy. A day without data stays empty. */
export function WeekGrid({ days, today, selected, onPick }: { days: Totals[]; today: string; selected: string; onPick: (date: string) => void }) {
  const energy = (day: Totals, key: (typeof ENERGY)[number][0], per: number) => (day[key] ?? 0) * per;
  const top = Math.max(1, ...days.flatMap((day) => ENERGY.map(([key, per]) => energy(day, key, per))));
  const logged = finishedDays(days, today).filter((day) => day.kcal !== null);
  const average = logged.reduce((sum, day) => sum + day.kcal!, 0) / (logged.length || 1);
  return (
    <>
      <div className="card-title">Last 7 days</div>
      <div className="card-headline big-number">
        {logged.length ? (
          <>
            {kcal(average)}
            <span> kcal a day</span>
          </>
        ) : (
          "No data"
        )}
      </div>
      <div className="food-week-grid">
        {days.map((day) => (
          <button
            key={day.date}
            type="button"
            className={`food-week-day${day.date === selected ? " picked" : ""}${day.kcal === null ? " empty" : ""}`}
            aria-label={`${weekday(day.date)}: ${day.kcal === null ? "No data" : `${kcal(day.kcal)} kcal`}`}
            aria-pressed={day.date === selected}
            onClick={() => onPick(day.date)}
          >
            <span className="food-week-kcal">{day.kcal === null ? "" : kcal(day.kcal)}</span>
            <span className="food-week-bars">
              {ENERGY.map(([key, per]) => (
                <i key={key} className={`macro-${key}`} style={{ "--energy": `${(energy(day, key, per) / top) * 100}%` } as CSSProperties} />
              ))}
            </span>
            <span className="food-week-name">{weekday(day.date)}</span>
            {day.kcal !== null && (
              <span className="hover food-week-hover" aria-hidden="true">
                <b>{dayLabel(day.date)}</b>
                <span>Calories<i>{kcal(day.kcal)} kcal</i></span>
                {MACROS.map(([key, name]) => day[key] != null && <span key={key}>{name}<i>{Math.round(day[key]!)} g</i></span>)}
              </span>
            )}
          </button>
        ))}
      </div>
      <div className="food-week-key" aria-hidden="true">
        <span><i className="macro-protein_g" />Protein</span>
        <span><i className="macro-carbs_g" />Carbs</span>
        <span><i className="macro-fat_g" />Fat</span>
      </div>
    </>
  );
}
