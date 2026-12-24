import type { WeekProps } from "../cards/Week";
import { dayLabel } from "../ui/MonthGrid";
import "./tiles.css";

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

type Exercise = NonNullable<WeekProps["days"][number]["sessions"][number]["exercises"]>[number];

const effortIn = ({ entries }: Exercise) => entries.some((entry) => entry.rpe != null);
const variedIn = ({ entries }: Exercise) => entries.some((entry) => entry.reps !== entries[0].reps || entry.weight_kg !== entries[0].weight_kg);

/** The change since the workout before a planned one. */
function Since({ kg, last }: { kg: number; last: NonNullable<Exercise["last"]> }) {
  const change = kg - last.kg;
  const day = dayLabel(last.date);
  return change === 0
    ? <span>Same as {day}</span>
    : <span><b>{change > 0 ? "+" : "−"}{number(Math.abs(change))} kg</b> since {day}</span>;
}

/** Sets that are all alike: the name over sets by reps, and the weight over its change. */
function EvenRow({ exercise: { name, sets, reps, weight_kg: kg, last } }: { exercise: Exercise }) {
  return (
    <li className="row exercise">
      <div className="row-text"><span>{name}</span><span>{reps == null ? `${sets} sets` : `${sets} × ${reps}`}</span></div>
      {kg != null && <div className="exercise-weight"><b>{number(kg)}<small> kg</small></b>{last && <Since kg={kg} last={last} />}</div>}
    </li>
  );
}

function SetRows({ exercise }: { exercise: Exercise }) {
  const { entries } = exercise;
  const effort = effortIn(exercise);
  const varied = variedIn(exercise);
  const reps = entries.some((entry) => entry.reps != null);
  const weight = entries.some((entry) => entry.weight_kg != null);
  return (
    <table className="exercise-sets" aria-label={exercise.name}>
      {varied && exercise.volume_kg > 0 && <caption>{number(exercise.volume_kg)} kg total</caption>}
      <thead>
        <tr>
          <th>Set</th>
          {reps && <th>Reps</th>}
          {weight && <th>kg</th>}
          {effort && <th>Effort / 10</th>}
        </tr>
      </thead>
      <tbody>
        {entries.map((entry, index) => (
          <tr key={index}>
            <td>{index + 1}</td>
            {reps && <td>{entry.reps ?? "—"}</td>}
            {weight && <td>{entry.weight_kg == null ? "—" : number(entry.weight_kg)}</td>}
            {effort && <td>{entry.rpe == null ? "—" : number(entry.rpe)}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The sets of a lift, and its volume when any set has a weight. */
export function totals(exercises: Exercise[]): [string, string, string?][] {
  const volume = exercises.reduce((sum, e) => sum + (e.volume_kg ?? 0), 0);
  const sets = String(exercises.reduce((sum, e) => sum + e.sets, 0));
  return volume > 0 ? [["Sets", sets], ["Volume", number(volume), "kg"]] : [["Sets", sets]];
}

export function ExerciseRows({ exercises }: { exercises: Exercise[] }) {
  return (
    <ul className="rows">
      {exercises.map((exercise, index) => {
        const key = `${index}-${exercise.name}`;
        if (!effortIn(exercise) && !variedIn(exercise)) return <EvenRow key={key} exercise={exercise} />;
        return <li key={key} className="row"><div className="row-text"><span>{exercise.name}</span><SetRows exercise={exercise} /></div></li>;
      })}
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
