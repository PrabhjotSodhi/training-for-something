import { useEffect, useState } from "react";
import { STAGES } from "../cards/Sleep";
import { day } from "../charts/ChartFrame";
import { LineChart } from "../charts/LineChart";
import { getJson } from "../http";
import { datesOf, PeriodSwitch, spanName, usePeriod, type Period } from "../ui/Period";
import { Bars, HeartChart } from "./Bars";
import { hm, METRICS, number, spanDays, unitOf, type BodyChart, type BodyPoint } from "./groups";
import { About, Compare, LastNight, NightVitals, Weekday } from "./MetricCards";
import "../cards/sleep.css";
import "../today/tiles.css";
import "./body.css";

const STAGE_NAMES: Record<string, string> = { deep: "Deep", core: "Core", rem: "REM" };

/** One metric's full chart, opened from its Body tile at #body/<metric>. */
export function Metric() {
  const key = location.hash.slice("#body/".length);
  const info = METRICS[key];
  // The chart keeps the dates it answers, so the page knows while the next one loads.
  const [answer, setAnswer] = useState<{ chart: BodyChart; dates: string }>();
  const chart = answer?.chart;
  const [error, setError] = useState("");
  // The period picked on Body carries over, so opening a tile keeps its range.
  const [picked, setPeriod] = usePeriod();
  // Today has no chart of its own, so a metric opens on a month.
  const period: Period = "latest" in picked ? { range: "1M" } : picked;
  const today = chart?.today ?? new Date().toLocaleDateString("en-CA");
  const { start, end } = datesOf(period, today);

  useEffect(() => {
    if (!info?.kind) return;
    setError("");
    const abort = new AbortController();
    const query = new URLSearchParams({ start, end });
    getJson<BodyChart>(`/api/body/${key}?${query}`, { signal: abort.signal }).then(
      (fresh) => { setAnswer({ chart: fresh, dates: `${start} ${end}` }); setError(""); },
      (reason: Error) => { if (!abort.signal.aborted) setError(reason.message); },
    );
    return () => abort.abort();
  }, [key, info, end, start]);

  if (!info?.kind) return <a href="#body">Return to Body</a>;
  const unit = chart && (info.kind === "stack" ? "min" : unitOf(chart.unit));
  const format = (value: number) => (info.kind === "stack" ? hm(value) : number(value));
  const shown = chart?.points.filter((point) => point.value != null) ?? [];
  const length = chart ? spanDays(chart.start, chart.end) : 0;
  const endLabel = chart && chart.end !== chart.today ? day(chart.end) : undefined;
  const refreshing = !error && answer?.dates !== `${start} ${end}`;

  return (
    <section className="metric">
      <header className="metric-head">
        <h1>{info.label}</h1>
        <PeriodSwitch busy={refreshing} period={period} today={today} first={chart?.first} offerToday={false} onPick={setPeriod} />
      </header>
      {error && <p className="error">{error}</p>}
      {chart && !error && (
        <div className={`grid metric-layout${refreshing ? " refreshing" : ""}`} aria-busy={refreshing}>
          <div className="metric-column span-2">
            {info.kind === "range" ? (
              <HeartChart key={answer.dates} chart={chart} endLabel={endLabel} />
            ) : (
              <>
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
                  shown.length > 0 && <Stats points={shown} average={chart.average.value!} format={format} unit={unit} />
                )}
              </>
            )}
          </div>
          <div className="metric-column">
            {chart.average.value != null && (info.kind !== "range" || chart.previous.value != null) && (
              <Compare chart={chart} before={spanName(length)} format={format} unit={unit} />
            )}
            {/* Under two weeks, each weekday is a single day the chart already shows. */}
            {chart.weekdays && chart.average.value != null && length >= 14 && <Weekday chart={chart} unit={unit} />}
            <About chart={chart} />
          </div>
        </div>
      )}
    </section>
  );
}

/** Today, Yesterday or the date. A night reads Last night. */
function when(date: string, today: string, night: boolean) {
  const days = Math.round((Date.parse(`${today}T00:00`) - Date.parse(`${date}T00:00`)) / 86_400_000);
  if (days === 0) return night ? "Last night" : "Today";
  if (days === 1) return "Yesterday";
  return day(date);
}

/** The right side of the hero: the normal range or the average. */
function Side({ chart, format, unit }: { chart: BodyChart; format: (value: number) => string; unit?: string }) {
  const shown = chart.points.filter((point) => point.value != null);
  if (!shown.length && !chart.normal) return null;
  const [label, text] = chart.normal
    ? ["Normal range", `${format(chart.normal.low)}–${format(chart.normal.high)}`]
    : ["Average", format(chart.average.value!)];
  return (
    <div className="metric-side">
      <p className="metric-key">{label}</p>
      <b>{text}{unit && ` ${unit}`}</b>
    </div>
  );
}

function Stats({ points, average, format, unit }: { points: BodyPoint[]; average: number; format: (value: number) => string; unit?: string }) {
  const values = points.map((point) => point.value!);
  const stats: [string, number][] = [
    ["Average", average],
    ["Lowest", Math.min(...values)],
    ["Highest", Math.max(...values)],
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
