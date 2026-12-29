import { Dumbbell, PersonRunning } from "lucide-react";
import type { components } from "../api";
import { hm } from "../body/groups";
import { day } from "../charts/ChartFrame";
import { Icon } from "../ui/Icon";
import "./records.css";

type Record = components["schemas"]["Record"];

const DAYS_NEW = 14;
const size = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

/** Minutes as 25:36, or 1:40:05 from an hour. */
function clock(minutes: number) {
  const total = Math.round(minutes * 60);
  const [h, m, s] = [Math.floor(total / 3600), Math.floor(total / 60) % 60, String(total % 60).padStart(2, "0")];
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

function parts(record: Record): [string, string, string] {
  if (record.kind === "lift") {
    const most = record.max_kg != null && record.reps! > 1 ? `, about ${Math.round(record.max_kg)} kg for 1 rep` : "";
    return [size(record.kg!), " kg", `${record.reps} ${record.reps === 1 ? "rep" : "reps"}${most}`];
  }
  return record.longest ? [size(record.km!), " km", hm(record.minutes! / 60)] : [clock(record.minutes!), "", `${size(record.km!)} km`];
}

/** The person's best lifts and runs. Each opens the workout it came from. */
export function Records({ records, today }: { records: Record[]; today: string }) {
  return (
    <div className="records">
      <div className="card-title">Personal records</div>
      <ul className="rows">
        {records.map((record) => {
          const [value, unit, note] = parts(record);
          const fresh = Date.parse(today) - Date.parse(record.date) < DAYS_NEW * 86_400_000;
          return (
            <li key={record.name}>
              <a className="row" href={`#training/${encodeURIComponent(record.workout_id)}`}>
                <span className="row-icon"><Icon of={record.kind === "lift" ? Dumbbell : PersonRunning} size={20} /></span>
                <span className="row-text">
                  <span>{record.name}</span>
                  <span>{note}</span>
                </span>
                <span className="records-value">
                  <b>{value}<small>{unit}</small></b>
                  <span>{fresh && <em>New </em>}{day(record.date)}</span>
                </span>
              </a>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
