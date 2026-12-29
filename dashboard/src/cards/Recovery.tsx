import { Dumbbell, Heart } from "lucide-react";
import type { components } from "../api";
import { Icon } from "../ui/Icon";
import "./recovery.css";

type Channel = components["schemas"]["Channel"];

const HOUR = 3_600_000;

function left({ low_h: low, high_h: high }: Channel) {
  if (high == null || low == null) return "Unknown";
  if (!high) return "Recovered";
  if (low === high) return <>{high}<span> h</span></>;
  return low ? <>{low}<span> to </span>{high}<span> h</span></> : <><span>Up to </span>{high}<span> h</span></>;
}

/** Hours until cardio and strength have faded, each a range on one shared timeline from now. */
export function Recovery({ channels }: { channels: Channel[] }) {
  const now = new Date();
  const longest = Math.max(...channels.map((channel) => channel.high_h ?? 0));
  const span = Math.max(24, longest * 1.05);
  const at = (hours: number) => `${(hours / span) * 100}%`;
  // Midnights split the timeline into days.
  const days: number[] = [];
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  for (let hours = (+midnight - +now) / HOUR; hours < span; hours += 24) days.push(hours);
  const name = (hours: number) => new Date(+now + (hours + 1) * HOUR).toLocaleDateString(undefined, { weekday: "short" });
  return (
    <div className="recovery">
      <div className="card-title">Recovery time</div>
      {channels.map((channel) => (
        <div className="recovery-row" key={channel.name}>
          <span className="row-icon"><Icon of={channel.name === "Strength" ? Dumbbell : Heart} size={20} /></span>
          <span className="row-text">
            <span>{channel.name}</span>
            <span>{channel.session ?? "Workout"}, {new Date(channel.ended).toLocaleDateString(undefined, { weekday: "long" })}</span>
          </span>
          <b className="recovery-left">{left(channel)}</b>
          {longest > 0 && (
            <div className="recovery-track" aria-hidden="true">
              <i style={{ width: at(channel.high_h ?? 0) }} />
              <i style={{ width: at(channel.low_h ?? 0) }} />
              {days.map((hours) => <u key={hours} style={{ left: at(hours) }} />)}
            </div>
          )}
        </div>
      ))}
      {longest > 0 && (
        <div className="recovery-days" aria-hidden="true">
          <span>Now</span>
          {days.map((hours) => hours / span > 0.12 && hours / span < 0.92 && <span key={hours} style={{ left: at(hours) }}>{name(hours)}</span>)}
        </div>
      )}
    </div>
  );
}
