import { useEffect, useState, type CSSProperties } from "react";
import { STAGES } from "../cards/Sleep";
import { getJson } from "../http";
import { outside, type Markers } from "../labs/types";
import { icons, Label, Spark } from "../today/Tiles";
import { GROUPS, hoursMinutes, METRICS, number, unitOf, type Body, type BodyMetric, type Icon } from "./groups";
import "../cards/sleep.css";
import "../labs/labs.css";
import "../today/tiles.css";
import "./body.css";
import { Droplet, Flame, Thermometer, Wind, type LucideIcon } from "lucide-react";

export const ICONS: Record<Icon, LucideIcon> = { ...icons, flame: Flame, drop: Droplet, lungs: Wind, thermo: Thermometer };

/** Every body metric TFS has, grouped, as small tiles. Each tile opens its full chart. */
export function BodyTiles() {
  const [body, setBody] = useState<Body>();
  const [labs, setLabs] = useState<Markers>();
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    getJson<Body>("/api/body", { signal: abort.signal }).then(setBody, (reason: Error) => {
      if (!abort.signal.aborted) setError(reason.message);
    });
    getJson<Markers>("/api/labs", { signal: abort.signal }).then(setLabs, () => undefined);
    return () => abort.abort();
  }, []);

  if (error) return <p className="error">The page cannot reach TFS: {error}</p>;
  if (!body) return <div className="body-grid"><div className="tile body-wait" /><div className="tile body-wait" /></div>;
  const byKey = new Map(body.metrics.map((metric) => [metric.key, metric]));
  return (
    <div className="body-groups">
      {GROUPS.map(([name, keys]) => {
        const tiles = keys.flatMap((key) => byKey.get(key) ?? []);
        const blood = name === "Blood";
        if (!tiles.length && !blood) return null;
        return (
          <section key={name} className="body-group">
            <h2 className="body-group-name">{name}</h2>
            <div className="body-grid" style={{ "--desktop-columns": columns(tiles, blood) } as CSSProperties}>
              {tiles.map((metric) => <MetricTile key={metric.key} metric={metric} />)}
              {blood && <LabsTile labs={labs} />}
            </div>
          </section>
        );
      })}
    </div>
  );
}

/** Desktop columns that split a group into rows of near equal size: 5 tiles sit 3 and 2, never 4 and 1. The sleep tile counts as 2. */
function columns(tiles: BodyMetric[], blood: boolean) {
  const units = tiles.length + Number(blood) + tiles.filter((metric) => METRICS[metric.key].kind === "stack").length;
  return Math.ceil(units / Math.ceil(units / 4));
}

function MetricTile({ metric }: { metric: BodyMetric }) {
  const info = METRICS[metric.key];
  const value = metric.latest.value ?? 0;
  const content = (
    <>
      <Label icon={ICONS[info.icon]}>{info.label}</Label>
      {info.kind === "stack" ? <Asleep hours={value} /> : (
        <div className="tile-value">
          {number(value)}
          {unitOf(metric.unit) && <span> {unitOf(metric.unit)}</span>}
        </div>
      )}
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

function Asleep({ hours }: { hours: number }) {
  const [h, m] = hoursMinutes(hours);
  return (
    <div className="tile-value">
      {h}<span> h </span>{m > 0 && <>{m}<span> min</span></>}
    </div>
  );
}

const STAGE_NAMES: Record<string, string> = { deep: "Deep", core: "Core", rem: "REM", awake: "Awake" };

function TileChart({ metric }: { metric: BodyMetric }) {
  const kind = METRICS[metric.key].kind;
  const values = metric.points.flatMap((point) => (point.value == null ? [] : [point.value]));
  if (kind === "stack") {
    const stages = metric.latest.stages ?? {};
    const shown = STAGES.filter((name) => stages[name]);
    return (
      <>
        <div className="tile-stages" aria-hidden="true">
          {shown.map((name) => <i key={name} className={`part-${name}`} style={{ flexGrow: stages[name] }} />)}
        </div>
        <ul className="body-key">
          {shown.filter((name) => name !== "awake").map((name) => {
            const [h, m] = hoursMinutes(stages[name]);
            return <li key={name}><i className={`part-${name}`} />{STAGE_NAMES[name]} {h} h {String(m).padStart(2, "0")}</li>;
          })}
        </ul>
      </>
    );
  }
  if (kind === "bars") {
    const most = Math.max(...values, 1);
    return (
      <div className="body-bars" aria-hidden="true">
        {metric.points.map((point, index) => (
          <i key={point.date} className={index === metric.points.length - 1 ? "now" : undefined}
            style={{ height: `${((point.value ?? 0) / most) * 100}%` }} />
        ))}
      </div>
    );
  }
  if (!kind) return null;
  return <Spark values={values} band={metric.normal} />;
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
          <div className="tile-value">{out.length}<span> of {markers.length} out</span></div>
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
