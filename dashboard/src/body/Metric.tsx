import { useEffect, useState } from "react";
import { STAGES } from "../cards/Sleep";
import { day } from "../charts/ChartFrame";
import { LineChart } from "../charts/LineChart";
import { getJson } from "../http";
import { Sheet } from "../ui/Sheet";
import { Bars } from "./Bars";
import { hm, METRICS, number, shiftDate, spanDays, unitOf, type BodyChart, type BodyPoint } from "./groups";
import { About, Compare, LastNight, NightVitals, Weekday } from "./MetricCards";
import { Chevron } from "../ui/MonthGrid";
import { RangeCalendar } from "./RangeCalendar";
import { useGlide } from "../ui/glide";
import "../cards/sleep.css";
import "../today/tiles.css";
import "./body.css";

const RANGES = ["W", "M", "6M", "Y"] as const;
type Range = (typeof RANGES)[number];
const RANGE_NAMES: Record<Range, string> = { W: "Week", M: "Month", "6M": "6 months", Y: "Year" };
const STAGE_NAMES: Record<string, string> = { deep: "Deep", core: "Core", rem: "REM" };

/** One metric's full chart, opened from its Body tile at #body/<metric>. */
export function Metric() {
  const key = location.hash.slice("#body/".length);
  const info = METRICS[key];
  const [range, setRange] = useState<Range>(info?.kind === "line" ? "M" : "W");
  const [end, setEnd] = useState<string>();
  const [start, setStart] = useState<string>();
  const [picking, setPicking] = useState(false);
  const [chart, setChart] = useState<BodyChart>();
  const [error, setError] = useState("");
  const ranges = useGlide<HTMLDivElement>(start ? -1 : RANGES.indexOf(range));

  useEffect(() => {
    if (!info?.kind) return;
    const abort = new AbortController();
    const query = new URLSearchParams({ range });
    if (end) query.set("end", end);
    if (start) query.set("start", start);
    getJson<BodyChart>(`/api/body/${key}?${query}`, { signal: abort.signal }).then(
      (fresh) => { setChart(fresh); setError(""); },
      (reason: Error) => { if (!abort.signal.aborted) setError(reason.message); },
    );
    return () => abort.abort();
  }, [key, info, range, end, start]);

  if (!info?.kind) return <a href="#body">Return to Body</a>;
  const unit = chart && (info.kind === "stack" ? "min" : unitOf(chart.unit));
  const format = (value: number) => (info.kind === "stack" ? hm(value) : number(value));
  const shown = chart?.points.filter((point) => point.value != null) ?? [];
  const length = chart ? spanDays(chart.start, chart.end) : 0;
  const endLabel = chart && chart.end !== chart.today ? day(chart.end) : undefined;

  /** Moves the range back or forward by its own length, never past today. */
  function step(chart: BodyChart, forward: boolean) {
    const moved = forward ? shiftDate(chart.end, length) : shiftDate(chart.start, -1);
    const last = moved > chart.today ? chart.today : moved;
    setEnd(last);
    if (start) setStart(shiftDate(last, 1 - length));
  }

  return (
    <section className="metric">
      <header className="metric-head">
        <h1>{info.label}</h1>
        <div className="metric-controls">
          <div ref={ranges} className="metric-ranges" role="group" aria-label="Range" data-snap>
            <span className="glider" />
            {RANGES.map((choice) => (
              <button key={choice} data-glide type="button" aria-pressed={!start && choice === range} aria-label={RANGE_NAMES[choice]}
                onClick={() => { setRange(choice); setStart(undefined); }}>{choice}</button>
            ))}
          </div>
          {chart && (
            <div className="metric-step">
              <button type="button" className="metric-arrow" aria-label="Earlier" disabled={chart.start <= chart.first}
                onClick={() => step(chart, false)}><Chevron /></button>
              <button type="button" className="metric-dates" onClick={() => setPicking(true)}>
                {period(chart.start, chart.end, chart.today)}
              </button>
              <button type="button" className="metric-arrow" aria-label="Later" disabled={chart.end >= chart.today}
                onClick={() => step(chart, true)}><Chevron next /></button>
            </div>
          )}
        </div>
      </header>
      {error && <p className="error">The page cannot reach TFS: {error}</p>}
      {chart && (
        <div className="metric-layout">
          <div className="metric-column">
            <div className="metric-hero">
              <div>
                <p className="metric-key">{when(chart.latest.date, chart.today, info.kind === "stack")}</p>
                <div className="tile-value">
                  {format(chart.latest.value!)}
                  {unit && <span> {unit}</span>}
                </div>
                {chart.normal && <p className="metric-state">{chart.normal.state}</p>}
              </div>
              <Side chart={chart} format={format} unit={unit} />
            </div>
            <div className={`card metric-chart${info.kind === "stack" ? " sleep" : ""}`}>
              {info.kind === "line" ? (
                <LineChart
                  // The normal band comes from recent days, so it is not drawn across months.
                  points={length > 30 ? chart.points : chart.points.map((point) => ({ ...point, low: chart.normal?.low, high: chart.normal?.high }))}
                  start={chart.points[0].date}
                  end={chart.end}
                  joinDays={length <= 30 ? 7 : 14}
                  name={info.label}
                  format={number}
                  unit={unit}
                  height={240}
                  endLabel={endLabel}
                />
              ) : (
                <Bars kind={info.kind} points={chart.points} name={info.label} format={format} height={240} endLabel={endLabel} />
              )}
              {info.kind === "stack" && (
                <ul className="body-key metric-key-row">
                  {STAGES.map((name) => <li key={name}><i className={`part-${name}`} />{STAGE_NAMES[name] ?? "Awake"}</li>)}
                </ul>
              )}
            </div>
            {info.kind === "stack" ? (
              <>
                <LastNight chart={chart} title={when(chart.latest.date, chart.today, true)} />
                <NightVitals chart={chart} />
              </>
            ) : (
              shown.length > 0 && <Stats points={shown} average={chart.average.value!} kind={info.kind} format={format} unit={unit} />
            )}
          </div>
          <div className="metric-column">
            {chart.previous.value != null && chart.average.value != null && (
              <Compare chart={chart} before={start ? `${length} days` : RANGE_NAMES[range].toLowerCase()} format={format} unit={unit} />
            )}
            {/* Under two weeks, each weekday is a single day the chart already shows. */}
            {chart.weekdays && chart.average.value != null && length >= 14 && <Weekday chart={chart} unit={unit} />}
            <About chart={chart} />
          </div>
        </div>
      )}
      {chart && (
        <Sheet open={picking} title="Custom dates" onClose={() => setPicking(false)}>
          <RangeCalendar
            key={chart.start + chart.end}
            first={chart.first}
            today={chart.today}
            start={chart.start}
            end={chart.end}
            onPick={(from, to) => { setStart(from); setEnd(to); setPicking(false); }}
          />
        </Sheet>
      )}
    </section>
  );
}

