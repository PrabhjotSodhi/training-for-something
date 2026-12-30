import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { useRowHover } from "../cards/BarRows";
import { getJson } from "../http";
import { OutState } from "../today/Tiles";
import { keepsData, LoadError, useBack } from "../ui/Reach";
import { datesOf, PeriodSwitch, usePeriod } from "../ui/Period";
import { Duration } from "./BodyTiles";
import { hm, METRICS, type BodyChart, type BodyPoint } from "./groups";
import { Head } from "./MetricCards";
import { SleepNeed } from "./SleepNeed";
import "../cards/sleep.css";
import "./sleep.css";

type Stages = Record<string, number>;
type Vital = NonNullable<BodyChart["night"]>[string];
type Segment = { stage: string; start: string; end: string };
type Night = { segments: Segment[]; awakenings?: number | null; awake_minutes?: number | null; bedtime?: string | null; wake?: string | null; heart_rate_average?: number | null; heart_rate_lowest?: number | null };
type Spread = { bedtime_spread: number | null; wake_spread: number | null };
type Hover = ReturnType<typeof useRowHover>;
type Parts = { main: ReactNode; side: ReactNode; sideTitle: string; vitals: ReactNode };

const order = ["deep", "core", "rem", "awake"];
const lanes = ["awake", "rem", "core", "deep"];
const NAMES: Record<string, string> = { awake: "Awake", rem: "REM", core: "Core", deep: "Deep" };
const VITALS: [string, string, string][] = [["hrv_sdnn", "HRV", "ms"], ["resting_hr", "Resting HR", "bpm"], ["respiratory_rate", "Breathing", "br/min"], ["wrist_temperature", "Wrist temp", "°C"], ["blood_oxygen", "Blood oxygen", "%"]];
const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const DAY = 86_400_000;

