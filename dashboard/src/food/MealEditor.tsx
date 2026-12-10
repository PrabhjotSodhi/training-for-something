import { useContext, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MonthGrid } from "../ui/MonthGrid";
import { Sheet, SheetHeader } from "../ui/Sheet";
import { SwipeRow } from "../ui/SwipeRow";
import { grams } from "./MacroBars";
import type { Confidence, FoodRow, ManualFood, MealChange } from "./types";
import "./food.css";
import { Spinner } from "../ui/Spinner";
import { Notice } from "../ui/Notice";
import { Check, ChevronRight, Clock, Minus, Plus } from "lucide-react";
import { Icon } from "../ui/Icon";

type Entry = { key: number; row: number; name: string; scale: number } | { key: number; manual: ManualFood };

type Props = {
  base: FoodRow[];
  title: string;
  /** The meal time as a datetime-local value. */
  time: string;
  photo?: string;
  quote?: string;
  /** The label of the confirm check in the sheet header. */
  confirm: string;
  busy?: "confirm" | "delete";
  error?: string;
  onConfirm: (change: MealChange) => void;
  onDelete?: () => void;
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
export function withOffset(value: string): string {
  const offset = -new Date(value).getTimezoneOffset();
  const sign = offset < 0 ? "-" : "+";
  const hours = String(Math.floor(Math.abs(offset) / 60)).padStart(2, "0");
  const minutes = String(Math.abs(offset) % 60).padStart(2, "0");
  return `${value}:00${sign}${hours}:${minutes}`;
}

/** A circle filled a third for low, two thirds for medium and all the way for high. A food typed in by hand has none. */
function Mark({ confidence }: { confidence: Confidence | null }) {
  if (!confidence) return null;
  return (
    <svg className="mark" viewBox="0 0 16 16" role="img" aria-label={`${WORD[confidence]} confidence`}>
      <circle cx="8" cy="8" r="7" />
      {/* A stroke as wide as the radius, drawn part way round, makes a pie slice. */}
      <circle cx="8" cy="8" r="3" pathLength="3" strokeDasharray={`${RANK[confidence] + 1} 3`} />
    </svg>
  );
}

const CLOCK = (
  <Icon of={Clock} />
);

/** The meal time as a pill: Now, 12:40, Thu 12:40 within the last week, or 5 Nov 12:40 for an older day, or under a title, "Today at 12:40".
    Tapping it opens the Meal time sheet. */
export function TimeChip({ value, onChange, caption }: { value: string; onChange: (value: string) => void; caption?: boolean }) {
  const [picking, setPicking] = useState(false);
  const now = localInput(new Date());
  const age = (Date.parse(now.slice(0, 10)) - Date.parse(value.slice(0, 10))) / 86_400_000;
  const sameYear = value.slice(0, 4) === now.slice(0, 4);
  const day =
    value === "" || age === 0
      ? ""
      : new Date(value).toLocaleDateString([], age > 0 && age < 7 ? { weekday: "short" } : { day: "numeric", month: "short", year: sameYear ? undefined : "numeric" });
  const text = value === "" ? "Now" : caption ? `${day || "Today"} at ${value.slice(11)}` : `${day} ${value.slice(11)}`.trim();
  return (
    <>
      <button type="button" className={caption ? "button small meal-when" : "button small"} aria-label={`Time eaten, ${text}`} onClick={() => setPicking(true)}>
        {CLOCK}
        <span>{text}</span>
      </button>
      {/* At the page root, so the sheet it opens from does not style it. */}
      {createPortal(
        <Sheet open={picking} title="Meal time" onClose={() => setPicking(false)}>
          {picking && <MealTime value={value || now} onPick={(picked) => { onChange(picked); setPicking(false); }} />}
        </Sheet>,
        document.body,
      )}
    </>
  );
}

/** A day up to today from a month grid, then the time as a typed field with 15 minute nudges. */
function MealTime({ value, onPick }: { value: string; onPick: (value: string) => void }) {
  const [date, setDate] = useState(value.slice(0, 10));
  const [time, setTime] = useState(value.slice(11, 16));
  const nudge = (minutes: number) => {
    const moved = localInput(new Date(Math.min(Date.parse(`${date}T${time}`) + minutes * 60_000, Date.now())));
    setDate(moved.slice(0, 10));
    setTime(moved.slice(11));
  };
  const picked = new Date(`${date}T${time}`);
  const day = picked.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  return (
    <div className="calendar">
      {/* A meal can sit on any past day. */}
      <MonthGrid key={date.slice(0, 7)} first="1900-01-01" today={localInput(new Date()).slice(0, 10)} start={date}
        day={(each) => ({ className: each === date ? "is-end" : undefined, pressed: each === date, onClick: () => setDate(each) })} />
      <div className="meal-time">
        <button type="button" className="metric-arrow" aria-label="15 minutes earlier" onClick={() => nudge(-15)}><Icon of={Minus} size={20} /></button>
        <input type="time" className="meal-time-input" aria-label="Time eaten" value={time} onChange={(event) => event.target.value && setTime(event.target.value)} />
        <button type="button" className="metric-arrow" aria-label="15 minutes later" onClick={() => nudge(15)}><Icon of={Plus} size={20} /></button>
      </div>
      <div className="food-actions">
        <button type="button" className="button primary" onClick={() => onPick(`${date}T${time}`)}>Set {day} at {picked.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}</button>
      </div>
    </div>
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

/** Check a meal row by row: rename, change grams or servings, swipe to remove, add by hand. Low confidence rows come first. */
export function MealEditor(props: Props) {
  const { base } = props;
  const [title, setTitle] = useState(props.title);
  const [time, setTime] = useState(props.time);
  const [entries, setEntries] = useState<Entry[]>(() =>
    base.map((item, row) => ({ key: row, row, name: item.name, scale: 1 })),
  );
  const [open, setOpen] = useState<number | null>(null);
  const [deleting, setDeleting] = useState(false);
  const warning = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (deleting) warning.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [deleting]);
  const nextKey = useRef(base.length);
  const header = useContext(SheetHeader);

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
    props.onConfirm({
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
      {header &&
        createPortal(
          <>
            <button type="button" className="sheet-close sheet-confirm glass" aria-label={props.confirm} disabled={!!props.busy || !ready} aria-busy={props.busy === "confirm"} onClick={send}>
              {props.busy === "confirm" ? <Spinner /> : (
                <Icon of={Check} />
              )}
            </button>
          </>,
          header,
        )}
      <textarea
        className="sheet-title-input"
        aria-label="Meal name"
        rows={1}
        value={title}
        maxLength={80}
        onChange={(event) => setTitle(event.target.value.replace(/\n/g, " "))}
        onKeyDown={(event) => event.key === "Enter" && (event.preventDefault(), event.currentTarget.blur())}
      />
      <TimeChip value={time} onChange={setTime} caption />
      {props.photo && <img className="meal-photo" src={props.photo} alt="The meal photo" />}
      {props.quote && <blockquote className="meal-quote">{props.quote}</blockquote>}

      <section className="meal-card" aria-label="Meal total">
        <div className="meal-kcal">
          {kcal(sum((food) => food.kcal))}
          <span>kcal</span>
        </div>
        <dl className="meal-macros">
          <div><dt>Protein</dt><dd>{grams(sum((food) => food.protein_g))}</dd></div>
          <div><dt>Carbs</dt><dd>{grams(sum((food) => food.carbs_g))}</dd></div>
          <div><dt>Fat</dt><dd>{grams(sum((food) => food.fat_g))}</dd></div>
        </dl>
      </section>

      <ul className="meal-items">
        {shown.map(({ entry, food }) => {
          const isOpen = open === entry.key;
          const classes = ["meal-item", isOpen && "open"];
          const remove = () => setEntries((all) => all.filter((other) => other.key !== entry.key));
          return (
            <SwipeRow
              key={entry.key}
              className={classes.filter(Boolean).join(" ")}
              label={`Remove ${food.name || "New food"}`}
              onDrop={remove}
            >
              <button type="button" className="meal-item-head" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : entry.key)}>
                <span className="meal-item-text">
                  <span className="meal-item-name">{food.name || "New food"}</span>
                  {food.portion && <span className="meal-item-portion">{food.portion}</span>}
                </span>
                <Mark confidence={food.confidence} />
                <span className="meal-item-kcal">{Number.isNaN(food.kcal) ? "" : kcal(food.kcal)}</span>
                <Icon of={ChevronRight} className="meal-item-chevron" />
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
                  <button type="button" className="button text meal-item-remove" onClick={remove}>Remove food</button>
                </div>
              )}
            </SwipeRow>
          );
        })}
      </ul>
      <button type="button" className="button meal-add" onClick={add}>
        Add a food
      </button>

      {props.error && <Notice>{props.error}</Notice>}
      {props.onDelete && !deleting && (
        <button type="button" className="button text meal-delete" disabled={!!props.busy} onClick={() => setDeleting(true)}>
          Delete meal
        </button>
      )}
      {props.onDelete && deleting && (
        <>
          <p className="meal-delete" ref={warning}>This removes {props.title} from your food log. You cannot undo it.</p>
          <div className="food-actions">
            <button type="button" className="button" disabled={!!props.busy} onClick={() => setDeleting(false)}>Keep meal</button>
            <button type="button" className="button primary" disabled={!!props.busy} aria-busy={props.busy === "delete"} onClick={props.onDelete}>
              {props.busy === "delete" && <Spinner />}
              {props.busy === "delete" ? "Deleting…" : "Delete meal"}
            </button>
          </div>
        </>
      )}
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
