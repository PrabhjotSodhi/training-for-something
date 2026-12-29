import { useEffect, useState } from "react";
import { BarRows, useRowHover } from "../cards/BarRows";
import { day } from "../charts/ChartFrame";
import { LineChart } from "../charts/LineChart";
import { getJson } from "../http";
import { keepsData, LoadError, useBack } from "../ui/Reach";
import { datesOf, PeriodSwitch, usePeriod, type Period } from "../ui/Period";
import { Bars } from "./Bars";
import { hm, METRICS, number, spanDays, unitOf, type BodyChart, type Kind } from "./groups";
import { AddBirthYear, ForAge } from "./ForAge";
import { Head, signed } from "./MetricCards";
import { short, SleepPage, Stat, WeekdayBars } from "./SleepPage";
import "../cards/sleep.css";
import "../today/tiles.css";
import "./body.css";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

type HeartDay = {
  date: string;
  buckets: { minute: number; average: number; low: number; high: number }[];
  low: number | null;
  high: number | null;
  resting: number | null;
  workouts: { label: string | null; start: string; end: string }[];
};

const whole = (bpm: number) => String(Math.round(bpm));
const clock = (second: number) => {
  const minute = Math.round(second / 60) % 1440, hour = Math.floor(minute / 60);
  return `${hour % 12 || 12}${minute % 60 ? `:${String(minute % 60).padStart(2, "0")}` : ""} ${hour < 12 ? "AM" : "PM"}`;
};
/** Seconds from the day's midnight to a local time like 2026-12-16T17:34, kept inside the day. */
const secondOf = (time: string, date: string) =>
  Math.min(86_400, Math.max(0, (Date.parse(`${time}:00Z`) - Date.parse(`${date}T00:00:00Z`)) / 1000));

/** One day's heart rate, the latest day with readings when no date is given. Keeps the last day while the next loads. */
function useHeartDay(date: string | null) {
  const [answer, setAnswer] = useState<{ heart: HeartDay; asked: string }>();
  const [error, setError] = useState<Error>();
  const back = useBack();
  useEffect(() => {
    if (date === null) return;
    setError(undefined);
    const abort = new AbortController();
    getJson<HeartDay>(`/api/body/heart_rate/day${date ? `?date=${date}` : ""}`, { signal: abort.signal }).then(
      (heart) => setAnswer({ heart, asked: date }),
      (reason: Error) => { if (!abort.signal.aborted) setError(reason); },
    );
    return () => abort.abort();
  }, [date, back]);
  return { heart: answer?.heart, error, loading: date !== null && answer?.asked !== date };
}