const shift = (date: string, days: number) => new Date(Date.parse(date) + days * DAY).toISOString().slice(0, 10);
const gap = (a: string, b: string) => Math.round((Date.parse(b) - Date.parse(a)) / DAY);
const format = (iso: string, options: Intl.DateTimeFormatOptions) => new Date(`${iso}T12:00`).toLocaleDateString("en-NZ", options);
const dayName = (iso: string) => format(iso, { weekday: "long", day: "numeric", month: "short" });
const nightName = (iso: string) => format(iso, { weekday: "short", day: "numeric", month: "short" });
export const short = (iso: string) => format(iso, { day: "numeric", month: "short" });
const mins = (m: number) => (m < 60 ? `${Math.max(1, Math.round(m))} min` : hm(m / 60));
const signed = (m: number) => `${m < 0 ? "−" : "+"}${Math.abs(Math.round(m))} min`;
const num = (n: number) => String(Math.round(n * 10) / 10);
const minutes = (iso: string) => Date.parse(`${iso}:00Z`) / 60_000;
const clock = (m: number) => {
  const t = ((m % 1440) + 1440) % 1440, h = Math.floor(t / 60);
  return `${h % 12 || 12}:${String(Math.round(t % 60)).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
};
const timeOf = (text: string) => {
  const found = /(\d{2}):(\d{2})/.exec(text);
  return found ? clock(Number(found[1]) * 60 + Number(found[2])) : text;
};
const edge = (middle: number) => (middle < 0.2 ? "start" : middle > 0.8 ? "end" : undefined);
const sum = (stages: Stages) => Object.values(stages).reduce((a, b) => a + b, 0);

export const Stat = ({ name, value, note, dot }: { name: ReactNode; value: ReactNode; note?: string; dot?: string }) => (
  <div className="sleep-stat"><span>{dot && <i data-stage={dot} />}{name}</span><b>{value}{note && <small> {note}</small>}</b></div>
);

/** Each weekday's change from the period's average as a bar up or down, each with its own tooltip. */
export function WeekdayBars({ changes, hover, label, tip }: {
  changes: (number | null)[]; hover: Hover; label: (change: number) => string; tip: (day: number) => ReactNode;
}) {
  const widest = Math.max(1, ...changes.map((c) => Math.abs(c ?? 0)));
  return (
    <div className="sleep-weekday">
      <Head title="By weekday" />
      <div className="sleep-week">
        {WEEK.map((d, i) => {
          const c = changes[i], key = `w${d}`;
          return (
            <div key={d} className="sleep-day" data-edge={edge((i + 0.5) / 7)} {...(c != null ? hover.bind(key) : {})}>
              <div className="sleep-day-bar">{c != null && <i className={c >= 0 ? "up" : "down"} style={{ height: `${(Math.abs(c) / widest) * 50}%` }} />}</div>
              <span>{d}</span><b>{c == null ? "–" : label(c)}</b>
              {c != null && hover.tip(key, tip(i))}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** The average of the last 30 nights, shown as Your usual. */
function useUsual(today: string | undefined) {
  const [usual, setUsual] = useState<number>();
  useEffect(() => {
    if (today) getJson<BodyChart>(`/api/body/sleep_asleep?start=${shift(today, -29)}&end=${today}`).then((c) => setUsual(c.average.value ?? undefined), () => undefined);
  }, [today]);
  return usual;
}

function Stretches({ spans, hover }: { spans: { stage: string; start: number; end: number }[]; hover: Hover }) {
  const [width, setWidth] = useState(326);
  const axis = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setWidth(Math.round(e.contentRect.width)));
    watch.observe(axis.current!);
    return () => watch.disconnect();
  }, []);
  const from = spans[0].start, to = spans[spans.length - 1].end, whole = to - from;
  const pct = (m: number) => (m - from) / whole;
  const lane = (stage: string) => 8 + lanes.indexOf(stage) * 36;
  const ticks: number[] = [];
  for (let m = Math.ceil(from / 120) * 120; m < to; m += 120) if (pct(m) * width > 80 && (1 - pct(m)) * width > 80) ticks.push(m);
  return (
    <>
      <div className="sleep-lanes">
        {spans.slice(1).map((s, i) => {
          const a = lane(spans[i].stage) + 11, b = lane(s.stage) + 11;
          return <i key={i} className="sleep-link" style={{ left: `${pct(s.start) * 100}%`, top: Math.min(a, b), height: Math.abs(a - b) }} />;
        })}
        {spans.map((s, i) => {
          const key = `s${i}`;
          return (
            <div key={key} className="sleep-stretch" data-stage={s.stage} data-edge={edge((pct(s.start) + pct(s.end)) / 2)} {...hover.bind(key)}
              aria-label={`${NAMES[s.stage]}, ${clock(s.start)} to ${clock(s.end)}, ${mins(s.end - s.start)}`}
              style={{ left: `${pct(s.start) * 100}%`, width: `${((s.end - s.start) / whole) * 100}%`, top: lane(s.stage) }}>
              {hover.tip(key, <><b>{NAMES[s.stage]}</b><span>Time<i>{clock(s.start)} to {clock(s.end)}</i></span><span>Length<i>{mins(s.end - s.start)}</i></span></>)}
            </div>
          );
        })}
      </div>
      <div ref={axis} className="sleep-axis" aria-hidden="true">
        <span className="end" style={{ left: 0 }}>{clock(from)}</span>
        {ticks.map((m) => <span key={m} style={{ left: `${pct(m) * 100}%` }}>{clock(m)}</span>)}
        <span className="end" style={{ right: 0 }}>{clock(to)}</span>
      </div>
    </>
  );
}

/** Stage bar and its four numbers. Totals are minutes. */
function StageBar({ totals, hover, label }: { totals: Stages; hover: Hover; label: string }) {
  const present = order.filter((s) => totals[s] > 0);
  const all = sum(totals);
  let at = 0;
  return (
    <>
      <div className="sleep-bar">
        {present.map((s) => {
          const key = `g${s}`, share = totals[s] / all, middle = at + share / 2;
          at += share;
          return (
            <div key={s} data-stage={s} data-edge={edge(middle)} style={{ flexGrow: totals[s] }} {...hover.bind(key)} aria-label={`${NAMES[s]}, ${mins(totals[s])}, ${Math.round(share * 100)}%`}>
              {hover.tip(key, <><b>{NAMES[s]}</b><span>{label}<i>{mins(totals[s])}</i></span><span>Share<i>{Math.round(share * 100)}%</i></span></>)}
            </div>
          );
        })}
      </div>
      <div className="sleep-grid sleep-four">{present.map((s) => <Stat key={s} dot={s} name={NAMES[s]} value={<Duration hours={Math.max(1, totals[s]) / 60} />} />)}</div>
    </>
  );
}

/** One overnight reading over your normal band. A night shows its value, up to 14 nights a dot each, longer ranges their spread. */
function VitalRow({ id, name, unit, vital, nights, date, hover }: { id: string; name: string; unit: string; vital: Vital; nights: number; date: string; hover: Hover }) {
  const { value, normal } = vital;
  const dots = nights > 1 && nights <= 14 ? vital.past : [];
  const dates = vital.past_dates ?? [];
  const spread = nights > 14 && vital.past.length > 1 ? [Math.min(...vital.past), Math.max(...vital.past)] : null;
  const temp = id === "wrist_temperature";
  const read = (n: number) => (temp ? `${n < 0 ? "−" : "+"}${Math.abs(Math.round(n * 100) / 100)}` : num(n));
  const all = [value, ...dots, ...(spread ?? []), ...(normal ? [normal.low, normal.high] : [])];
  const lo = Math.min(...all), hi = Math.max(...all), pad = (hi - lo || 1) * 0.15;
  const frac = (n: number) => (n - (lo - pad)) / (hi - lo + 2 * pad);
  const at = (n: number) => `${frac(n) * 100}%`;
  const key = `v${id}`;
  const row = nights > 1 ? {} : hover.bind(key);
  return (
    <div className="sleep-vital" {...(spread ? hover.bind(key) : row)}>
      <div className="sleep-vital-top">
        <span>{name}<OutState state={normal?.state} /></span>
        <b>{read(value)}<small> {unit}</small></b>
      </div>
      <div className="sleep-band">
        {normal && <i className="sleep-normal" style={{ left: at(normal.low), width: `calc(${at(normal.high)} - ${at(normal.low)})` }} />}
        {spread && <i className="sleep-spread" style={{ left: at(spread[0]), width: `calc(${at(spread[1])} - ${at(spread[0])})` }} />}
        {dots.map((n, i) => {
          const dot = `${key}d${i}`;
          return (
            <div key={i} className="sleep-past" data-edge={edge(frac(n))} style={{ left: at(n) }} aria-label={`${dates[i] ? short(dates[i]) : ""}, ${read(n)} ${unit}`} {...hover.bind(dot)}>
              {hover.tip(dot, <><b>{dates[i] ? nightName(dates[i]) : name}<i>{read(n)} {unit}</i></b></>)}
            </div>
          );
        })}
        <i className="sleep-now" style={{ left: at(value) }} />
      </div>
      {nights <= 1 && hover.tip(key, <><b>{name}<i>{read(value)} {unit}</i></b><span>Night<i>{short(date)}</i></span>{normal && <span>Your normal<i>{read(normal.low)} to {read(normal.high)}</i></span>}{normal && <span>Status<i>{normal.state}</i></span>}</>)}
      {spread && hover.tip(key, <><b>{name}</b><span>Average<i>{read(value)} {unit}</i></span><span>Lowest<i>{read(spread[0])} {unit}</i></span><span>Highest<i>{read(spread[1])} {unit}</i></span></>)}
    </div>
  );
}

function vitalRows(chart: BodyChart, nights: number, hover: Hover) {
  const shown = VITALS.filter(([id]) => chart.night?.[id] != null);
  if (!shown.length) return null;
  return (
    <div className="sleep-vitals">
      {shown.map(([id, name, unit]) => <VitalRow key={id} id={id} name={name} unit={unit} vital={chart.night![id]} nights={nights} date={chart.latest.date} hover={hover} />)}
    </div>
  );
}

function NightView({ chart, hover, frame }: { chart: BodyChart; hover: Hover; frame: (parts: Parts) => ReactNode }) {
  const date = chart.latest.date;
  const [night, setNight] = useState<{ date: string; data: Night }>();
  const [spread, setSpread] = useState<Spread>();
  const back = useBack();
  useEffect(() => {
    setSpread(undefined);
    const abort = new AbortController();
    getJson<Night>(`/api/body/sleep_asleep/night?date=${date}`, { signal: abort.signal }).then((data) => setNight({ date, data }), () => setNight({ date, data: { segments: [] } }));
    getJson<Spread>(`/api/body/sleep_asleep/nights?start=${shift(date, -13)}&end=${date}`, { signal: abort.signal }).then(setSpread, () => undefined);
    return () => abort.abort();
  }, [date, back]);
  const data = night?.date === date ? night.data : undefined;
  if (!data) return <>{frame({ main: <div className="sleep-wait" />, side: null, sideTitle: "", vitals: null })}</>;
  const spans = data.segments.filter((s) => lanes.includes(s.stage)).map((s) => ({ stage: s.stage, start: minutes(s.start), end: minutes(s.end) }));
  const totals: Stages = {};
  if (spans.length) for (const s of spans) totals[s.stage] = (totals[s.stage] ?? 0) + (s.end - s.start);
  else for (const [stage, h] of Object.entries(chart.latest.stages ?? {})) totals[stage] = h * 60;
  const bed = spans.length ? (data.bedtime ? timeOf(data.bedtime) : clock(spans[0].start)) : null;
  const woke = spans.length ? (data.wake ? timeOf(data.wake) : clock(spans[spans.length - 1].end)) : null;
  const extras: [string, string, string?][] = [];
  if (data.awakenings != null) extras.push(["Awakenings", String(data.awakenings)]);
  if (data.awake_minutes != null) extras.push(["Time awake", String(Math.round(data.awake_minutes)), "min"]);
  if (data.heart_rate_average != null) extras.push(["Heart rate asleep", String(Math.round(data.heart_rate_average)), "bpm"]);
  if (data.heart_rate_lowest != null) extras.push(["Lowest heart rate", String(Math.round(data.heart_rate_lowest)), "bpm"]);
  return <>{frame({
    sideTitle: "Night",
    main: (
      <>
        {spans.length > 0 && (
          <section className="sleep-sec">
            <div className="sleep-grid sleep-two">
              <Stat name="Bedtime" value={bed!} note={spread?.bedtime_spread != null ? `± ${spread.bedtime_spread} min` : undefined} />
              <Stat name="Woke" value={woke!} note={spread?.wake_spread != null ? `± ${spread.wake_spread} min` : undefined} />
            </div>
            <Stretches spans={spans} hover={hover} />
          </section>
        )}
        <section className="sleep-sec"><StageBar totals={totals} hover={hover} label="Total" /></section>
      </>
    ),
    side: extras.length > 0 ? <div className="sleep-grid sleep-extras">{extras.map(([n, v, unit]) => <Stat key={n} name={n} value={v} note={unit} />)}</div> : null,
    vitals: vitalRows(chart, 1, hover),
  })}</>;
}

type Nights = Spread & { nights: (Night & { date: string })[] };
// A column is a night, or a week past 30 nights. Times are minutes from 6 PM the evening before.
type Column = { point: BodyPoint; bed: number | null; wake: number | null; spans: { stage: string; start: number; end: number }[] };
const fromSix = (iso: string, date: string) => minutes(iso) - minutes(`${date}T00:00`) + 360;
const mean = (list: number[]) => list.reduce((a, b) => a + b, 0) / list.length;
const atSix = (m: number) => clock(m + 1080);

function columnsOf(chart: BodyChart, nights: Nights["nights"]): Column[] {
  const timed = nights.filter((n) => n.bedtime && n.wake);
  return chart.points.map((point, i) => {
    const last = i + 1 < chart.points.length ? shift(chart.points[i + 1].date, -1) : chart.end;
    const inside = timed.filter((n) => n.date >= point.date && n.date <= last);
    if (!inside.length) return { point, bed: null, wake: null, spans: [] };
    const one = inside.length === 1 ? inside[0] : null;
    const spans = one ? one.segments.filter((s) => lanes.includes(s.stage)).map((s) => ({ stage: s.stage, start: fromSix(s.start, one.date), end: fromSix(s.end, one.date) })) : [];
    return { point, bed: mean(inside.map((n) => fromSix(n.bedtime!, n.date))), wake: mean(inside.map((n) => fromSix(n.wake!, n.date))), spans };
  });
}

/** Each night a bar from bedtime to wake on a clock axis, so length and timing read together. Hover shows the night; a click opens it. */
function NightsChart({ columns, hover, open }: { columns: Column[]; hover: Hover; open: (point: BodyPoint) => void }) {
  const step = columns.length > 1 ? gap(columns[0].point.date, columns[1].point.date) : 1;
  const staged = step === 1 && columns.length <= 14;
  const timed = columns.filter((c) => c.bed != null);
  const lo = timed.length ? Math.floor(Math.min(...timed.map((c) => c.bed!)) / 60) * 60 : 300;
  const hi = timed.length ? Math.ceil(Math.max(...timed.map((c) => c.wake!)) / 60) * 60 : 780;
  const every = hi - lo > 360 ? 120 : 60;
  const at = (m: number) => ((m - lo) / (hi - lo)) * 100;
  const hours: number[] = [];
  for (let m = lo; m <= hi; m += 60) hours.push(m);
  const armed = useRef(true);
  return (
    <>
      <div className="sleep-plot">
        <div className="sleep-hours" aria-hidden="true">
          {hours.map((m) => <i key={m} data-major={(m - lo) % every === 0 ? "" : undefined} style={{ top: `${at(m)}%` }}>{(m - lo) % every === 0 && <span>{atSix(m).replace(":00", "")}</span>}</i>)}
        </div>
        <div className="sleep-nights" data-peek={hover.open?.startsWith("n") ? "" : undefined} data-staged={staged ? "" : undefined}>
          {columns.map((c, index) => {
            const p = c.point, key = `n${p.date}`, on = hover.open === key;
            if (p.value == null) return <div key={p.date} className="sleep-night" aria-hidden="true" />;
            const bind = hover.bind(key);
            return (
              <div key={p.date} className="sleep-night" data-on={on ? "" : undefined} data-side={index >= columns.length / 2 ? "left" : undefined} {...bind} role="button"
                aria-label={`${step > 1 ? `Week of ${short(p.date)}` : nightName(p.date)}, ${hm(p.value)}${c.bed != null ? `, ${atSix(c.bed)} to ${atSix(c.wake!)}` : ""}`}
                onPointerDown={(e: PointerEvent<HTMLElement>) => { armed.current = e.pointerType !== "touch" || on; bind.onPointerDown(e); }}
                onKeyDown={(e: KeyboardEvent) => { bind.onKeyDown(e); if (e.key === "Enter") open(p); }}
                onClick={() => { if (armed.current) open(p); }}>
                {c.bed != null && (
                  <div className="sleep-span" style={{ top: `${at(c.bed)}%`, height: `${at(c.wake!) - at(c.bed)}%` }}>
                    {staged && on && c.spans.map((s, i) => <i key={i} data-stage={s.stage} style={{ top: `${((s.start - c.bed!) / (c.wake! - c.bed!)) * 100}%`, height: `${((s.end - s.start) / (c.wake! - c.bed!)) * 100}%` }} />)}
                  </div>
                )}
                {hover.tip(key, <>
                  <b>{step > 1 ? `Week of ${short(p.date)}` : nightName(p.date)}<i>{hm(p.value)}</i></b>
                  {c.bed != null && <span>Time<i>{atSix(c.bed)} to {atSix(c.wake!)}</i></span>}
                  {order.filter((s) => p.stages?.[s]).map((s) => <span key={s}>{NAMES[s]}<i>{hm(p.stages![s])}</i></span>)}
                </>)}
              </div>
            );
          })}
        </div>
      </div>
      {staged ? (
        <div className="sleep-days" aria-hidden="true">
          {columns.map((c) => <div key={c.point.date}>{columns.length <= 7 && <span>{format(c.point.date, { weekday: "short" })} </span>}{format(c.point.date, { day: "numeric" })}{columns.length <= 7 && <b>{c.point.value != null ? hm(c.point.value) : "–"}</b>}</div>)}
        </div>
      ) : (
        <div className="sleep-axis sleep-axis-flat sleep-dates" data-weekly={step > 1 ? "" : undefined} aria-hidden="true">
          {columns.map((c, i) => ((step === 1 ? i % 7 === 0 : i % 4 === 1) ? <span key={c.point.date} className="plain" style={{ left: `${(i / columns.length) * 100}%` }}>{short(c.point.date)}</span> : null))}
        </div>
      )}
    </>
  );
}

function RangeView({ chart, onNight, onWeek, hover, frame }: {
  chart: BodyChart; onNight: (date: string) => void; onWeek: (start: string, end: string) => void; hover: Hover; frame: (parts: Parts) => ReactNode;
}) {
  const [nights, setNights] = useState<{ key: string; data: Nights }>();
  const back = useBack();
  const span = `start=${chart.start}&end=${chart.end}`;
  useEffect(() => {
    const abort = new AbortController();
    getJson<Nights>(`/api/body/sleep_asleep/nights?${span}`, { signal: abort.signal }).then((data) => setNights({ key: span, data }), () => setNights({ key: span, data: { nights: [], bedtime_spread: null, wake_spread: null } }));
    return () => abort.abort();
  }, [span, back]);
  const pts = chart.points, shown = pts.filter((p) => p.value != null);
  const step = pts.length > 1 ? gap(pts[0].date, pts[1].date) : 1;
  const avg = chart.average.value!, before = chart.previous?.value ?? null;
  const days = gap(chart.start, chart.end) + 1;
  const sums = shown.map((p) => p.value!);
  const unit = step >= 7 ? "week" : "night";
  const wk = chart.weekdays;
  const changes = wk ? wk.map((m) => (m == null ? null : Math.round((m - avg) * 60))) : [];
  const open = (p: BodyPoint) => (step > 1 ? onWeek(p.date, shift(p.date, step - 1)) : onNight(p.date));
  const totals: Stages = {};
  for (const s of order) if (chart.average.stages?.[s]) totals[s] = chart.average.stages[s] * 60;
  const data = nights?.key === span ? nights.data : undefined;
  const timed = data?.nights.filter((n) => n.bedtime && n.wake) ?? [];
  return <>{frame({
    sideTitle: "This period",
    main: (
      <>
        {!data ? <div className="sleep-wait" /> : (
          <section className="sleep-sec">
            {timed.length > 0 && (
              <div className="sleep-grid sleep-two">
                <Stat name="Bedtime" value={atSix(mean(timed.map((n) => fromSix(n.bedtime!, n.date))))} note={data.bedtime_spread != null ? `± ${data.bedtime_spread} min` : undefined} />
                <Stat name="Woke" value={atSix(mean(timed.map((n) => fromSix(n.wake!, n.date))))} note={data.wake_spread != null ? `± ${data.wake_spread} min` : undefined} />
              </div>
            )}
            <NightsChart columns={columnsOf(chart, data.nights)} hover={hover} open={open} />
          </section>
        )}
        <section className="sleep-sec"><StageBar totals={totals} hover={hover} label="Average" /></section>
      </>
    ),
    side: (
      <>
        <div className="sleep-grid sleep-four sleep-summary">
          <Stat name="Previous" value={before != null ? <Duration hours={before} /> : "No data"} />
          <Stat name="Change" value={before != null ? signed((avg - before) * 60) : "No data"} />
          <Stat name={`Lowest ${unit}`} value={<Duration hours={Math.min(...sums)} />} />
          <Stat name={`Highest ${unit}`} value={<Duration hours={Math.max(...sums)} />} />
        </div>
        {days >= 14 && wk && (
          <WeekdayBars changes={changes} hover={hover} label={(c) => `${c < 0 ? "−" : "+"}${Math.abs(c)}`}
            tip={(i) => <><b>{WEEK[i]}<i>{hm(wk[i]!)}</i></b><span>From average<i>{signed(changes[i]!)}</i></span></>} />
        )}
      </>
    ),
    vitals: vitalRows(chart, days, hover),
  })}</>;
}

/** Time asleep: one night as a timeline, or a period as each night from bedtime to wake, on the metric page's grid. */
export function SleepPage() {
  const [period, setPeriod] = usePeriod();
  const [answer, setAnswer] = useState<{ chart: BodyChart; key: string }>();
  const [error, setError] = useState<Error>();
  const back = useBack();
  const hover = useRowHover();
  const chart = answer?.chart;
  const today = chart?.today ?? new Date().toLocaleDateString("en-CA");
  const { start, end } = datesOf(period, today);
  const latest = "latest" in period;
  const query = latest ? "range=W" : new URLSearchParams({ start, end }).toString();
  const usual = useUsual(chart?.today);

  useEffect(() => {
    setError(undefined);
    const abort = new AbortController();
    getJson<BodyChart>(`/api/body/sleep_asleep?${query}`, { signal: abort.signal }).then(
      (fresh) => { setAnswer({ chart: fresh, key: query }); setError(undefined); },
      (reason: Error) => { if (!abort.signal.aborted) setError(reason); },
    );
    return () => abort.abort();
  }, [query, back]);

  const choose = setPeriod;
  const refreshing = !error && answer?.key !== query;
  const one = latest || start === end;
  const big = one ? chart?.latest.value : chart?.average.value;
  const sub = !chart ? "" : one ? dayName(chart.latest.date) : `Average, ${short(chart.start)} to ${short(chart.end)}`;

  const frame = (p: Parts) => (
    <div className={`grid metric-layout${refreshing ? " refreshing" : ""}`} aria-busy={refreshing}>
      <div className="metric-column span-2">
        <section className="card metric-card lead-card">
          <header className="sleep-head">
            <div>
              <p className="big-number">{big != null ? <Duration hours={big} /> : " "}</p>
              <p className="sleep-sub">{sub}</p>
            </div>
            {usual != null && <div className="sleep-usual"><b>Your usual</b><p><Duration hours={usual} /></p></div>}
          </header>
          {p.main}
        </section>
        {p.vitals && <section className="card metric-card sleep-vcard"><Head title="While you slept" />{p.vitals}</section>}
      </div>
      <div className="metric-column">
        {chart?.need && <SleepNeed need={chart.need} />}
        {p.side && <section className="card metric-card sleep-side"><Head title={p.sideTitle} />{p.side}</section>}
        <section className="card metric-card sleep-about"><Head title="About time asleep" /><p>{METRICS.sleep_asleep.about}</p></section>
      </div>
    </div>
  );

  return (
    <section className="metric sleep-page sleep">
      <header className="metric-head">
        <h1>{METRICS.sleep_asleep.label}</h1>
        <PeriodSwitch busy={refreshing} period={period} today={today} first={chart?.first} offerToday daily onPick={choose} />
      </header>
      <LoadError error={error} data={!!chart} />
      {chart && keepsData(error) && (one
        ? <NightView chart={chart} hover={hover} frame={frame} />
        : <RangeView chart={chart} hover={hover} frame={frame}
            onNight={(date) => choose({ start: date, end: date })} onWeek={(from, to) => choose({ start: from, end: to })} />)}
    </section>
  );
}
