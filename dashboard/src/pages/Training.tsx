import { AppLogo } from "../ui/AppLogo";
import { Cards } from "./Cards";
import "./training.css";
import { useOverview } from "./useOverview";

const APPS = ["Hevy", "Garmin", "COROS", "Polar"];

export function Training() {
  const state = useOverview();
  const cards = state.overview?.cards;
  const waiting = state.overview?.first_run?.waiting.map((source) => source.app) ?? [];
  // Lifts and sets only show once a workout has arrived, so without either nothing has synced yet.
  const empty = cards && !cards.some((card) => card.type === "lift" || card.type === "sets_by_muscle");
  return (
    <Cards page="training" {...state}>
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
