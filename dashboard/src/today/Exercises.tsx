import type { WeekProps } from "../cards/Week";
import "./tiles.css";

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

type Exercise = NonNullable<WeekProps["days"][number]["sessions"][number]["exercises"]>[number];

export const distance = (km: number) => (km < 1 ? `${Math.round(km * 1000)} m` : `${number(km)} km`);

/** 90 seconds reads "1 min 30 s". */
export function time(minutes: number) {
  const seconds = Math.round(minutes * 60);
  return [seconds >= 60 && `${Math.floor(seconds / 60)} min`, seconds % 60 > 0 && `${seconds % 60} s`].filter(Boolean).join(" ");
}

const MARKS = { warmup: ["W", "Warm-up set"], dropset: ["D", "Drop set"], failure: ["F", "Failure set"] };

/** One row a set: its type and weight on the left, reps on the right edge. Only numbers this exercise has. */
function SetRows({ name, entries }: Exercise) {
  const has = (key: "weight_kg" | "reps" | "km" | "minutes" | "rpe") => entries.some((entry) => entry[key] != null);
  let count = 0;
  return (
    <table className="exercise-sets" aria-label={name}>
      <tbody>
        {entries.map(({ kind, weight_kg, reps, km, minutes, rpe }, index) => {
          const [mark, meaning] = kind === "normal" ? [String(++count), `Set ${count}`] : MARKS[kind];
          return (
            <tr key={index} data-kind={kind}>
              <th scope="row" aria-label={meaning} title={meaning}><span>{mark}</span></th>
              {has("weight_kg") && <td className="set-weight">{weight_kg != null && <>{number(weight_kg)}<small> kg</small></>}</td>}
              {has("km") && <td>{km != null && distance(km)}</td>}
              {has("minutes") && <td>{minutes != null && time(minutes)}</td>}
              {has("rpe") && <td>{rpe != null && <><small>RPE </small>{number(rpe)}</>}</td>}
              {has("reps") && <td>{reps != null && <>{reps}<small> {reps === 1 ? "rep" : "reps"}</small></>}</td>}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** The working sets of a lift, and its volume when any set has a weight. */
export function totals(exercises: Exercise[]): [string, string, string?][] {
  const volume = exercises.reduce((sum, e) => sum + e.volume_kg, 0);
  const sets = String(exercises.reduce((sum, e) => sum + e.sets, 0));
  return volume > 0 ? [["Sets", sets], ["Volume", number(volume), "kg"]] : [["Sets", sets]];
}

export function ExerciseRows({ exercises }: { exercises: Exercise[] }) {
  return (
    <ul className="rows">
      {exercises.map((exercise, index) => (
        <li key={index} className="row"><div className="row-text"><span>{exercise.name}</span><SetRows {...exercise} /></div></li>
      ))}
    </ul>
  );
}

/** Feed style: totals first, then each exercise. */
export function Exercises({ exercises }: { exercises: Exercise[] }) {
  return (
    <>
      <TileStats stats={[["Exercises", String(exercises.length)], ...totals(exercises)]} />
      <ExerciseRows exercises={exercises} />
    </>
  );
}

export function TileStats({ stats }: { stats: [string, string, string?][] }) {
  return (
    <dl className="tile-stats">
      {stats.map(([name, value, unit]) => (
        <div key={name}><dt>{name}</dt><dd>{value}{unit && <span> {unit}</span>}</dd></div>
      ))}
    </dl>
  );
}
