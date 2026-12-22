import type { WeekProps } from "../cards/Week";
import "./tiles.css";

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

type WorkingSet = { reps: number | null; weight_kg: number | null; rpe: number | null };
type Exercise = NonNullable<WeekProps["days"][number]["sessions"][number]["exercises"]>[number] & { entries?: WorkingSet[] };

/** Show the total when a single rep count and weight cannot describe every set. */
function sets({ sets, reps, weight_kg, volume_kg }: Exercise) {
  const size = reps == null ? (sets === 1 ? "1 set" : `${sets} sets`) : `${sets} × ${reps}`;
  const label = weight_kg == null ? size : `${size} at ${number(weight_kg)} kg`;
  return (reps == null || weight_kg == null) && volume_kg > 0 ? `${label} · ${number(volume_kg)} kg total` : label;
}

function SetRows({ exercise }: { exercise: Exercise }) {
  const { entries } = exercise;
  const effort = entries?.some((entry) => entry.rpe != null);
  const varied = entries?.some((entry) => entry.reps !== entries[0].reps || entry.weight_kg !== entries[0].weight_kg);
  if (!entries?.length || (!varied && !effort)) {
    return <span>{sets(exercise)}</span>;
  }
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

/** Feed style: totals first, then each exercise, or only the first `shown`. */
export function Exercises({ exercises, shown = exercises.length }: { exercises: Exercise[]; shown?: number }) {
  const volume = exercises.reduce((sum, e) => sum + (e.volume_kg ?? 0), 0);
  const stats: [string, string, string?][] = [["Exercises", String(exercises.length)], ["Sets", String(exercises.reduce((sum, e) => sum + e.sets, 0))]];
  if (volume > 0) stats.push(["Volume", number(volume), "kg"]);
  return (
    <>
      <TileStats stats={stats} />
      <ul className="rows">
        {exercises.slice(0, shown).map((exercise, index) => (
          <li key={`${index}-${exercise.name}`} className="row">
            <div className="row-text"><span>{exercise.name}</span><SetRows exercise={exercise} /></div>
          </li>
        ))}
      </ul>
      {exercises.length > shown && <div className="tile-more">{exercises.length - shown} more</div>}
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
