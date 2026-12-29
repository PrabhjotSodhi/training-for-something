import type { components } from "../api";
import { BarRows } from "./BarRows";
import "./recovery.css";

type Channel = components["schemas"]["Channel"];

const range = ({ low_h: low, high_h: high }: Channel) => (low === high ? `${high}` : `${low} to ${high}`);

/** Hours until cardio and strength have faded. The solid part is the shortest likely time, the light part the longest. */
export function Recovery({ channels }: { channels: Channel[] }) {
  const longest = channels.reduce((a, b) => ((b.high_h ?? 0) > (a.high_h ?? 0) ? b : a));
  return (
    <div className="recovery">
      <div className="card-title">Recovery time</div>
      <div className="card-headline big-number">{longest.high_h ? <>{range(longest)}<span> h</span></> : "Recovered"}</div>
      {channels.some((channel) => channel.high_h !== 0) && <BarRows
        rows={channels.map((channel) => ({
          key: channel.name,
          label: channel.name,
          value: channel.high_h,
          text: channel.high_h ? `${range(channel)} h` : "Recovered",
          parts: channel.high_h ? [{ name: "sure", value: channel.low_h! }, { name: "likely", value: channel.high_h - channel.low_h! }] : [],
          hover: <><b>{channel.session ?? "Workout"}</b><span>Ended<i>{new Date(channel.ended).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}</i></span></>,
        }))}
        max={Math.max(24, longest.high_h ?? 0)}
        missing="Unknown"
      />}
    </div>
  );
}
