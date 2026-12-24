import { useId, useRef, useState, type KeyboardEvent } from "react";
import type { components } from "../api";
import { day } from "../charts/ChartFrame";
import { LineChart } from "../charts/LineChart";
import { WeeklyBars } from "../charts/WeeklyBars";
import { useGlide } from "../ui/glide";
import { Sheet } from "../ui/Sheet";
import "./lift.css";
import "./trend.css";
import { Check, ChevronDown, Search } from "lucide-react";
import { Icon } from "../ui/Icon";

type LiftData = components["schemas"]["LiftData"];

const METRICS = ["Heaviest", "Volume"];
// A gap longer than two weeks breaks the line, so a long break shows as a break.
const JOIN_DAYS = 14;

const number = (kg: number) => kg.toLocaleString(undefined, { maximumFractionDigits: 1 });

/** The heaviest set against the first in view: "+5 kg since Oct 9", "Same as Oct 9" or "First logged Oct 9". */
function since(sessions: LiftData["exercises"][number]["sessions"]) {
  const [first, last] = [sessions[0], sessions.at(-1)!];
  if (sessions.length < 2) return `First logged ${day(first.date)}`;
  const kg = last.kg - first.kg;
  if (!kg) return `Same as ${day(first.date)}`;
  return `${kg > 0 ? "+" : "−"}${number(Math.abs(kg))} kg since ${day(first.date)}`;
}

export function Lift({ lift }: { lift: LiftData }) {
  const [selected, setSelected] = useState(lift.selected);
  const [metric, setMetric] = useState(METRICS[0]);
  const menuId = useId();
  const menu = useRef<HTMLDivElement>(null);
  const [sheet, setSheet] = useState(false);
  const [query, setQuery] = useState("");
  const chips = useGlide<HTMLDivElement>(METRICS.indexOf(metric));
  // A period can leave out the exercise picked before, so fall back like Trend does.
  const exercise = lift.exercises.find((item) => item.id === selected) ?? lift.exercises.find((item) => item.id === lift.selected) ?? lift.exercises[0];
  const volume = metric === "Volume";
  const first = exercise.sessions[0];
  const last = exercise.sessions.at(-1);
  const lastWeek = exercise.weekly_kg.map((kg) => kg != null).lastIndexOf(true);
  const weight = volume ? exercise.weekly_kg[lastWeek] : last?.kg;
  const term = query.trim().toLowerCase();
  const found = lift.exercises.filter((item) => item.name.toLowerCase().includes(term));
  const close = () => {
    if (sheet) setSheet(false);
    else menu.current?.hidePopover();
    setQuery("");
  };
  const navigate = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
      return;
    }
    if (!["Enter", "ArrowDown", "ArrowUp"].includes(event.key) || event.nativeEvent.isComposing) return;
    const controls = Array.from(event.currentTarget.querySelectorAll<HTMLElement>("input, button"));
    const index = controls.indexOf(event.target as HTMLElement);
    if (event.key === "Enter") {
      if (index === 0) controls[1]?.click();
      return;
    }
    event.preventDefault();
    controls[(index + (event.key === "ArrowDown" ? 1 : -1) + controls.length) % controls.length]?.focus();
  };
  const choices = (
    <div className="lift-choices" onKeyDown={navigate}>
      <label className="search">
        <Icon of={Search} />
        <input type="text" inputMode="search" placeholder="Search exercises" aria-label="Search exercises"
          value={query} onChange={(event) => setQuery(event.target.value)} />
      </label>
      {found.length ? (
        <ul className="rows scroll-hover">
          {found.map((item) => (
            <li key={item.id}>
              <button type="button" className="row" aria-current={item.id === exercise.id ? "true" : undefined}
                onClick={() => { setSelected(item.id); close(); }}>
                <span className="row-text">
                  <span>{item.name}</span>
                  {item.sessions.length > 0 && (
                    <span>{day(item.sessions.at(-1)!.date)} · Best {number(Math.max(...item.sessions.map((session) => session.kg)))} kg</span>
                  )}
                </span>
                {item.id === exercise.id && <Icon of={Check} />}
              </button>
            </li>
          ))}
        </ul>
      ) : <div className="card-note" role="status">No matches</div>}
    </div>
  );

  return (
    <div className="trend lift">
      <div className="trend-head">
        <div className="card-title">Lift progress</div>
      </div>
      <div className="lift-row">
        <button type="button" className="lift-pick" aria-haspopup="dialog" popoverTarget={menuId}
          aria-label={`Exercise, ${exercise.name}`}
          onClick={(event) => {
            if (matchMedia("(max-width: 599px)").matches || !CSS.supports("position-area: bottom")) {
              event.preventDefault();
              setSheet(true);
            }
          }}>
          <span>{exercise.name}</span>
          <Icon of={ChevronDown} />
        </button>
        <div id={menuId} ref={menu} className="lift-menu glass glass-text" popover="auto" role="dialog" aria-label="Exercise"
          onToggle={(event) => {
            if (event.newState === "open") event.currentTarget.querySelector("input")?.focus({ preventScroll: true });
            else setQuery("");
          }}
          onBlur={(event) => {
            const next = event.relatedTarget;
            // The trigger already toggles the popover when clicked.
            if (next && next !== event.currentTarget.previousElementSibling && !event.currentTarget.contains(next)) {
              event.currentTarget.hidePopover();
            }
          }}>
          {!sheet && choices}
        </div>
        <div ref={chips} className="trend-chips" role="tablist" aria-label="Lift metric">
          <span className="glider" />
          {METRICS.map((name) => (
            <button
              key={name}
              data-glide
              role="tab"
              aria-selected={metric === name}
              tabIndex={metric === name ? 0 : -1}
              onKeyDown={(event) => {
                if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
                event.preventDefault();
                const tabs = chips.current!.querySelectorAll<HTMLButtonElement>('[role="tab"]');
                const step = event.key === "ArrowRight" ? 1 : -1;
                const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
                  : (METRICS.indexOf(name) + step + tabs.length) % tabs.length;
                tabs[next].focus();
                setMetric(METRICS[next]);
              }}
              className="trend-chip"
              onClick={() => setMetric(name)}
            >
              {name}
            </button>
          ))}
        </div>
      </div>
      {weight == null ? (
        <div className="trend-state">{volume ? "No volume" : "No workouts"}</div>
      ) : (
        <>
          <div className="trend-state">{volume ? `Week of ${day(lift.weeks[lastWeek])}` : since(exercise.sessions)}</div>
          <div className="trend-value big-number">
            {number(weight)}<span> {volume ? "kg lifted" : `kg on ${day(last!.date)}`}</span>
          </div>
        </>
      )}
      {volume && lastWeek >= 0 && (
        <WeeklyBars weeks={lift.weeks.slice(0, lastWeek + 1)} values={exercise.weekly_kg.slice(0, lastWeek + 1)}
          endLabel={day(lift.weeks[lastWeek])} verb="Lifted" unit="kg" format={number} />
      )}
      {!volume && last && (
        <LineChart
          points={exercise.sessions.map((session) => ({ date: session.date, value: session.kg }))}
          start={first.date}
          end={last.date}
          endLabel={day(last.date)}
          joinDays={JOIN_DAYS}
          name="Heaviest"
          format={number}
          unit="kg"
        />
      )}
      <Sheet open={sheet} title="Exercise" onClose={close}>{sheet && choices}</Sheet>
    </div>
  );
}
