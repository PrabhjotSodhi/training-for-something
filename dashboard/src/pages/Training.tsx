import { Activity, Dumbbell, PersonRunning, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { day } from "../charts/ChartFrame";
import { WeeklyBars } from "../charts/WeeklyBars";
import { getJson } from "../http";
import { AppLogo } from "../ui/AppLogo";
import { Icon } from "../ui/Icon";
import { Cards } from "./Cards";
import "./training.css";
import { useOverview } from "./useOverview";

type Workout = { date: string; family: string; label: string | null; minutes: number | null; km: number | null };
type Training = { weeks: string[]; run_km: number[]; workouts: Workout[] };

const APPS = ["Hevy", "Garmin", "COROS", "Polar"];
const SPORTS: Record<string, LucideIcon> = { run: PersonRunning, strength: Dumbbell };
const km = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

function RunDistance({ weeks, runKm }: { weeks: string[]; runKm: number[] }) {
  return (
    <div className="trend">
      <div className="trend-head">
        <div className="card-title">Running</div>
      </div>
      <div className="trend-state">This week</div>
      <div className="trend-value">
        {km(runKm.at(-1)!)}
        <span>km</span>
      </div>
      <WeeklyBars weeks={weeks} values={runKm} verb="Ran" unit="km" format={km} />
    </div>
  );
}

function RecentWorkouts({ workouts }: { workouts: Workout[] }) {
  return (
    <div className="recent">
      <div className="card-title">Recent workouts</div>
      <ul>
        {workouts.map((workout, index) => (
          <li key={index}>
            <span className="recent-icon">
              <Icon of={SPORTS[workout.family] ?? Activity} size={20} />
            </span>
            <span className="recent-name">{workout.label ?? workout.family}</span>
            <span className="recent-facts">
              {[workout.minutes != null && `${Math.round(workout.minutes)} min`, workout.km != null && `${km(workout.km)} km`].filter(Boolean).join(" · ")}
            </span>
            <span className="recent-date">{day(workout.date)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Training() {
  const state = useOverview();
  const [training, setTraining] = useState<Training>();
  // Read again with each fresh overview, so a sync shows here too. A slower older answer never wins.
  useEffect(() => {
    let gone = false;
    getJson<Training>("/api/training").then((fresh) => !gone && setTraining(fresh), () => undefined);
    return () => {
      gone = true;
    };
  }, [state.overview]);
  const cards = state.overview?.cards;
  const waiting = state.overview?.first_run?.waiting.map((source) => source.app) ?? [];
  // Lifts and sets only show once a workout has arrived, so without either nothing has synced yet.
  const empty = cards && !cards.some((card) => card.type === "lift" || card.type === "sets_by_muscle");
  const more = [];
  if (training?.run_km.some(Boolean)) more.push({ type: "running", node: <RunDistance weeks={training.weeks} runKm={training.run_km} /> });
  if (training?.workouts.length) more.push({ type: "recent", node: <RecentWorkouts workouts={training.workouts} /> });
  return (
    <Cards page="training" {...state} more={more}>
      {empty && (
        <div className="cards">
          <div className="card full training-connect">
            <div className="training-connect-logos">
              {APPS.map((app) => <AppLogo key={app} label={app} />)}
            </div>
            <h2 className="card-title">No workouts yet</h2>
            <p className="card-note">
              {waiting.length ? `Waiting for the first workout from ${waiting.join(" and ")}.` : "Your workouts show here once Hevy, Garmin or another app syncs."}
            </p>
            <a className="button small" href="#settings">Connect an app</a>
          </div>
        </div>
      )}
    </Cards>
  );
}
