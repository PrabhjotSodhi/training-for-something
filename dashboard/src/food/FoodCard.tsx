import { useState } from "react";
import { getJson } from "../http";
import { Toast } from "../ui/Toast";
import { DayTotals } from "./Food";
import { LogFood } from "./LogFood";
import type { FoodDay, Totals } from "./types";
import "./food.css";

/** The Overview card: today's calories and macro bars, and Log food. */
export function FoodCard({ totals }: { totals: Totals }) {
  const [day, setDay] = useState(totals);
  const [counting, setCounting] = useState(false);
  const [logging, setLogging] = useState(false);
  const [toast, setToast] = useState<string>();

  return (
    <div className="food-card">
      <div className="food-card-head">
        <a className="card-title food-card-link" href="#food">
          Food
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
            <path d="m9 6 6 6-6 6" />
          </svg>
        </a>
        <button type="button" className="food-button food-small" onClick={() => setLogging(true)}>
          Log food
        </button>
      </div>
      <DayTotals day={day} counting={counting} />
      <LogFood
        open={logging}
        onClose={() => setLogging(false)}
        onSaved={() => {
          setToast("Meal saved");
          getJson<FoodDay>("/api/food").then((today) => {
            setCounting(true);
            setDay(today);
          });
        }}
      />
      <Toast message={toast} onDone={() => setToast(undefined)} />
    </div>
  );
}
