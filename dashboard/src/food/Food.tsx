import { useEffect, useState } from "react";
import { LineChart } from "../charts/LineChart";
import { getJson } from "../http";
import { Sheet } from "../ui/Sheet";
import { Toast } from "../ui/Toast";
import { useCountUp } from "./countUp";
import { LogFood } from "./LogFood";
import { MacroBars } from "./MacroBars";
import { kcal, Mark } from "./MealEditor";
import { MealSheet } from "./MealSheet";
import type { FoodDay, FoodTrend, Meal, Totals } from "./types";
import { WeekGrid } from "./WeekGrid";
import "../settings.css";
import "./food.css";

const RANK = { low: 0, medium: 1, high: 2 };

/** Today, Yesterday, or a short date like Thu 3 Dec. */
export function dayName(date: string, today: string): string {
  const days = (Date.parse(`${today}T00:00`) - Date.parse(`${date}T00:00`)) / 86_400_000;
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return new Date(`${date}T00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

/** The day's calories and source, its macro bars and its glucose row when there are readings. */
export function DayTotals({ day, counting }: { day: Totals & { glucose_mmol?: number | null }; counting: boolean }) {
  const shown = useCountUp(day.kcal, counting);
  return (
    <div className={`food-totals${counting ? " counting" : ""}`}>
      <div className="food-kcal">
        {shown === null ? "No data" : <>{kcal(shown)}<span>kcal</span></>}
      </div>
      {day.source && <div className="card-note">{day.source}</div>}
      {day.kcal !== null && day.protein_g !== null && day.carbs_g !== null && day.fat_g !== null && (
        <MacroBars macros={{ protein_g: day.protein_g, carbs_g: day.carbs_g, fat_g: day.fat_g }} />
      )}
      {day.glucose_mmol != null && (
        <div className="food-glucose">
          <span>Glucose</span>
          <b>
            {day.glucose_mmol.toFixed(1)}
            <span> mmol/L</span>
          </b>
        </div>
      )}
    </div>
  );
}

function MealRows({ meals, onOpen }: { meals: Meal[]; onOpen: (meal: Meal) => void }) {
  if (!meals.length) return <p className="card-note food-empty">No meals logged</p>;
  return (
    <ul className="meal-rows">
      {meals.map((meal) => {
        const lowest = meal.items
          .map((item) => item.confidence)
          .filter((confidence) => confidence !== null)
          .sort((a, b) => RANK[a!] - RANK[b!])[0];
        return (
          <li key={meal.id}>
            <button type="button" className="meal-row" onClick={() => onOpen(meal)}>
              <span className="meal-row-time">{meal.time}</span>
              {meal.photo !== null && <img className="meal-row-photo" src={`/api/uploads/${meal.photo}/file`} alt="" />}
              <span className="meal-row-title">{meal.title}</span>
              {lowest && <Mark confidence={lowest} />}
              <span className="meal-row-kcal">{kcal(meal.kcal)} kcal</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** The Food page: one day's numbers and meals, the last 7 days and the last 30 days of calories. */
export function Food() {
  const [date, setDate] = useState<string>();
  const [day, setDay] = useState<FoodDay>();
  const [trend, setTrend] = useState<Totals[]>();
  const [reason, setReason] = useState<string>();
  const [loads, setLoads] = useState(0);
  const [counting, setCounting] = useState(false);
  const [logging, setLogging] = useState(false);
  const [picking, setPicking] = useState(false);
  const [meal, setMeal] = useState<Meal>();
  const [toast, setToast] = useState<string>();

  useEffect(() => {
    const failed = (error: Error) => setReason(error.message);
    getJson<FoodDay>(`/api/food${date ? `?date=${date}` : ""}`).then(setDay, failed);
    getJson<FoodTrend>("/api/food/trend?days=30").then((result) => setTrend(result.days), failed);
  }, [date, loads]);

  const changed = (message: string, saved: string) => {
    setToast(message);
    setCounting(true);
    setDate(saved);
    setLoads((count) => count + 1);
  };

  if (reason) return <p className="error">The page cannot reach TFS: {reason}</p>;

  return (
    <>
      <header className="settings-title">
        <a className="round-link" href="#" aria-label="Back to Overview">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="m15 5-7 7 7 7" />
          </svg>
        </a>
        <h1>Food</h1>
      </header>
      <div className="food-bar">
        <button type="button" className="food-date" onClick={() => setPicking(true)} disabled={!day}>
          {day ? dayName(day.date, day.today) : "Today"}
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="m6 9 6 6 6-6" />
          </svg>
        </button>
        <button type="button" className="food-button food-primary" onClick={() => setLogging(true)}>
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
            <DayTotals day={day} counting={counting} />
          </div>
          <div className="card">
            <div className="card-title">Meals</div>
            <MealRows meals={day.meals} onOpen={setMeal} />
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
        <ul className="date-rows">
          {[...(trend ?? [])].reverse().map((each) => (
            <li key={each.date}>
              <button
                type="button"
                className="date-row"
                aria-current={each.date === day?.date ? "date" : undefined}
                onClick={() => {
                  setCounting(false);
                  setDate(each.date);
                  setPicking(false);
                }}
              >
                <span>{dayName(each.date, day?.today ?? each.date)}</span>
                <span>{each.kcal === null ? "No data" : `${kcal(each.kcal)} kcal`}</span>
              </button>
            </li>
          ))}
        </ul>
      </Sheet>
      <LogFood open={logging} onClose={() => setLogging(false)} onSaved={(saved) => changed("Meal saved", saved.date)} />
      <MealSheet meal={meal} onClose={() => setMeal(undefined)} onChanged={changed} />
      <Toast message={toast} onDone={() => setToast(undefined)} />
    </>
  );
}
