import type { ReactNode } from "react";
import { useRowHover } from "../cards/BarRows";
import { STAGES } from "../cards/Sleep";
import { day } from "../charts/ChartFrame";
import { Duration } from "./BodyTiles";
import { periodLabel } from "../ui/Period";
import { RangeBand } from "../charts/RangeBand";
import { hm, METRICS, number, shiftDate, spanDays, type BodyChart } from "./groups";

const STAGE_NAMES: Record<string, string> = { deep: "Deep", core: "Core", rem: "REM", awake: "Awake" };
const VITALS = [
  ["hrv_sdnn", "HRV", "ms"],
  ["hrv_rmssd", "HRV", "ms"],
  ["resting_hr", "Resting HR", "bpm"],
  ["respiratory_rate", "Respiratory", "br/min"],
  ["wrist_temperature", "Wrist temp", "°C"],
  ["blood_oxygen", "Blood oxygen", "%"],
  ["breathing_disturbances", "Breathing", "/h"],
] as const;
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export const signed = (value: number, format: (value: number) => string) =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${format(Math.abs(value))}`;
const minutes = (hours: number) => `${Math.round(hours * 60)} min`;

export function Head({ title, note }: { title: string; note?: string }) {
  return (
    <div className="metric-card-head">
      <h2 className="card-title">{title}</h2>
      {note && <span className="card-note">{note}</span>}
    </div>
  );
}

/** The latest night of the range: how long each stage lasted. */
export function LastNight({ chart, title }: { chart: BodyChart; title: string }) {
  const stages = chart.latest.stages ?? {};
  const shown = STAGES.filter((name) => stages[name]);
  const date = day(chart.latest.date);
  return (
    <div className="card metric-card sleep">
      <Head title={title} note={title === date ? undefined : date} />
      <div className="tile-stages" aria-hidden="true">
        {shown.map((name) => <i key={name} className={`part-${name}`} style={{ flexGrow: stages[name] }} />)}
      </div>
      <dl className="metric-stats metric-stages">
        {shown.map((name) => (
          <div key={name}>
            <dt><i className={`part-${name}`} />{STAGE_NAMES[name]}</dt>
            <dd>{name === "awake" ? <>{Math.round(stages[name] * 60)}<span> min</span></> : <Duration hours={stages[name]} />}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/** What the watch read during the latest night, each on a strip with your normal and the 7 nights before.
 * The state shows only outside normal. */
export function NightVitals({ chart }: { chart: BodyChart }) {
  const date = day(chart.latest.date);
  const vitals = VITALS.filter(([key]) => chart.night?.[key] != null);
  if (!vitals.length) return null;
  return (
    <div className="card metric-card">
      <Head title="While you slept" note={date} />
      <dl className="metric-vitals">
        {vitals.map(([key, label, unit]) => {
          const { value, normal, past, past_dates } = chart.night![key];
          const read = (n: number) => key === "wrist_temperature" ? signed(n, number) : number(n);
          const out = normal && normal.state !== "Normal" ? normal.state : null;
          return (
            <div key={key}>
              <dt>
                {label}
                {out && <span><span aria-hidden="true">{out.startsWith("Below") ? "↓" : "↑"} </span>{out}</span>}
              </dt>
              <dd>{read(value)}<span> {unit}</span></dd>
              <RangeBand value={value} low={normal?.low ?? null} high={normal?.high ?? null} past={past}
                reading={(amount) => {
                  const count = past.filter((n) => n === amount).length;
                  const recorded = past_dates?.[past.indexOf(amount)];
                  const when = amount === value ? date : count > 1 ? `${count} nights` : recorded ? day(recorded) : "Past week";
                  return `${when} · ${read(amount)} ${unit}`;
                }}
              />
            </div>
          );
        })}
      </dl>
      <ul className="metric-key">
        <li><i className="key-normal" />Your normal</li>
        <li><i className="key-past" />Past 7 nights</li>
        <li><i className="key-now" />{chart.latest.date === chart.today ? "Last night" : date}</li>
      </ul>
    </div>
  );
}

/** Name every number by its window: "Last 30 days" ends today, a past period uses its dates. */
function windows(chart: BodyChart, days: number) {
  if (chart.end === chart.today) return [`Last ${days} days`, `${days} days before`];
  const priorStart = chart.previous.date < chart.first ? chart.first : chart.previous.date;
  return [periodLabel(chart.start, chart.end, chart.today), periodLabel(priorStart, shiftDate(chart.start, -1), chart.today)];
}

function Rows({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <ul className="rows">
      {rows.map(([label, text]) => <li className="row" key={label}><span>{label}</span><span>{text}</span></li>)}
    </ul>
  );
}

/** The period's average beside the one before it, then the spread in its own card. */
export function Compare({ chart, format, unit }: { chart: BodyChart; format: (value: number) => string; unit?: string }) {
  const sleep = chart.key === "sleep_asleep";
  const value = (amount: number) => (sleep ? <Duration hours={amount} /> : <>{format(amount)}{unit && <span> {unit}</span>}</>);
  const days = spanDays(chart.start, chart.end);
  const [current, previous] = windows(chart, days);
  const now = chart.average.value!;
  const then = chart.previous.value;
  const averages: [string, ReactNode][] = [[current, value(now)]];
  if (then != null) {
    averages.push([previous, value(then)]);
    averages.push(["Change", sleep ? signed(now - then, minutes) : <>{signed(now - then, format)}{unit && <span> {unit}</span>}</>]);
  } else {
    averages.push([previous, <span aria-label="No data">—</span>]);
  }
  if (sleep) {
    for (const stage of ["deep", "rem"] as const) {
      const hours = chart.average.stages?.[stage];
      if (hours != null) averages.push([`${STAGE_NAMES[stage]}, ${current.toLowerCase()}`, value(hours)]);
    }
  }
  const shown = chart.points.filter((point) => point.value != null);
  const step = shown.length > 1 ? spanDays(shown[0].date, shown[1].date) - 1 : 1;
  const unitName = chart.key === "heart_rate" ? "reading" : step >= 7 ? "week" : sleep ? "night" : "day";
  const spread: [string, ReactNode][] = shown.length
    ? [
        [`Lowest ${unitName}`, value(Math.min(...shown.map((point) => point.low ?? point.value!)))],
        [`Highest ${unitName}`, value(Math.max(...shown.map((point) => point.high ?? point.value!)))],
      ]
    : [];
  if (chart.normal) {
    spread.push(["Your normal", <>{format(chart.normal.low)}–{format(chart.normal.high)}{unit && <span> {unit}</span>}</>]);
  }
  return (
    <>
      <div className="card metric-card">
        <Head title="Average" />
        <Rows rows={averages} />
      </div>
      {spread.length > 0 && (
        <div className="card metric-card">
          <Head title="Range" note={current} />
          <Rows rows={spread} />
        </div>
      )}
    </>
  );
}

/** Each weekday against the range's average, one row a day. The best day is in goal colour. */
export function Weekday({ chart, unit }: { chart: BodyChart; unit?: string }) {
  const hover = useRowHover();
  const average = chart.average.value!;
  const sleep = chart.key === "sleep_asleep";
  const rows = DAYS.map((name, index) => {
    const mean = chart.weekdays![index];
    return { name, mean, change: mean == null ? null : Math.round((mean - average) * (sleep ? 60 : 1)) };
  });
  const changes = rows.flatMap((row) => (row.change == null ? [] : [row.change]));
  const best = Math.max(...changes);
  const widest = Math.max(...changes.map(Math.abs), 1);
  const label = (change: number) => `${signed(change, number)}${sleep ? " min" : ""}`;
  return (
    <div className="card metric-card">
      <Head title="By weekday" note={`Average ${sleep ? hm(average) : number(average)}${!sleep && unit ? ` ${unit}` : ""}`} />
      <ul className="metric-weekdays">
        {rows.map(({ name, mean, change }) => (
          <li key={name} {...(mean != null ? hover.bind(name) : {})}>
            <span>{name}</span>
            <div className="metric-track">
              {change != null && (
                <i
                  className={change === best ? "is-best" : change >= 0 ? "is-above" : "is-below"}
                  style={{ [change >= 0 ? "left" : "right"]: "50%", width: `${(Math.abs(change) / widest) * 50}%` }}
                />
              )}
            </div>
            <b>{change == null ? "No data" : label(change)}</b>
            {mean != null && change != null && hover.tip(name, <>
              <b>{name}<i>{sleep ? hm(mean) : number(mean)}{!sleep && unit && ` ${unit}`}</i></b>
              <span>From average<i>{label(change)}{!sleep && unit && ` ${unit}`}</i></span>
            </>)}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Keep the explanation visible at every width. */
export function About({ chart }: { chart: BodyChart }) {
  const info = METRICS[chart.key];
  // "Time asleep" reads "About time asleep". "HRV" and "VO2 max" keep their capitals.
  const name = /^[A-Z][a-z]/.test(info.label) ? info.label[0].toLowerCase() + info.label.slice(1) : info.label;
  return (
    <section className="card metric-card metric-about">
      <Head title={`About ${name}`} />
      {info.about && <p>{info.about}</p>}
      {chart.normal && <p>The shaded band is your normal range, worked out from your own recent days.</p>}
    </section>
  );
}
