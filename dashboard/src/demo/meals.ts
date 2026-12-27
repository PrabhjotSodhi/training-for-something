import type { FoodDay, FoodRow, Meal } from "../food/types";

type Row = { row: number; name: string; scale: number } | FoodRow;
type Body = { eaten_at: string; title?: string; rows?: Row[] };

const MACROS = ["kcal", "protein_g", "carbs_g", "fat_g"] as const;
type Macros = Pick<FoodRow, (typeof MACROS)[number]>;

/** Every meal the visitor has seen, so a change finds it by id. */
const seen: Record<string, Meal> = {};
/** The days the visitor changed. A reload forgets them. */
export const days: Record<string, FoodDay> = {};

export const remember = (meals: Meal[]) => meals.forEach((meal) => (seen[meal.id] = meal));

const sum = (rows: Macros[], scale = 1) =>
  Object.fromEntries(MACROS.map((key) => [key, Math.round(rows.reduce((total, row) => total + row[key], 0) * scale * 10) / 10])) as Macros;

const scaled = (row: FoodRow, name: string, scale: number): FoodRow =>
  ({ ...row, ...sum([row], scale), name, grams: row.grams && Math.round(row.grams * scale) });

/** Log a meal again, change it or delete it, as TFS would. */
export async function changeMeal(id: string, action: string | undefined, body: Body, read: (date: string) => Promise<FoodDay>) {
  const meal = seen[id];
  const put = async (date: string, next?: Meal) => {
    const day = days[date] ?? (await read(date));
    const meals = day.meals.filter((each) => each.id !== (next?.id ?? id));
    if (next) meals.push(next);
    meals.sort((a, b) => a.eaten_at.localeCompare(b.eaten_at));
    remember(meals);
    days[date] = { ...day, meals, ...(meals.length ? sum(meals) : { kcal: null, protein_g: null, carbs_g: null, fat_g: null }), source: "Your TFS log" };
  };
  const before = meal.eaten_at.slice(0, 10);
  if (action === "delete") {
    await put(before);
    return { ok: true };
  }
  const eaten_at = body.eaten_at.slice(0, 19);
  const date = eaten_at.slice(0, 10);
  const items = body.rows?.map((row) => ("row" in row ? scaled(meal.items[row.row], row.name, row.scale) : { ...row, confidence: null, basis: null })) ?? meal.items;
  const next = { ...meal, ...sum(items), items, eaten_at, time: eaten_at.slice(11, 16), title: body.title ?? meal.title, id: action === "again" ? crypto.randomUUID() : id };
  if (action !== "again" && date !== before) await put(before);
  await put(date, next);
  return { id: next.id, date };
}
