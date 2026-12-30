import { Dumbbell, Heart } from "lucide-react";
import type { components } from "../api";
import { Icon } from "../ui/Icon";
import "./recovery.css";

type Channel = components["schemas"]["Channel"];

/** The part of the day when recovery ends, such as "Ready Thu morning". */
function ready(hours: number) {
  const now = new Date();
  const end = new Date(+now + hours * 3_600_000);
  const part = end.getHours() < 12 ? "morning" : end.getHours() < 17 ? "afternoon" : "evening";
  const day = end.toDateString() === now.toDateString() ? "this" : end.toLocaleDateString(undefined, { weekday: "short" });
  return `Ready ${day} ${part}`;
}

function Ring({ channel }: { channel: Channel }) {
  const { name, percent, hours_left: left } = channel;
  return (
    <div className="recovery-ring">
      <div className="recovery-dial">
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <circle cx="50" cy="50" r="44" />
          {!!percent && <circle cx="50" cy="50" r="44" pathLength={100} strokeDasharray={`${percent} 100`} />}
        </svg>
        <b>{percent == null ? "–" : <>{percent}<span>%</span></>}</b>
      </div>
      <span className="recovery-name"><Icon of={name === "Strength" ? Dumbbell : Heart} size={20} />{name}</span>
      <span className="recovery-ready">{left == null ? "Unknown" : left ? ready(left) : "Recovered"}</span>
    </div>
  );
}

/** How far cardio and strength have recovered and when they are ready. */
export function Recovery({ channels }: { channels: Channel[] }) {
  return (
    <div className="recovery">
      <div className="card-title">Recovery time</div>
      <div className="recovery-rings">
        {channels.map((channel) => <Ring key={channel.name} channel={channel} />)}
      </div>
    </div>
  );
}
