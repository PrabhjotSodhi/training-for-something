import { useRef, useState } from "react";
import { grams } from "./MacroBars";
import type { Confidence, FoodRow, ManualFood, MealChange } from "./types";
import "./food.css";

type Entry = { key: number; row: number; name: string; scale: number } | { key: number; manual: ManualFood };

type Props = {
  base: FoodRow[];
  title: string;
  /** The meal time as a datetime-local value. */
  time: string;
  photo?: string;
  quote?: string;
  note?: string;
  primary: string;
  secondary: string;
  busy: boolean;
  error?: string;
  onPrimary: (change: MealChange) => void;
  onSecondary: () => void;
};

const RANK = { low: 0, medium: 1, high: 2 };
const WORD = { low: "Low", medium: "Medium", high: "High" };
const STEP = 0.5;
const EMPTY: ManualFood = { name: "", portion: "", grams: null, kcal: NaN, protein_g: NaN, carbs_g: NaN, fat_g: NaN };

export const kcal = (value: number) => Math.round(value).toLocaleString();
const tenth = (value: number) => Math.round(value * 10) / 10;

/** The same scaling the server applies on save, so the preview matches what is stored. */
export function scaled(item: FoodRow, name: string, scale: number): FoodRow {
  const weight = item.grams === null ? null : Math.round(item.grams * scale);
  const portion =
    scale === 1 ? item.portion : weight !== null ? `${weight} g` : `${item.portion} × ${scale}`;
  return {
    ...item,
    name,
    portion,
    grams: weight,
    kcal: Math.round(item.kcal * scale),
    protein_g: tenth(item.protein_g * scale),
    carbs_g: tenth(item.carbs_g * scale),
    fat_g: tenth(item.fat_g * scale),
  };
}

/** A Date as a datetime-local input value in the person's time zone. */
export function localInput(date: Date): string {
  const shifted = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return shifted.toISOString().slice(0, 16);
}

/** A datetime-local value as ISO text with the device's offset, like 2026-12-05T12:10:00+13:00. */
function withOffset(value: string): string {
  const offset = -new Date(value).getTimezoneOffset();
  const sign = offset < 0 ? "-" : "+";
  const hours = String(Math.floor(Math.abs(offset) / 60)).padStart(2, "0");
  const minutes = String(Math.abs(offset) % 60).padStart(2, "0");
  return `${value}:00${sign}${hours}:${minutes}`;
}

/** Three steps, filled from the left: one for low, two for medium, three for high. */
export function Mark({ confidence }: { confidence: Confidence | null }) {
  if (!confidence) return <span className="mark mark-none" aria-label="Typed in by hand" role="img" />;
  const filled = RANK[confidence] + 1;
  return (
    <span className={`mark mark-${confidence}`} role="img" aria-label={`${WORD[confidence]} confidence`}>
      {[0, 1, 2].map((step) => (
        <i key={step} className={step < filled ? "on" : undefined} />
      ))}
    </span>
  );
}

function NumberField({ label, value, unit, onChange }: { label: string; value: number; unit?: string; onChange: (value: number) => void }) {
  return (
    <label className="field">
      <span>{label}</span>
      <span className="field-unit">
        <input
          type="number"
          inputMode="decimal"
          min={0}
          value={Number.isNaN(value) ? "" : value}
          onChange={(event) => onChange(event.target.value === "" ? NaN : event.target.valueAsNumber)}
        />
        {unit && <span>{unit}</span>}
      </span>
    </label>
  );
}

const complete = (food: ManualFood) =>
  food.name.trim() !== "" && [food.kcal, food.protein_g, food.carbs_g, food.fat_g].every((value) => value >= 0);

