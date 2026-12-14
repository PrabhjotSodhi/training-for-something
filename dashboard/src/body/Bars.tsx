import { Bar, BarChart, Cell, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts";
import { ChartFrame, day, gutter, MARGIN } from "../charts/ChartFrame";
import { STAGES } from "../cards/Sleep";
import type { BodyPoint, Kind } from "./groups";

type BarsProps = {
  kind: Exclude<Kind, "line">;
  points: BodyPoint[];
  name: string;
  format: (value: number) => string;
  height: number;
  endLabel?: string;
};

const STAGE_FILL: Record<string, string> = {
  deep: "var(--stage-deep)",
  core: "var(--goal)",
  rem: "var(--stage-rem)",
  awake: "var(--stage-awake)",
};

/** Bars a day or a week. bars: the last in goal colour and a dashed average. stack: sleep stages. range: low to high. */
export function Bars({ kind, points, name, format, height, endLabel }: BarsProps) {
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
      <BarChart data={rows} margin={{ top: MARGIN, right: 0, bottom: MARGIN, left: 0 }} barCategoryGap="30%">
        <XAxis dataKey="date" hide />
        <YAxis domain={[bottom, top]} hide />
        <Tooltip
          isAnimationActive={false}
          cursor={{ fill: "var(--fill)" }}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as (typeof rows)[number] | undefined;
            if (!active || !row) return null;
            return (
              <div className="hover" role="tooltip">
                <b>{day(row.date)}</b>
                <span>{name}<i>{row.value == null ? "No data" : format(row.value)}</i></span>
                {kind === "range" && row.low != null && <span>Low<i>{format(row.low)}</i></span>}
                {kind === "range" && row.high != null && <span>High<i>{format(row.high)}</i></span>}
              </div>
            );
          }}
        />
        {kind === "bars" && (
          <Bar dataKey="value" radius={5} isAnimationActive={false}>
            {rows.map((row, index) => <Cell key={row.date} fill={index === last ? "var(--goal)" : "var(--goal-band)"} />)}
          </Bar>
        )}
        {kind === "range" && (
          <Bar dataKey="span" radius={6} isAnimationActive={false}>
            {rows.map((row, index) => <Cell key={row.date} fill={index === last ? "var(--goal)" : "var(--goal-band)"} />)}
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
