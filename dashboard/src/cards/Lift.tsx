import { useContext, useState } from "react";
import type { components } from "../api";
import { ChartEnd, day } from "../charts/ChartFrame";
import { LineChart } from "../charts/LineChart";
import { WeeklyBars } from "../charts/WeeklyBars";
import { useGlide } from "../ui/glide";
import { InPeriod } from "../ui/Period";
import { Sheet } from "../ui/Sheet";
import "./lift.css";
import "./trend.css";
import { ChevronDown, Search } from "lucide-react";
import { Icon } from "../ui/Icon";

type LiftData = components["schemas"]["LiftData"];
type Exercise = LiftData["exercises"][number];

const METRICS = ["Heaviest", "Volume"];
// A gap longer than two weeks breaks the line, so a long break shows as a break.
const JOIN_DAYS = 14;

const number = (kg: number) => kg.toLocaleString(undefined, { maximumFractionDigits: 1 });
const today = () => new Date().toLocaleDateString("en-CA");

function change(sessions: Exercise["sessions"]) {
  const [first, last] = [sessions[0], sessions.at(-1)!];
  if (sessions.length < 2) return `First logged ${day(first.date)}`;
  const kg = last.kg - first.kg;
  if (!kg) return `Same as ${day(first.date)}`;
  return `${kg > 0 ? "+" : "−"}${number(Math.abs(kg))} kg since ${day(first.date)}`;
}


export function Lift({ lift }: { lift: LiftData }) {
  const [selected, setSelected] = useState(lift.selected);
  const [metric, setMetric] = useState(METRICS[0]);
  const [picking, setPicking] = useState(false);
  const [query, setQuery] = useState("");
  const chips = useGlide<HTMLDivElement>(METRICS.indexOf(metric));
  // A period can leave out the exercise picked before, so fall back like Trend does.
  const exercise = lift.exercises.find((item) => item.id === selected) ?? lift.exercises.find((item) => item.id === lift.selected) ?? lift.exercises[0];
  const volume = metric === "Volume";
  const end = useContext(ChartEnd) ?? today();
  const span = useContext(InPeriod) ? "in this period" : "in the last 12 weeks";
  const lastSession = exercise.sessions.at(-1);
  const lastWeek = exercise.weekly_kg.map((kg) => kg != null).lastIndexOf(true);
  const found = lift.exercises.filter((item) => item.name.toLowerCase().includes(query.trim().toLowerCase()));
  const close = () => {
    setPicking(false);
    setQuery("");
  };

  return (
    <div className="trend lift">
      <div className="trend-head">
        <div className="card-title">Lift progress</div>
      </div>
      <div className="lift-row">
        <button type="button" className="lift-pick" aria-haspopup="dialog" onClick={() => setPicking(true)}>
          <span>{exercise.name}</span>
          <Icon of={ChevronDown} />
        </button>
        <div ref={chips} className="trend-chips" role="tablist" aria-label="Lift metric">
          <span className="glider" />
          {METRICS.map((name) => (
            <button
              key={name}
              data-glide
              role="tab"
              aria-selected={metric === name}
              className="trend-chip"
              onClick={() => setMetric(name)}
            >
              {name}
            </button>
          ))}
        </div>
      </div>
      {volume ? (
        <>
          <div className="trend-state">
            {lastWeek < 0 ? `No volume ${span}` : `Week of ${day(lift.weeks[lastWeek])}`}
          </div>
          {lastWeek >= 0 && (
            <div className="trend-value">
              {number(exercise.weekly_kg[lastWeek]!)}
              <span>kg lifted</span>
            </div>
          )}
          <WeeklyBars weeks={lift.weeks} values={exercise.weekly_kg} verb="Lifted" unit="kg" format={number} />
        </>
      ) : (
        <>
          <div className="trend-state">
            {lastSession ? change(exercise.sessions) : `No workouts ${span}`}
          </div>
          {lastSession && (
            <div className="trend-value">
              {number(lastSession.kg)}
              <span>kg on {day(lastSession.date)}</span>
            </div>
          )}
          <LineChart
            points={exercise.sessions.map((session) => ({ date: session.date, value: session.kg }))}
            start={lift.weeks[0]}
            end={end}
            joinDays={JOIN_DAYS}
            name="Heaviest"
            format={number}
            unit="kg"
          />
        </>
      )}
      <Sheet open={picking} title="Exercise" onClose={close}>
        <label className="search">
          <Icon of={Search} />
          <input type="search" placeholder="Search exercises" aria-label="Search exercises" value={query}
            onChange={(event) => setQuery(event.target.value)} />
        </label>
        {found.length ? (
          <ul className="date-rows">
            {found.map((item) => (
              <li key={item.id}>
                <button type="button" className="row" aria-current={item.id === exercise.id ? "true" : undefined}
                  onClick={() => { setSelected(item.id); close(); }}>
                  <span>{item.name}</span>
                  <span>{day(item.sessions.at(-1)!.date)} · best {number(Math.max(...item.sessions.map((session) => session.kg)))} kg</span>
                </button>
              </li>
            ))}
          </ul>
        ) : <p className="card-note">No exercise matches “{query.trim()}”.</p>}
      </Sheet>
    </div>
  );
}
