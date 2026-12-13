import { useState, type PointerEvent } from "react";
import { Chevron } from "../ui/MonthGrid";
import { Bar, BarChart, Cell, Rectangle, ReferenceLine, Tooltip, XAxis, YAxis, type BarShapeProps } from "recharts";
import { ChartFrame, day, gutter, MARGIN } from "../charts/ChartFrame";
import { STAGES } from "../cards/Sleep";
import { number, shiftDate, spanDays, type BodyChart, type BodyPoint, type Kind } from "./groups";

type BarsProps = {
  kind: Exclude<Kind, "line">;
  points: BodyPoint[];
  name: string;
  format: (value: number) => string;
  height: number;
  endLabel?: string;
  selected?: number;
};

const STAGE_FILL: Record<string, string> = {
  deep: "var(--stage-deep)",
  core: "var(--goal)",
  rem: "var(--stage-rem)",
  awake: "var(--stage-awake)",
};

function HeartBar({ x = 0, y = 0, width = 0, height = 0, payload, fill }: BarShapeProps) {
  const { value, low, high } = payload as BodyPoint;
  if (low == null || high == null || value == null) return null;
  const ratio = high === low ? 0.5 : Math.max(0, Math.min(1, (high - value) / (high - low)));
  return (
    <g>
      <Rectangle x={x} y={y} width={width} height={height} radius={6} fill={fill} />
      <circle cx={x + width / 2} cy={y + height * ratio} r={Math.min(3, width / 2)} fill={fill === "var(--goal)" ? "var(--card)" : "var(--goal)"} />
    </g>
  );
}

/** Select by horizontal position anywhere in the plot. The arrows also reach dense weeks. */
export function HeartChart({ chart, endLabel }: { chart: BodyChart; endLabel?: string }) {
  const [at, select] = useState<number>();
  const { points, average, end } = chart;
  const point = at == null ? average : points[at];
  const weekly = spanDays(chart.start, end) > 30;
  const next = at == null ? undefined : points[at + 1];
  const until = next ? shiftDate(next.date, -1) : end;
  const date = point.date === until ? day(point.date) : `${day(point.date)} – ${day(until)}`;
  const scrub = (event: PointerEvent<HTMLDivElement>) => {
    if (!event.isPrimary) return;
    const plot = event.currentTarget.querySelector(".chart-area")!.getBoundingClientRect();
    const index = Math.floor((event.clientX - plot.left) / plot.width * points.length);
    select(Math.max(0, Math.min(points.length - 1, index)));
  };
  const step = (delta: number) => {
    const first = delta < 0 ? points.length - 1 : 0;
    select(at == null ? first : Math.max(0, Math.min(points.length - 1, at + delta)));
  };
  return (
    <div className="card metric-chart heart-chart" onKeyDown={(event) => {
      if (event.key === "Escape" && at != null) {
        event.preventDefault();
        select(undefined);
      }
      if (event.key === "ArrowLeft") step(-1);
      if (event.key === "ArrowRight") step(1);
    }}>
      <div className="metric-hero" aria-live="polite" aria-atomic="true">
        <div>
          <p className="metric-key"><i className="key-now" />Average</p>
          <div className="tile-value">
            {point.value == null ? "—" : <>{number(point.value)}<span> bpm</span></>}
          </div>
        </div>
        <div className="metric-side">
          <p className="metric-key"><i className="key-normal" />Range</p>
          <b>{point.low == null || point.high == null ? "—" : `${number(point.low)}–${number(point.high)} bpm`}</b>
        </div>
      </div>
      <div className="heart-step">
        <button type="button" className="metric-arrow" aria-label="Previous reading" disabled={at === 0}
          onClick={() => step(-1)}><Chevron /></button>
        {at == null ? <span>{weekly ? "Weekly" : "Daily"}</span> : (
          <button type="button" aria-label={`${date}, reset to average`} onClick={() => select(undefined)}>
            {date} <span aria-hidden="true">×</span>
          </button>
        )}
        <button type="button" className="metric-arrow" aria-label="Next reading" disabled={at === points.length - 1}
          onClick={() => step(1)}><Chevron next /></button>
      </div>
      <div className="heart-plot" onPointerDown={scrub} onPointerMove={scrub}
        onPointerCancel={() => select(undefined)}
        onPointerLeave={(event) => { if (event.pointerType === "mouse") select(undefined); }}>
        <Bars kind="range" points={points} name="Heart rate" format={number} height={200} endLabel={endLabel} selected={at} />
      </div>
    </div>
  );
}

