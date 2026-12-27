import { useState } from "react";
import { FIRST_MEAL } from "../ui/celebrate";
import { getJson } from "../http";
import { Toast } from "../ui/Toast";
import { DayTotals } from "./Food";
import { LogFood } from "./LogFood";
import type { FoodDay, Totals } from "./types";
import "./food.css";
import { ChevronRight } from "lucide-react";
import { Icon } from "../ui/Icon";

/** The Overview card: today's calories and macro bars, and Log food. */
export function FoodCard({ totals }: { totals: Totals }) {
  const [day, setDay] = useState(totals);
  // The card opens on the kept answer, then takes the fresh one.
  const [last, setLast] = useState(totals);
  if (totals !== last) {
    setLast(totals);
    setDay(totals);
  }
  const [counting, setCounting] = useState(false);
  const [logging, setLogging] = useState(false);
  const [toast, setToast] = useState<string>();

  return (
    <div className="food-card">
      <div className="food-card-head">
        <a className="card-title food-card-link" href="#food">
          Food
          <Icon of={ChevronRight} />
        </a>
        <button type="button" className="button small" onClick={() => setLogging(true)}>
          Log food
        </button>
      </div>
      <DayTotals day={day} counting={counting} />
      <LogFood
        open={logging}
        onClose={() => setLogging(false)}
        onSaved={(saved) => {
          setToast(saved.first ? FIRST_MEAL : "Meal saved");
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
