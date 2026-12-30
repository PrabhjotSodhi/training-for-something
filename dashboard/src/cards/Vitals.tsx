import { Droplet, Heart, Moon, Thermometer, Activity, Wind, type LucideIcon } from "lucide-react";
import type { components } from "../api";
import { hm, number, unitOf } from "../body/groups";
import { day } from "../charts/ChartFrame";
import { Icon } from "../ui/Icon";
import "./vitals.css";

type Reading = components["schemas"]["Vital"];

const SHOWN: Record<string, [string, LucideIcon]> = {
  sleep_asleep: ["Sleep", Moon],
  hrv_sdnn: ["HRV", Activity],
  hrv_rmssd: ["HRV", Activity],
  resting_hr: ["Heart", Heart],
  respiratory_rate: ["Breath", Wind],
  blood_oxygen: ["Oxygen", Droplet],
  wrist_temperature: ["Temp", Thermometer],
};

/** A short reading for a narrow column. Wrist temperature is a change, so it always carries its sign. */
function reading(key: string, value: number) {
  if (key === "sleep_asleep") return hm(value).replace(" h ", ":");
  if (key === "blood_oxygen") return `${Math.round(value)}%`;
  if (key !== "wrist_temperature") return number(value);
  const size = Math.abs(value).toFixed(1);
  return `${size === "0.0" ? "" : value < 0 ? "−" : "+"}${size}°`;
}

/** How far down the chart a reading sits. The normal band is the middle half, and far readings stop at the edge. */
function place({ value, normal }: Reading) {
  const middle = (normal!.low + normal!.high) / 2, half = (normal!.high - normal!.low) / 2 || 1;
  return `${50 - Math.max(-1.8, Math.min(1.8, (value - middle) / half)) * 25}%`;
}

/** Last night's readings side by side, each against the person's own normal band. */
export function Vitals({ date, readings }: components["schemas"]["Vitals"]) {
  const known = readings.filter((each) => each.normal);
  const out = known.filter((each) => each.normal!.state !== "Normal").length;
  return (
    <div className="vitals">
      <div className="trend-head">
        <div className="card-title">Overnight</div>
        <span className="card-note">{day(date)}</span>
      </div>
      <div className="card-headline big-number">
        {!known.length ? "No normal yet" : !out ? "Normal" : <>{out}<span> outside normal</span></>}
      </div>
      <div className="vitals-plot">
        <div className="vitals-band" aria-hidden="true" />
        {readings.map((each) => {
          const [name, icon] = SHOWN[each.key];
          const state = each.normal?.state;
          const text = reading(each.key, each.value);
          const unit = /[%°:]/.test(text) ? "" : ` ${unitOf(each.unit)}`;
          return (
            <a key={each.key} href={`#body/${each.key}`} aria-label={`${name}, ${text}${unit}${state ? `, ${state.toLowerCase()}` : ""}`}>
              <span className="vitals-line">
                {state && <i style={{ top: place(each) }} data-out={state === "Normal" ? undefined : ""} />}
              </span>
              <Icon of={icon} />
              <span>{name}</span>
              <b>{text}</b>
            </a>
          );
        })}
      </div>
    </div>
  );
}
