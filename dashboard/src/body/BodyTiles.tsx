import { useEffect, useState, type ReactNode } from "react";
import { STAGES } from "../cards/Sleep";
import { getJson } from "../http";
import { outside, type Markers } from "../labs/types";
import { icons, Label, Spark } from "../today/Tiles";
import { GROUPS, hoursMinutes, METRICS, number, unitOf, type Body, type BodyMetric, type Icon } from "./groups";
import "../cards/sleep.css";
import "../labs/labs.css";
import "../today/tiles.css";
import "./body.css";

export const ICONS: Record<Icon, ReactNode> = {
  ...icons,
  flame: <path d="M12 21a6 6 0 0 0 6-6c0-4-3-6-4-10-2 2-3 4-3 6-1-1-1.5-2-1.5-3C7.5 10 6 12.5 6 15a6 6 0 0 0 6 6Z" />,
  drop: <path d="M12 3.5s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11Z" />,
  lungs: <path d="M12 4v8m0 0c-1 1.5-3 2-4 2M12 12c1 1.5 3 2 4 2M8.5 7C6 7 4 11 4 16c0 2 1 3 2.5 3S9 18 9 16V8.5M15.5 7C18 7 20 11 20 16c0 2-1 3-2.5 3S15 18 15 16V8.5" />,
  thermo: <path d="M10 14.5V5a2 2 0 0 1 4 0v9.5a4 4 0 1 1-4 0ZM12 9v7" />,
};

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
            <div className="body-grid">
              {tiles.map((metric) => <MetricTile key={metric.key} metric={metric} />)}
              {blood && <LabsTile labs={labs} />}
            </div>
          </section>
        );
      })}
    </div>
  );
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