/** The day from midnight to midnight: the average of each 10 minutes over its lowest to highest, workouts shaded. */
function HeartDayChart({ heart }: { heart: HeartDay }) {
  const seconds: number[] = [], values: (number | null)[] = [], lows: (number | null)[] = [], highs: (number | null)[] = [];
  heart.buckets.forEach((bucket, index) => {
    // Readings over half an hour apart are not joined.
    if (index && bucket.minute - heart.buckets[index - 1].minute > 30) {
      seconds.push((bucket.minute - 10) * 60); values.push(null); lows.push(null); highs.push(null);
    }
    seconds.push(bucket.minute * 60); values.push(bucket.average); lows.push(bucket.low); highs.push(bucket.high);
  });
  const shade = heart.workouts.map((workout): [number, number] => [secondOf(workout.start, heart.date), secondOf(workout.end, heart.date)]);
  return (
    <>
      <LineChart name="Average" seconds={seconds} values={values} lows={lows} highs={highs} shade={shade}
        duration={86_400} clock={clock} format={whole} height={240} />
      {heart.workouts.length > 0 && (
        <ul className="metric-key">
          {heart.workouts.map((workout, index) => (
            <li key={index}>
              <i className="key-normal" />
              {workout.label ?? "Workout"}, {clock(shade[index][0])} to {clock(shade[index][1])}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** One day of heart rate on the Sleep page's grid: the range and resting rate over the curve, the day's extremes beside it. */
function HeartDayView({ heart, refreshing }: { heart: HeartDay; refreshing: boolean }) {
  const lowest = heart.buckets.find((bucket) => bucket.low === heart.low);
  const highest = heart.buckets.find((bucket) => bucket.high === heart.high);
  const date = new Date(`${heart.date}T12:00`).toLocaleDateString("en-NZ", { weekday: "long", day: "numeric", month: "short" });
  return (
    <div className={`grid metric-layout${refreshing ? " refreshing" : ""}`} aria-busy={refreshing}>
      <div className="metric-column span-2">
        <section className="card metric-card lead-card">
          <header className="sleep-head">
            <div>
              <p className="big-number">{heart.low == null ? "No readings" : <>{whole(heart.low)}–{whole(heart.high!)}<span> bpm</span></>}</p>
              <p className="sleep-sub">{date}</p>
            </div>
            {heart.resting != null && <div className="sleep-usual"><b>Resting</b><p>{whole(heart.resting)} bpm</p></div>}
          </header>
          {heart.buckets.length > 0 && <HeartDayChart heart={heart} />}
        </section>
      </div>
      <div className="metric-column">
        {lowest && highest && (
          <section className="card metric-card sleep-side">
            <Head title="Day" />
            <div className="sleep-grid sleep-extras">
              <Stat name={`Lowest at ${clock(lowest.minute * 60)}`} value={whole(lowest.low)} note="bpm" />
              <Stat name={`Highest at ${clock(highest.minute * 60)}`} value={whole(highest.high)} note="bpm" />
            </div>
          </section>
        )}
        <section className="card metric-card sleep-about"><Head title="About heart rate" /><p>{METRICS.heart_rate.about}</p></section>
      </div>
    </div>
  );
}

/** One metric's full chart, opened from its Body tile at #body/<metric>. */
export function Metric({ hash }: { hash: string }) {
  const metric = hash.slice("#body/".length);
  return metric === "sleep_asleep" ? <SleepPage /> : <MetricChart metric={metric} />;
}

function MetricChart({ metric: key }: { metric: string }) {
  const info = METRICS[key];
  // The chart keeps the dates it answers, so the page knows while the next one loads.
  const [answer, setAnswer] = useState<{ chart: BodyChart; dates: string }>();
  const chart = answer?.chart;
  const [error, setError] = useState<Error>();
  const back = useBack();
  // The period picked on Body carries over, so opening a tile keeps its range.
  const [picked, setPeriod] = usePeriod();
  // Heart rate shows one day in detail. Other metrics have no today view, so they open on a month.
  const daily = key === "heart_rate";
  const period: Period = "latest" in picked && !daily ? { range: "1M" } : picked;
  const today = chart?.today ?? new Date().toLocaleDateString("en-CA");
  const { start, end, latest } = datesOf(period, today);
  const one = daily && (latest || start === end);
  const heartDay = useHeartDay(one ? (latest ? "" : end) : null);
  const heart = one ? heartDay.heart : undefined;

  useEffect(() => {
    if (!info?.kind) return;
    setError(undefined);
    const abort = new AbortController();
    const query = new URLSearchParams({ start, end });
    getJson<BodyChart>(`/api/body/${key}?${query}`, { signal: abort.signal }).then(
      (fresh) => { setAnswer({ chart: fresh, dates: `${start} ${end}` }); setError(undefined); },
      (reason: Error) => { if (!abort.signal.aborted) setError(reason); },
    );
    return () => abort.abort();
  }, [key, info, end, start, back]);

  if (!info?.kind) return <a href="#body">Return to Body</a>;
  const unit = chart && (info.kind === "stack" ? "min" : unitOf(chart.unit));
  const format = (value: number) => (info.kind === "stack" ? hm(value) : number(value));
  const length = chart ? spanDays(chart.start, chart.end) : 0;
  const endLabel = chart && chart.end !== chart.today ? day(chart.end) : undefined;
  const refreshing = !error && (answer?.dates !== `${start} ${end}` || heartDay.loading);

  return (
    <section className="metric sleep-page">
      <header className="metric-head">
        <h1>{info.label}</h1>
        <PeriodSwitch busy={refreshing} period={period} today={today} first={chart?.first} offerToday={daily} daily={daily} onPick={setPeriod} />
      </header>
      <LoadError error={error ?? (one ? heartDay.error : undefined)} data={!!chart} />
      {chart && heart && keepsData(error) && <HeartDayView heart={heart} refreshing={refreshing} />}
      {chart && !heart && keepsData(error) && (
        <PeriodView chart={chart} label={info.label} kind={info.kind} format={format} unit={unit}
          length={length} endLabel={endLabel} refreshing={refreshing} />
      )}
    </section>
  );
}

/** A period of one metric on the Sleep page's grid: its average over the chart, the period's numbers and weekdays beside it. */
function PeriodView({ chart, label, kind, format, unit, length, endLabel, refreshing }: {
  chart: BodyChart; label: string; kind: Kind; format: (value: number) => string; unit?: string;
  length: number; endLabel?: string; refreshing: boolean;
}) {
  const hover = useRowHover();
  const withUnit = (value: number) => `${format(value)}${unit ? ` ${unit}` : ""}`;
  const now = chart.average.value, then = chart.previous.value;
  const shown = chart.points.filter((point) => point.value != null);
  const step = shown.length > 1 ? spanDays(shown[0].date, shown[1].date) - 1 : 1;
  const per = step >= 7 ? "week" : "day";
  const changes = chart.weekdays && now != null ? chart.weekdays.map((mean) => (mean == null ? null : kind === "line" ? mean - now : Math.round(mean - now))) : [];
  const low = shown.length ? Math.min(...shown.map((point) => point.low ?? point.value!)) : null;
  const high = shown.length ? Math.max(...shown.map((point) => point.high ?? point.value!)) : null;
  const name = /^[A-Z][a-z]/.test(label) ? label[0].toLowerCase() + label.slice(1) : label;
  return (
    <div className={`grid metric-layout metric-level${refreshing ? " refreshing" : ""}`} aria-busy={refreshing}>
      <div className="metric-column span-2">
        <section className="card metric-card lead-card">
          <header className="sleep-head">
            <div>
              <p className="big-number">{now != null ? <>{format(now)}{unit && <span> {unit}</span>}</> : "No data"}</p>
              <p className="sleep-sub">Average, {short(chart.start)} to {short(chart.end)}</p>
            </div>
            <div className="sleep-usual">
              <b>{when(chart.latest.date, chart.today)}</b>
              <p>{withUnit(chart.latest.value!)}{chart.normal ? `, ${chart.normal.state.toLowerCase()}` : ""}</p>
            </div>
          </header>
          {kind === "line" ? (
            <LineChart
              // The normal band comes from recent days, so it is not drawn across months.
              points={length > 30 ? chart.points : chart.points.map((point) => ({ ...point, low: chart.normal?.low, high: chart.normal?.high }))}
              start={chart.points[0].date}
              end={chart.end}
              joinDays={length <= 30 ? 7 : 14}
              name={label}
              format={number}
              unit={unit}
              height={320}
              endLabel={endLabel}
            />
          ) : (
            <Bars kind={kind} points={chart.points} name={label} format={format} height={320} endLabel={endLabel} />
          )}
        </section>
      </div>
      <div className="metric-column">
        {chart.for_age && <ForAge {...chart.for_age} value={chart.latest.value!} date={chart.latest.date} />}
        {chart.needs_birth_year && <AddBirthYear />}
        {now != null && (
          <section className="card metric-card sleep-side metric-period">
            <div>
              <Head title="This period" />
              <BarRows max={Math.max(now, then ?? 0)} highlight="now" missing="No data" rows={[
                { key: "now", label: "Now", value: now, text: withUnit(now) },
                { key: "then", label: "Before", value: then, text: then != null ? withUnit(then) : "" },
              ]} />
              {then != null && <p className="metric-period-note">{signed(now - then, format)}{unit ? ` ${unit}` : ""} from the period before</p>}
            </div>
            {low != null && high != null && <RangeStrip low={low} high={high} average={now} normal={chart.normal} per={per} format={format} unit={unit} />}
            {/* Under two weeks, each weekday is a single day the chart already shows. */}
            {length >= 14 && changes.length > 0 && (
              <WeekdayBars changes={changes} hover={hover} label={(change) => signed(change, (size) => (size >= 1000 ? `${(size / 1000).toFixed(1)}k` : format(size)))}
                tip={(index) => <><b>{DAYS[index]}<i>{withUnit(chart.weekdays![index]!)}</i></b><span>From average<i>{signed(changes[index]!, format)}</i></span></>} />
            )}
          </section>
        )}
        {/* Counts like steps explain themselves. Readings like HRV need a line on what they measure. */}
        {kind === "line" && <section className="card metric-card sleep-about"><Head title={`About ${name}`} /><p>{METRICS[chart.key].about}</p></section>}
      </div>
    </div>
  );
}

/** The period from its lowest to its highest day, with the average marked and your normal shaded behind. */
function RangeStrip({ low, high, average, normal, per, format, unit }: {
  low: number; high: number; average: number; normal: BodyChart["normal"]; per: string; format: (value: number) => string; unit?: string;
}) {
  const ends = [low, high, ...(normal ? [normal.low, normal.high] : [])];
  const min = Math.min(...ends), max = Math.max(...ends);
  const at = (value: number) => `${max === min ? 50 : ((value - min) / (max - min)) * 100}%`;
  const across = (a: number, b: number) => ({ left: at(a), width: `calc(${at(b)} - ${at(a)})` });
  return (
    <div>
      <Head title="Range" />
      <div className="sleep-band metric-strip">
        {normal && <i className="sleep-normal" style={across(normal.low, normal.high)} />}
        <i className="sleep-spread" style={across(low, high)} />
        <i className="sleep-now" style={{ left: at(average) }} title={`Average ${format(average)}${unit ? ` ${unit}` : ""}`} />
      </div>
      <div className="metric-strip-ends">
        <Stat name={`Lowest ${per}`} value={format(low)} note={unit} />
        {normal && <Stat name="Your normal" value={`${format(normal.low)}–${format(normal.high)}`} note={unit} />}
        <Stat name={`Highest ${per}`} value={format(high)} note={unit} />
      </div>
    </div>
  );
}

/** Today, Yesterday or the date. */
function when(date: string, today: string) {
  const days = Math.round((Date.parse(`${today}T00:00`) - Date.parse(`${date}T00:00`)) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return day(date);
}