/** Check a meal row by row: rename, change grams or servings, remove, add by hand. Low confidence rows come first. */
export function MealEditor(props: Props) {
  const { base } = props;
  const [title, setTitle] = useState(props.title);
  const [time, setTime] = useState(props.time);
  const [entries, setEntries] = useState<Entry[]>(() =>
    base.map((item, row) => ({ key: row, row, name: item.name, scale: 1 })),
  );
  const [open, setOpen] = useState<number | null>(null);
  const nextKey = useRef(base.length);

  const update = (key: number, change: Partial<Entry> | ((entry: Entry) => Entry)) =>
    setEntries((all) =>
      all.map((entry) =>
        entry.key !== key ? entry : typeof change === "function" ? change(entry) : ({ ...entry, ...change } as Entry),
      ),
    );
  const foods = entries.map((entry) => ({
    entry,
    food: "manual" in entry
      ? ({ ...entry.manual, confidence: null, basis: null } as FoodRow)
      : scaled(base[entry.row], entry.name, entry.scale),
  }));
  const shown = [...foods].sort(
    (a, b) => (a.food.confidence ? RANK[a.food.confidence] : 3) - (b.food.confidence ? RANK[b.food.confidence] : 3),
  );
  const sum = (pick: (food: FoodRow) => number) =>
    foods.reduce((total, { food }) => total + (Number.isNaN(pick(food)) ? 0 : pick(food)), 0);
  const ready =
    entries.length > 0 &&
    title.trim() !== "" &&
    time !== "" &&
    entries.every((entry) => ("manual" in entry ? complete(entry.manual) : entry.name.trim() !== ""));

  const send = () =>
    props.onPrimary({
      title: title.trim(),
      eaten_at: withOffset(time),
      rows: entries.map((entry) =>
        "manual" in entry
          ? { ...entry.manual, name: entry.manual.name.trim() }
          : { row: entry.row, name: entry.name.trim(), scale: entry.scale },
      ),
    });
  const add = () => {
    const key = nextKey.current++;
    setEntries((all) => [...all, { key, manual: EMPTY }]);
    setOpen(key);
  };

  return (
    <div className="meal-editor">
      <div className="meal-head">
        {props.photo && <img className="meal-photo" src={props.photo} alt="The meal photo" />}
        {props.quote && <blockquote className="meal-quote">{props.quote}</blockquote>}
        <div className="meal-fields">
          <label className="field">
            <span>Meal</span>
            <input value={title} maxLength={80} onChange={(event) => setTitle(event.target.value)} />
          </label>
          <label className="field">
            <span>Time</span>
            <input type="datetime-local" value={time} onChange={(event) => setTime(event.target.value)} />
          </label>
        </div>
      </div>

      <div className="meal-total">
        <div className="meal-kcal">
          {kcal(sum((food) => food.kcal))}
          <span>kcal</span>
        </div>
        <dl className="meal-macros">
          <div><dt>Protein</dt><dd>{grams(sum((food) => food.protein_g))}</dd></div>
          <div><dt>Carbs</dt><dd>{grams(sum((food) => food.carbs_g))}</dd></div>
          <div><dt>Fat</dt><dd>{grams(sum((food) => food.fat_g))}</dd></div>
        </dl>
      </div>
      {props.note && <p className="meal-note">{props.note}</p>}

      <ul className="meal-items">
        {shown.map(({ entry, food }) => {
          const isOpen = open === entry.key;
          const classes = ["meal-item", food.confidence === "low" && "low", isOpen && "open"];
          return (
            <li key={entry.key} className={classes.filter(Boolean).join(" ")}>
              <button type="button" className="meal-item-head" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : entry.key)}>
                <Mark confidence={food.confidence} />
                <span className="meal-item-text">
                  <span className="meal-item-name">{food.name || "New food"}</span>
                  {food.portion && <span className="meal-item-portion">{food.portion}</span>}
                </span>
                <span className="meal-item-kcal">{Number.isNaN(food.kcal) ? "" : `${kcal(food.kcal)} kcal`}</span>
              </button>
              {isOpen && (
                <div className="meal-item-edit">
                  {"manual" in entry ? (
                    <ManualFields food={entry.manual} onChange={(manual) => update(entry.key, { manual })} />
                  ) : (
                    <PickedFields
                      item={base[entry.row]}
                      food={food}
                      name={entry.name}
                      scale={entry.scale}
                      onName={(name) => update(entry.key, { name })}
                      onScale={(scale) => update(entry.key, { scale })}
                    />
                  )}
                  <button
                    type="button"
                    className="food-text-button"
                    onClick={() => setEntries((all) => all.filter((other) => other.key !== entry.key))}
                  >
                    Remove
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <button type="button" className="meal-add" onClick={add}>
        Add a food
      </button>

      {props.error && <p className="food-error" role="alert">{props.error}</p>}
      <div className="food-actions">
        <button type="button" className="food-button" disabled={props.busy} onClick={props.onSecondary}>
          {props.secondary}
        </button>
        <button type="button" className="food-button food-primary" disabled={props.busy || !ready} onClick={send}>
          {props.primary}
        </button>
      </div>
    </div>
  );
}

type PickedProps = {
  item: FoodRow;
  food: FoodRow;
  name: string;
  scale: number;
  onName: (name: string) => void;
  onScale: (scale: number) => void;
};

function PickedFields({ item, food, name, scale, onName, onScale }: PickedProps) {
  const byWeight = item.grams !== null && item.grams > 0;
  return (
    <>
      <div className="field-pair">
        <label className="field">
          <span>Name</span>
          <input value={name} maxLength={80} onChange={(event) => onName(event.target.value)} />
        </label>
        {byWeight ? (
          <NumberField
            label="Weight"
            unit="g"
            value={food.grams!}
            onChange={(weight) => onScale(Math.min(20, Math.max(1, Number.isNaN(weight) ? item.grams! : weight) / item.grams!))}
          />
        ) : (
          <div className="field">
            <span>Servings</span>
            <span className="stepper">
              <button type="button" aria-label="One less serving" disabled={scale <= STEP} onClick={() => onScale(scale - STEP)}>
                {"−"}
              </button>
              <output>{scale}</output>
              <button type="button" aria-label="One more serving" disabled={scale >= 20} onClick={() => onScale(scale + STEP)}>
                +
              </button>
            </span>
          </div>
        )}
      </div>
      <p className="meal-item-facts">
        {grams(food.protein_g)} protein, {grams(food.carbs_g)} carbs, {grams(food.fat_g)} fat
      </p>
      {item.confidence && (
        <p className="meal-item-facts">
          {WORD[item.confidence]} confidence{item.basis ? `, ${item.basis}` : ""}
        </p>
      )}
    </>
  );
}

function ManualFields({ food, onChange }: { food: ManualFood; onChange: (food: ManualFood) => void }) {
  const set = (change: Partial<ManualFood>) => onChange({ ...food, ...change });
  return (
    <>
      <div className="field-pair">
        <label className="field">
          <span>Name</span>
          <input value={food.name} maxLength={80} autoFocus onChange={(event) => set({ name: event.target.value })} />
        </label>
        <label className="field">
          <span>Portion</span>
          <input value={food.portion} maxLength={80} onChange={(event) => set({ portion: event.target.value })} />
        </label>
      </div>
      <div className="field-grid">
        <NumberField label="Energy" unit="kcal" value={food.kcal} onChange={(value) => set({ kcal: Math.round(value) })} />
        <NumberField label="Protein" unit="g" value={food.protein_g} onChange={(protein_g) => set({ protein_g })} />
        <NumberField label="Carbs" unit="g" value={food.carbs_g} onChange={(carbs_g) => set({ carbs_g })} />
        <NumberField label="Fat" unit="g" value={food.fat_g} onChange={(fat_g) => set({ fat_g })} />
      </div>
    </>
  );
}
