import { datesOf, PeriodSwitch, usePeriod } from "../ui/Period";
import { useEntrance } from "../ui/motion";
import { useEffect, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { STAGES } from "../cards/Sleep";
import { day } from "../charts/ChartFrame";
import { getJson } from "../http";
import { Locked } from "../ui/Locked";
import { keepsData, LoadError, useBack } from "../ui/Reach";
import { outside, type Markers } from "../labs/types";
import { useOverview } from "../pages/useOverview";
import { keptAnswer } from "../pages/kept";
import { icons, Label, OutState, Spark } from "../today/Tiles";
import { GROUPS, hoursMinutes, METRICS, number, unitOf, type Body, type BodyMetric, type Icon } from "./groups";
import "../cards/sleep.css";
import "../labs/labs.css";
import "../today/tiles.css";
import "./body.css";
import { Droplet, Flame, Thermometer, Wind, type LucideIcon } from "lucide-react";

export const ICONS: Record<Icon, LucideIcon> = { ...icons, flame: Flame, drop: Droplet, lungs: Wind, thermo: Thermometer };

const APPS = ["Garmin", "Polar", "COROS", "Health Auto Export"];
// Invented tiles behind the blur, so the locked card shows what body data looks like.
const sample = (key: string, unit: string, values: number[]): BodyMetric => {
  const points = values.map((value, index) => ({ date: `2026-01-0${index + 1}`, value }));
  return { key, unit, points, latest: points.at(-1)!, normal: null };
};
const SAMPLE_TILES = [
  sample("resting_hr", "bpm", [52, 51, 53, 50, 51, 49, 50]),
  sample("hrv_sdnn", "ms", [58, 62, 55, 64, 60, 66, 63]),
  sample("steps", "", [7200, 9100, 5400, 8800, 10300, 6700, 8100]),
  sample("weight", "kg", [71.4, 71.2, 71.5, 71.1, 71, 71.2, 70.9]),
];

const lastBody = keptAnswer<{ body: Body; query: string }>();
const lastLabs = keptAnswer<Markers>();

/** Every body metric TFS has, grouped, as small tiles over the picked period. Each tile opens its full chart. */
export function BodyTiles() {
  const [answer, setAnswer] = useState(lastBody.get);
  const body = answer?.body;
  useEntrance(!!body);
  const [labs, setLabs] = useState(lastLabs.get);
  const [error, setError] = useState<Error>();
  const back = useBack();
  const [period, setPeriod] = usePeriod();
  const today = body?.today ?? new Date().toLocaleDateString("en-CA");
  const dates = datesOf(period, today);
  const query = dates.latest ? "" : `?start=${dates.start}&end=${dates.end}`;
  const refreshing = !error && answer?.query !== query;
  useEffect(() => {
    setError(undefined);
    const abort = new AbortController();
    getJson<Body>(`/api/body${query}`, { signal: abort.signal }).then(
      (body) => setAnswer(lastBody.set({ body, query })),
      (reason: Error) => { if (!abort.signal.aborted) setError(reason); },
    );
    return () => abort.abort();
  }, [query, back]);

  // The latest lab report is independent of the selected dates.
  useEffect(() => {
    const abort = new AbortController();
    getJson<Markers>("/api/labs", { signal: abort.signal }).then((fresh) => setLabs(lastLabs.set(fresh)), () => undefined);
    return () => abort.abort();
  }, [back]);

  const tools = (
    <div className="page-tools">
      <h1 className="page-title">Body</h1>
      <PeriodSwitch busy={refreshing} period={period} today={today} onPick={setPeriod} />
    </div>
  );
  // The control stays above an error, so a period the server refused can be changed.
  const failed = <LoadError error={error} data={!!body} />;
  if (!keepsData(error)) return <>{tools}{failed}</>;
  if (!body) return <>{tools}{failed}<div className="body-grid"><div className="tile body-wait" /><div className="tile body-wait" /></div></>;
  const byKey = new Map(body.metrics.map((metric) => [metric.key, metric]));
  return (
    <>
    {tools}
    {failed}
    {!body.metrics.length && dates.latest && <NoReadings />}
    <div className={`body-groups${refreshing ? " refreshing" : ""}`} aria-busy={refreshing}>
      {GROUPS.map(([name, keys]) => {
        const tiles = keys.flatMap((key) => byKey.get(key) ?? []);
        const blood = name === "Blood";
        if (!tiles.length && !blood) return null;
        const wide = tiles.filter((metric) => METRICS[metric.key].kind === "stack").length;
        return (
          <section key={name} className="body-group">
            <h2 className="body-group-name">{name}</h2>
            <BodyGrid units={tiles.length + Number(blood) + wide}>
              {tiles.map((metric) => <MetricTile key={metric.key} metric={metric} />)}
              {blood && <LabsTile labs={labs} />}
            </BodyGrid>
          </section>
        );
      })}
    </div>
    </>
  );
}

/** Body with no reading from any app in the last 7 days. */
function NoReadings() {
  const waiting = useOverview().overview?.first_run?.waiting.map((source) => source.app).filter((app) => APPS.includes(app)) ?? [];
  return (
    <div className="card body-locked">
      <Locked
        apps={APPS}
        title="No readings in the last 7 days"
        note={waiting.length ? `Awaiting sync · ${waiting.join(", ")}` : "Heart rate, HRV, sleep, steps, weight"}
      >
        <BodyGrid units={SAMPLE_TILES.length}>
          {SAMPLE_TILES.map((metric) => <MetricTile key={metric.key} metric={metric} />)}
        </BodyGrid>
      </Locked>
    </div>
  );
}

/** Balance desktop rows so five tiles sit 3 and 2. Wide tiles count twice. */
export function BodyGrid({ units, children }: { units: number; children: ReactNode }) {
  const columns = Math.ceil(units / Math.ceil(units / 4));
  return <div className="body-grid" style={{ "--desktop-columns": columns } as CSSProperties}>{children}</div>;
}

function MetricTile({ metric }: { metric: BodyMetric }) {
  const info = METRICS[metric.key];
  // A picked period shows its average, marked avg. Today shows the latest reading.
  const shown = metric.average ?? metric.latest;
  const value = shown.value ?? 0;
  const avg = metric.average && <span> avg</span>;
  const content = (
    <>
      <Label icon={ICONS[info.icon]}>{info.label}</Label>
      {info.kind === "stack" ? <Asleep hours={value} avg={avg} /> : (
        <div className="tile-value big-number">
          {number(value)}
          {unitOf(metric.unit) && <span> {unitOf(metric.unit)}</span>}
          {avg}
        </div>
      )}
      {/* The state is the latest day's, so an average goes without. */}
      {!metric.average && <OutState state={metric.normal?.state} />}
      <TileChart metric={metric} />
    </>
  );
  if (!info.kind) return <div className="tile">{content}</div>;
  return (
    <a className={`tile${info.kind === "stack" ? " sleep body-wide" : ""}`} href={`#body/${metric.key}`}>
      {content}
    </a>
  );
}

/** Hours as "7 h 28 min", the units muted beside bold numbers. */
export function Duration({ hours }: { hours: number }) {
  const [h, m] = hoursMinutes(hours);
  return <>{(h > 0 || m === 0) && <>{h}<span> h </span></>}{m > 0 && <>{m}<span> min</span></>}</>;
}

function Asleep({ hours, avg }: { hours: number; avg: ReactNode }) {
  return (
    <div className="tile-value big-number">
      <Duration hours={hours} />
      {avg}
    </div>
  );
}

const STAGE_NAMES: Record<string, string> = { deep: "Deep", core: "Core", rem: "REM", awake: "Awake" };

function TileChart({ metric }: { metric: BodyMetric }) {
  const { kind, label } = METRICS[metric.key];
  const kept = metric.points.filter((point) => point.value != null);
  const values = kept.map((point) => point.value!);
  const unit = unitOf(metric.unit);
  const rows = (points: typeof metric.points) =>
    points.map((point) => ({ when: day(point.date), text: point.value == null ? "No data" : `${number(point.value)}${unit ? ` ${unit}` : ""}` }));
  if (kind === "stack") {
    const stages = (metric.average ?? metric.latest).stages ?? {};
    const shown = STAGES.filter((name) => stages[name]);
    return (
      <>
        <div className="tile-stages" aria-hidden="true">
          {shown.map((name) => <i key={name} className={`part-${name}`} style={{ flexGrow: stages[name] }} />)}
        </div>
        <dl className="metric-stats metric-stages">
          {shown.filter((name) => name !== "awake").map((name) => (
            <div key={name}>
              <dt><i className={`part-${name}`} />{STAGE_NAMES[name]}</dt>
              <dd><Duration hours={stages[name]} /></dd>
            </div>
          ))}
        </dl>
      </>
    );
  }
  if (kind === "bars") {
    const most = Math.max(...values, 1);
    return (
      <Scrub label={label} rows={rows(metric.points)} bars>
        {(at) => (
          <div className="body-bars" aria-hidden="true">
            {metric.points.map((point, index) => (
              <i key={point.date} className={[index === metric.points.length - 1 && "now", index === at && "on"].filter(Boolean).join(" ") || undefined}
                style={{ height: `${((point.value ?? 0) / most) * 100}%` }} />
            ))}
          </div>
        )}
      </Scrub>
    );
  }
  if (!kind) return null;
  return (
    <Scrub label={label} rows={rows(kept)}>
      <Spark values={values} band={metric.normal} />
    </Scrub>
  );
}

/** Point at a tile's chart for the time and value under the mouse. A line marks the point on a line, and bars light the bar. A tap opens the full chart instead. */
export function Scrub({ label, rows, bars, touch, children }: { label: string; rows: { when: string; text: string }[]; bars?: boolean; touch?: boolean; children: ReactNode | ((at?: number) => ReactNode) }) {
  const [at, setAt] = useState<number>();
  const [barX, setBarX] = useState(0);
  const move = (event: PointerEvent<HTMLDivElement>) => {
    if ((!touch && event.pointerType !== "mouse") || rows.length < 2) return;
    const box = event.currentTarget.getBoundingClientRect();
    const fraction = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
    // The line runs from 2 to 98 of its 100 wide view box, as Spark draws it.
    const index = bars ? Math.min(rows.length - 1, Math.floor(fraction * rows.length)) : Math.round(Math.min(1, Math.max(0, (fraction - 0.02) / 0.96)) * (rows.length - 1));
    // Bars have gaps between them, so the tooltip anchors on the bar's own centre.
    const bar = bars ? event.currentTarget.querySelectorAll<HTMLElement>(".body-bars i")[index]?.getBoundingClientRect() : undefined;
    if (bar) setBarX(((bar.left + bar.width / 2 - box.left) / box.width) * 100);
    setAt(index);
  };
  const row = at === undefined ? undefined : rows[at];
  const x = at === undefined ? 0 : bars ? barX : 2 + (at / (rows.length - 1)) * 96;
  return (
    <div
      className={`tile-scrub${row ? " on" : ""}${bars ? " bars" : ""}`}
      style={{ "--x": `${x}%` } as CSSProperties}
      data-touch={touch || undefined}
      tabIndex={touch ? -1 : undefined}
      onPointerDown={touch ? (event) => {
        event.currentTarget.focus({ preventScroll: true });
        move(event);
      } : undefined}
      onPointerMove={move}
      onPointerLeave={(event) => { if (event.pointerType !== "touch") setAt(undefined); }}
      onPointerCancel={() => setAt(undefined)}
      onBlur={() => setAt(undefined)}
    >
      {typeof children === "function" ? children(at) : children}
      {row && (
        <div className="hover tile-hover" role="tooltip">
          <b>{row.when}</b>
          <span>{label}<i>{row.text}</i></span>
        </div>
      )}
    </div>
  );
}

/** How many saved lab results sit outside their printed range. Opens Labs. */
function LabsTile({ labs }: { labs?: Markers }) {
  const markers = labs?.markers ?? [];
  const out = markers.filter(outside);
  return (
    <a className="tile" href="#labs">
      <Label icon={ICONS.drop}>Labs</Label>
      {markers.length ? (
        <>
          <div className="tile-value big-number">{out.length}<span> of {markers.length} out</span></div>
          <div className="lab-split body-lab-split" aria-hidden="true">
            {[...markers].sort((a, b) => Number(outside(b)) - Number(outside(a))).map((row) => (
              <i key={row.marker} className={outside(row) ? "out" : ""} />
            ))}
          </div>
        </>
      ) : <div className="tile-name">Add report</div>}
    </a>
  );
}
