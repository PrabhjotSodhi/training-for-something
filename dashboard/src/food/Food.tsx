import { useEntrance } from "../ui/motion";
import { useEffect, useState } from "react";
import { FIRST_MEAL } from "../ui/celebrate";
import { LineChart } from "../charts/LineChart";
import { getJson } from "../http";
import { keepsData, LoadError, useBack } from "../ui/Reach";
import { DayPicker } from "../ui/Period";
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
            <button type="button" className="row meal-row" onClick={() => onOpen(meal)}>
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
  const [reason, setReason] = useState<Error>();
  const back = useBack();
  const [loads, setLoads] = useState(0);
  const [counting, setCounting] = useState(false);
  const [logging, setLogging] = useState(false);
  const [meal, setMeal] = useState<Meal>();
  const [toast, setToast] = useState<string>();

  useEffect(() => {
    // A slow answer for a day the person has since left must not replace the day they picked.
    let live = true;
    setReason(undefined);
    getJson<FoodDay>(`/api/food${date ? `?date=${date}` : ""}`).then((fresh) => {
      if (!live) return;
      if (fresh.date === fresh.today) lastDay = fresh;
      setDay(fresh);
    }, (error: Error) => live && setReason(error));
    return () => { live = false; };
  }, [date, loads, back]);

  // A new day or a meal change refreshes the trend. Picking another date does not.
  const today = new Date().toDateString();
  useEffect(() => {
    let live = true;
    getJson<FoodTrend>("/api/food/trend?days=30").then((result) => {
      if (!live) return;
      lastTrend = result.days;
      setTrend(result.days);
    }, (error: Error) => live && setReason(error));
    return () => { live = false; };
  }, [today, loads, back]);

  const changed = (message: string, saved: string) => {
    setToast(message);
    setCounting(true);
    setDate(saved);
    setLoads((count) => count + 1);
  };

  const failed = <LoadError error={reason} data={!!day && !!trend} />;
  if (!keepsData(reason)) return failed;
  // Nothing in the last 30 days and nothing on the day: one card asks for the first meal.
  const empty = day && trend && !day.meals.length && day.glucose_mmol == null && trend.every((each) => each.kcal == null);

  return (
    <>
      <div className="page-tools">
        <h1 className="page-title">Food</h1>
        {empty ? null : day && trend ? (
          <DayPicker date={day.date} today={day.today} first={trend[0].date}
            onPick={(picked) => { setCounting(false); setDate(picked); }}
            below={(each) => {
              const value = trend.find((total) => total.date === each)?.kcal;
              return value != null && <small className="calendar-value">{kcal(value)}</small>;
            }} />
        ) : <div className="metric-step" />}
        {!empty && (
          <button type="button" className="button primary" onClick={() => setLogging(true)}>
            Log food
          </button>
        )}
      </div>

      {failed}
      {empty ? (
        <div className="card food-start">
          <div className="food-empty">
            <span className="food-empty-icon"><Icon of={Utensils} /></span>
            <h2 className="card-title">No food logged yet</h2>
            <p>Log a meal from a photo or a few words. Calories and macros show here.</p>
            <button type="button" className="button primary" onClick={() => setLogging(true)}>Log food</button>
          </div>
        </div>
      ) : !day || !trend ? (
        <div className="grid cards">
          <div className="card" />
          <div className="card" />
          <div className="card full" />
        </div>
      ) : (
        <div className="grid cards">
          <div className="card food-day-card">
            <DayTotals day={day} counting={counting} glucose={day.glucose_mmol} />
          </div>
          <div className="card food-meals">
            <div className="card-title">Meals</div>
            <MealRows key={day.date} meals={day.meals} onOpen={setMeal} onLog={day.date === day.today ? () => setLogging(true) : undefined} />
          </div>
          <div className="card full food-week">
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

      <LogFood open={logging} onClose={() => setLogging(false)} onSaved={(saved) => changed(saved.first ? FIRST_MEAL : "Meal saved", saved.date)} />
      <MealSheet meal={meal} onClose={() => setMeal(undefined)} onChanged={changed} />
      <Toast message={toast} onDone={() => setToast(undefined)} />
    </>
  );
}
