import { BarRows, useRowHover } from "../cards/BarRows";
import { STAGES } from "../cards/Sleep";
import { day } from "../charts/ChartFrame";
import { Duration } from "./BodyTiles";
import { periodLabel } from "../ui/Period";
import { RangeBand } from "../charts/RangeBand";
import { hm, METRICS, number, shiftDate, type BodyChart } from "./groups";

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
  const hover = useRowHover();
  const date = day(chart.latest.date);
  const vitals = VITALS.filter(([key]) => chart.night?.[key] != null);
  if (!vitals.length) return null;
  return (
    <div className="card metric-card">
      <Head title="While you slept" note={date} />
      <dl className="metric-vitals">
        {vitals.map(([key, label, unit]) => {
          const { value, normal, past } = chart.night![key];
          const read = (n: number) => key === "wrist_temperature" ? signed(n, number) : number(n);
          const out = normal && normal.state !== "Normal" ? normal.state : null;
          return (
            <div key={key} {...hover.bind(key)}>
              <dt>
                {label}
                {out && <span><span aria-hidden="true">{out.startsWith("Below") ? "↓" : "↑"} </span>{out}</span>}
              </dt>
              <dd>{read(value)}<span> {unit}</span></dd>
              <RangeBand value={value} low={normal?.low ?? null} high={normal?.high ?? null} past={past} />
              {hover.tip(key, <>
                <b>{label}<i>{read(value)} {unit}</i></b>
                {normal && <span>Your normal<i>{read(normal.low)} – {read(normal.high)}</i></span>}
                {past.length ? <>
                  <span>Past 7 nights</span>
                  <i className="metric-history">{past.map(read).join(" · ")}</i>
                </> : <span>{date}</span>}
              </>)}
            </div>
          );
        })}
      </dl>
      <ul className="metric-key">
        <li><i className="key-normal" />Your normal</li>
        <li><i className="key-past" />Past 7 nights</li>
        <li><i className="key-now" />Last night</li>
      </ul>
    </div>
  );
}

/** Use the same scale for total sleep and its stages. */
export function Compare({ chart, before, format, unit }: { chart: BodyChart; before: string; format: (value: number) => string; unit?: string }) {
  const sleep = chart.key === "sleep_asleep";
  const rows: [string, number | null | undefined, number | null | undefined][] = sleep
    ? [
        ["Time asleep", chart.average.value, chart.previous.value],
        ["Deep", chart.average.stages?.deep, chart.previous.stages?.deep],
        ["REM", chart.average.stages?.rem, chart.previous.stages?.rem],
      ]
    : [[METRICS[chart.key].label, chart.average.value, chart.previous.value]];
  const value = (amount: number) => (sleep ? <Duration hours={amount} /> : <>{format(amount)}{unit && <span> {unit}</span>}</>);
  const change = (amount: number) => (sleep ? signed(amount, minutes) : <>{signed(amount, format)}{unit && <span> {unit}</span>}</>);
  if (chart.previous.value == null) {
    return (
      <div className="card metric-card">
        <Head title="Period averages" />
        <div className="card-note">First reading · {periodLabel(chart.first, chart.first, chart.today)}</div>
        <ul className="rows">
          {rows.map(([label, now]) => now != null && (
            <li className="row" key={label}><span>{label}</span><span>{value(now)}</span></li>
          ))}
          <li className="row"><span>Previous {before}</span><span aria-label="No data">—</span></li>
        </ul>
      </div>
    );
  }
  const current = periodLabel(chart.start, chart.end, chart.today);
  const priorStart = chart.previous.date < chart.first ? chart.first : chart.previous.date;
  const previous = periodLabel(priorStart, shiftDate(chart.start, -1), chart.today);
  const reading = (key: string, dates: string, amount: number | null | undefined) => ({
    key,
    label: dates,
    value: amount == null ? null : Math.max(0, amount),
    text: amount == null ? null : value(amount),
    hover: amount == null ? null : <>
      <b>{dates}</b>
      <span>Average<i>{sleep ? hm(amount) : format(amount)}{!sleep && unit && ` ${unit}`}</i></span>
    </>,
  });
  const max = Math.max(...rows.flatMap(([, now, then]) => [now ?? 0, then ?? 0])) || 1;
  return (
    <div className="card metric-card metric-averages">
      <Head title="Averages" />
      {rows.map(([label, now, then]) => now != null && (
        <div key={label} className="metric-compare">
          <h3>{label}{then != null && <span>{change(now - then)}</span>}</h3>
          <BarRows
            max={max}
            highlight="current"
            missing="—"
            rows={[reading("current", current, now), reading("previous", previous, then)]}
          />
        </div>
      ))}
      <ul className="metric-key">
        <li><i className="key-now" />{current}</li>
        <li><i className="key-past" />{previous}</li>
      </ul>
    </div>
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

/** What the metric is. Open on a computer, closed on a phone. */
export function About({ chart }: { chart: BodyChart }) {
  const info = METRICS[chart.key];
  // "Time asleep" reads "About time asleep". "HRV" and "VO2 max" keep their capitals.
  const name = /^[A-Z][a-z]/.test(info.label) ? info.label[0].toLowerCase() + info.label.slice(1) : info.label;
  return (
    <details className="card metric-card metric-about" open={matchMedia("(min-width: 900px)").matches}>
      <summary className="card-title">About {name}</summary>
      {info.about && <p>{info.about}</p>}
      {chart.normal && <p>The shaded band is your normal range, worked out from your own recent days.</p>}
    </details>
  );
}