/** Bars a day or a week. bars: the last in goal colour and a dashed average. stack: sleep stages. range: low to high. */
export function Bars({ kind, points, name, format, height, endLabel, selected }: BarsProps) {
  const rows = points.map((point) => ({ ...point, ...point.stages, span: point.low == null ? null : [point.low, point.high] }));
  const shown = points.filter((point) => point.value != null);
  const tops = shown.map((point) => (kind === "range" ? point.high! : kind === "stack" ? total(point) : point.value!));
  const lows = shown.map((point) => (kind === "range" ? point.low! : 0));
  const average = shown.reduce((sum, point) => sum + point.value!, 0) / (shown.length || 1);
  const highest = Math.max(...tops, 1);
  // Amount bars start at zero and end on a round value, so the axis reads 0 to 8 h or 0 to 15,000.
  const top = kind === "stack" ? Math.ceil(highest) : kind === "bars" ? roundUp(highest) : highest * 1.08;
  const bottom = kind === "range" && shown.length ? Math.min(...lows) * 0.85 : 0;
  const axis = (value: number) => (value === 0 ? "0" : kind === "stack" ? `${value} h` : format(value));
  const labels = !shown.length
    ? []
    : kind === "range"
      ? gutter(highest, Math.min(...lows), bottom, top, format, height)
      : gutter(top, 0, 0, top, axis, height);
  const last = rows.length - 1;

  return (
    <ChartFrame start={points[0].date} labels={labels} height={height} endLabel={endLabel}>
      <BarChart data={rows} margin={{ top: MARGIN, right: 0, bottom: MARGIN, left: 0 }} barCategoryGap={kind === "range" ? "16%" : "30%"} accessibilityLayer={kind !== "range"}>
        <XAxis dataKey="date" hide />
        <YAxis domain={[bottom, top]} hide />
        {kind !== "range" && <Tooltip
          isAnimationActive={false}
          cursor={{ fill: "var(--fill)" }}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as (typeof rows)[number] | undefined;
            if (!active || !row) return null;
            return (
              <div className="hover" role="tooltip">
                <b>{day(row.date)}</b>
                <span>{name}<i>{row.value == null ? "No data" : format(row.value)}</i></span>
              </div>
            );
          }}
        />}
        {kind === "bars" && (
          <Bar dataKey="value" radius={5} isAnimationActive={false}>
            {rows.map((row, index) => <Cell key={row.date} fill={index === last ? "var(--goal)" : "var(--goal-band)"} />)}
          </Bar>
        )}
        {kind === "range" && (
          <Bar dataKey="span" shape={HeartBar} minPointSize={3} maxBarSize={16} isAnimationActive={false}>
            {rows.map((row, index) => (
              <Cell key={row.date} fill={index === selected ? "var(--goal)" : "var(--goal-band)"} />
            ))}
          </Bar>
        )}
        {kind === "stack" &&
          STAGES.map((stage, index) => (
            <Bar key={stage} dataKey={stage} stackId="night" fill={STAGE_FILL[stage]} isAnimationActive={false}
              radius={index === STAGES.length - 1 ? [4, 4, 0, 0] : index === 0 ? [0, 0, 4, 4] : 0} />
          ))}
        {kind === "bars" && shown.length > 0 && (
          <ReferenceLine y={average} stroke="var(--ink)" strokeWidth={1.5} strokeDasharray="4 4" ifOverflow="extendDomain" />
        )}
      </BarChart>
    </ChartFrame>
  );
}

const roundUp = (value: number) => {
  const step = 10 ** Math.floor(Math.log10(value)) / 2;
  return Math.ceil(value / step) * step;
};

const total = (point: BodyPoint) => Object.values(point.stages ?? {}).reduce((sum, hours) => sum + hours, 0) || point.value!;