/** "6 Nov – 5 Dec", with years when the range crosses a year or is not this year. */
function period(start: string, end: string, today: string) {
  const years = start.slice(0, 4) !== end.slice(0, 4) || end.slice(0, 4) !== today.slice(0, 4);
  const label = (date: string) =>
    new Date(`${date}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", ...(years && { year: "numeric" }) });
  return start === end ? label(end) : `${label(start)} – ${label(end)}`;
}

/** Today, Yesterday or the date. A night reads Last night. */
function when(date: string, today: string, night: boolean) {
  const days = Math.round((Date.parse(`${today}T00:00`) - Date.parse(`${date}T00:00`)) / 86_400_000);
  if (days === 0) return night ? "Last night" : "Today";
  if (days === 1) return "Yesterday";
  return day(date);
}

/** The right side of the hero: the normal range, the range of the readings, or the average. */
function Side({ chart, format, unit }: { chart: BodyChart; format: (value: number) => string; unit?: string }) {
  const shown = chart.points.filter((point) => point.value != null);
  if (!shown.length && !chart.normal) return null;
  const [label, text] = chart.normal
    ? ["Normal range", `${format(chart.normal.low)}–${format(chart.normal.high)}`]
    : chart.key === "heart_rate"
      ? ["Range", `${format(Math.min(...shown.map((p) => p.low!)))}–${format(Math.max(...shown.map((p) => p.high!)))}`]
      : ["Average", format(chart.average.value!)];
  return (
    <div className="metric-side">
      <p className="metric-key">{label}</p>
      <b>{text}{unit && ` ${unit}`}</b>
    </div>
  );
}

function Stats({ points, average, kind, format, unit }: { points: BodyPoint[]; average: number; kind: string; format: (value: number) => string; unit?: string }) {
  const values = points.map((point) => point.value!);
  const stats: [string, number][] = [
    ["Average", average],
    ["Lowest", kind === "range" ? Math.min(...points.map((point) => point.low!)) : Math.min(...values)],
    ["Highest", kind === "range" ? Math.max(...points.map((point) => point.high!)) : Math.max(...values)],
  ];
  return (
    <dl className="metric-stats">
      {stats.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{format(value)}{unit && <span> {unit}</span>}</dd>
        </div>
      ))}
    </dl>
  );
}
