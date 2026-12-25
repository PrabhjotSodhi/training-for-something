/** Hand-written to match the Pydantic models in web/food.py. */

export type Confidence = "high" | "medium" | "low";

export type FoodRow = {
  name: string;
  portion: string;
  grams: number | null;
  kcal: number;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
  /** Null for a food typed in by hand. */
  confidence: Confidence | null;
  basis: string | null;
};

export type Estimate = { title: string; items: FoodRow[] };

export type Meal = {
  id: string;
  title: string;
  time: string;
  eaten_at: string;
  source: "photo" | "text" | "manual";
  photo: number | null;
  kcal: number;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
  items: FoodRow[];
};

/** The days before today. Today counts only while it is the one day with food, because it is not over yet. */
export function finishedDays(days: Totals[], today: string) {
  const finished = days.filter((day) => day.date !== today);
  return finished.some((day) => day.kcal !== null) ? finished : days;
}

/** All numbers null means the day has no food data. */
export type Totals = {
  date: string;
  kcal: number | null;
  protein_g: number | null;
  carbs_g: number | null;
  fat_g: number | null;
  source: string | null;
};

export type FoodDay = Totals & { today: string; glucose_mmol: number | null; meals: Meal[] };

export type FoodTrend = { days: Totals[] };

export type Saved = { id: string; date: string };

export type ManualFood = Omit<FoodRow, "confidence" | "basis">;

/** A row sent on Confirm or Save: a scaled pick from the estimate or saved meal, or a food typed by hand. */
export type SentRow = { row: number; name: string; scale: number } | ManualFood;

export type MealChange = { title: string; eaten_at: string; rows: SentRow[] };
