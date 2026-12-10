import { useEntrance } from "../ui/motion";
import { useEffect, useState } from "react";
import { FIRST_MEAL } from "../ui/celebrate";
import { LineChart } from "../charts/LineChart";
import { getJson } from "../http";
import { MonthGrid } from "../ui/MonthGrid";
import { DateStep } from "../ui/Period";
import { Sheet } from "../ui/Sheet";
import { Toast } from "../ui/Toast";
import { useCountUp } from "./countUp";
import { LogFood } from "./LogFood";
import { MacroBars } from "./MacroBars";
import { kcal } from "./MealEditor";
import { MealSheet } from "./MealSheet";
import type { FoodDay, FoodTrend, Meal, Totals } from "./types";
import { WeekGrid } from "./WeekGrid";
import "../settings.css";
import "./food.css";
import { Utensils } from "lucide-react";
import { Icon } from "../ui/Icon";


/** Today, Yesterday, or a short date like Thu 3 Dec. */
export function dayName(date: string, today: string): string {
  const days = (Date.parse(`${today}T00:00`) - Date.parse(`${date}T00:00`)) / 86_400_000;
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return new Date(`${date}T00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

/** The day's calories, source, macro bars and, when `glucose` is given, its glucose row.
    Every day shows the same rows, so the card keeps one shape. */
export function DayTotals({ day, counting, glucose }: { day: Totals; counting: boolean; glucose?: number | null }) {
  const shown = useCountUp(day.kcal, counting);
  return (
    <div className={`food-totals${counting ? " counting" : ""}`}>
      <div className="food-kcal">
        {shown === null ? "No data" : <>{kcal(shown)}<span>kcal</span></>}
      </div>
      <div className="card-note">{day.source}</div>
      <MacroBars
        macros={
          day.kcal !== null && day.protein_g !== null && day.carbs_g !== null && day.fat_g !== null
            ? { protein_g: day.protein_g, carbs_g: day.carbs_g, fat_g: day.fat_g }
            : null
        }
      />
      {glucose !== undefined && (
        <div className="food-glucose">
          <span>Glucose</span>
          {glucose !== null ? (
            <b>
              {glucose.toFixed(1)}
              <span> mmol/L</span>
            </b>
          ) : (
            <span className="card-note">No readings</span>
          )}
        </div>
      )}
    </div>
  );
}

/** The day's meals. An empty today offers Log food, and an empty past day just says so. */
function MealRows({ meals, onOpen, onLog }: { meals: Meal[]; onOpen: (meal: Meal) => void; onLog?: () => void }) {
  if (!meals.length)
    return (
      <div className="food-empty">
        <span className="food-empty-icon"><Icon of={Utensils} /></span>
        <p>{onLog ? "Nothing logged yet" : "No meals logged"}</p>
        {onLog && <button type="button" className="button small" onClick={onLog}>Log food</button>}
      </div>
    );
  return (
    <ul className="meal-rows scroll-hover">
      {meals.map((meal) => {
        return (
          <li key={meal.id}>
            <button type="button" className="meal-row" onClick={() => onOpen(meal)}>
              <span className="meal-row-time">{meal.time}</span>
              {meal.photo !== null && <img className="meal-row-photo" src={`/api/uploads/${meal.photo}/file`} alt="" />}
              <span className="meal-row-title">{meal.title}</span>
              <span className="meal-row-kcal">{kcal(meal.kcal)} kcal</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

// Today's last answers, so the page opened again draws at once instead of shifting as it loads.
let lastDay: FoodDay | undefined;
let lastTrend: Totals[] | undefined;

/** The Food page: one day's numbers and meals, the last 7 days and the last 30 days of calories. */
export function Food() {
  const [date, setDate] = useState<string>();
  const [day, setDay] = useState(lastDay);
  useEntrance(!!day);
  const [trend, setTrend] = useState(lastTrend);
  const [reason, setReason] = useState<string>();
  const [loads, setLoads] = useState(0);
  const [counting, setCounting] = useState(false);
  const [logging, setLogging] = useState(false);
  const [picking, setPicking] = useState(false);
  const [meal, setMeal] = useState<Meal>();
  const [toast, setToast] = useState<string>();

  useEffect(() => {
    // A slow answer for a day the person has since left must not replace the day they picked.
    let live = true;
    const failed = (error: Error) => live && setReason(error.message);
    getJson<FoodDay>(`/api/food${date ? `?date=${date}` : ""}`).then((fresh) => {
      if (fresh.date === fresh.today) lastDay = fresh;
      if (live) setDay(fresh);
    }, failed);
    getJson<FoodTrend>("/api/food/trend?days=30").then((result) => {
      lastTrend = result.days;
      if (live) setTrend(result.days);
    }, failed);
    return () => { live = false; };
  }, [date, loads]);

  const changed = (message: string, saved: string) => {
    setToast(message);
    setCounting(true);
    setDate(saved);
    setLoads((count) => count + 1);
  };

  /** Shows the day before or after. */
  const move = (date: string, days: number) => {
    setCounting(false);
    setDate(new Date(Date.parse(date) + days * 86_400_000).toISOString().slice(0, 10));
  };

  if (reason) return <p className="error">The page cannot reach TFS: {reason}</p>;

  return (
    <>
      <div className="page-tools">
        <DateStep text={day ? dayName(day.date, day.today) : "Today"}
          earlier={!!day && !!trend && day.date > trend[0].date} later={!!day && day.date < day.today}
          onEarlier={() => day && move(day.date, -1)} onLater={() => day && move(day.date, 1)} onOpen={() => day && setPicking(true)} />
        <button type="button" className="button primary" onClick={() => setLogging(true)}>
          Log food
        </button>
      </div>

      {!day || !trend ? (
        <div className="cards">
          <div className="card" />
          <div className="card" />
          <div className="card full" />
        </div>
      ) : (
        <div className="cards">
          <div className="card food-day-card">
            <DayTotals day={day} counting={counting} glucose={day.glucose_mmol} />
          </div>
          <div className="card food-meals">
            <div className="card-title">Meals</div>
            <MealRows key={day.date} meals={day.meals} onOpen={setMeal} onLog={day.date === day.today ? () => setLogging(true) : undefined} />
          </div>
          <div className="card full">
            <WeekGrid
              days={trend.slice(-7)}
              selected={day.date}
              onPick={(picked) => {
                setCounting(false);
                setDate(picked);
              }}
            />
          </div>
          <div className="card full food-line">
            <div className="card-title">Calories</div>
            <LineChart
              points={trend.map((each) => ({ date: each.date, value: each.kcal }))}
              start={trend[0].date}
              end={trend.at(-1)!.date}
              joinDays={1}
              name="Calories"
              format={kcal}
              unit="kcal"
            />
          </div>
        </div>
      )}

      <Sheet open={picking} title="Pick a day" onClose={() => setPicking(false)}>
        {day && trend && (
          <div className="calendar">
            <MonthGrid key={day.date} first={trend[0].date} today={day.today} start={day.date} day={(date) => {
              const value = trend.find((each) => each.date === date)?.kcal;
              return {
                className: date === day.date ? "is-end" : undefined,
                pressed: date === day.date,
                onClick: () => {
                  setCounting(false);
                  setDate(date);
                  setPicking(false);
                },
                below: value != null && <small className="calendar-value">{kcal(value)}</small>,
              };
            }} />
          </div>
        )}
      </Sheet>
      <LogFood open={logging} onClose={() => setLogging(false)} onSaved={(saved) => changed(saved.first ? FIRST_MEAL : "Meal saved", saved.date)} />
      <MealSheet meal={meal} onClose={() => setMeal(undefined)} onChanged={changed} />
      <Toast message={toast} onDone={() => setToast(undefined)} />
    </>
  );
}
