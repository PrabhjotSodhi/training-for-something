import { Area, ComposedChart, Line, ReferenceArea, ReferenceDot, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts";
import { ChartFrame, day, gutter, HEIGHT, MARGIN } from "./ChartFrame";

const DAY = 86_400_000;

type Reading = { value: number | null; low?: number | null; high?: number | null };

export type LinePoint = Reading & { date: string };

type DateSeries = {
  points: LinePoint[];
  /** The left and right edge dates. The right edge is labelled Today. */
  start: string;
  end: string;
  /** Readings up to this many days apart are joined by a line. */
  joinDays: number;
  endLabel?: string;
};

type ElapsedSeries = {
  seconds: number[];
  values: (number | null)[];
  /** Each reading's lowest and highest, drawn as a band around the line. */
  lows?: (number | null)[];
  highs?: (number | null)[];
  /** Stretches from one second to another, shaded behind the line. */
  shade?: [number, number][];
  duration: number;
  clock: (second: number) => string;
};

type LineChartProps = (DateSeries | ElapsedSeries) & {
  /** The reading's name in the hover, like "Resting HR". */
  name: string;
  format: (value: number) => string;
  unit?: string;
  height?: number;
  /** A dashed line labelled Usual at this value. The gutter then labels it and the highest and lowest readings. */
  usual?: number;
};

const time = (date: string) => Date.parse(`${date}T00:00`);

/** The line every card uses: an optional normal band, goal colour outside it and a halo on the latest reading. */
export function LineChart({ name, format, unit, height = HEIGHT, usual, ...series }: LineChartProps) {
  const elapsed = "seconds" in series;
  const axis = elapsed
    ? { timeLabels: [0, series.duration / 2, series.duration].map(series.clock) }
    : { start: series.start, endLabel: series.endLabel };
  // Same-day readings get a 1 ms nudge. Workout readings use their recorded seconds.
  const points: (Reading & { x: number; date?: string })[] = elapsed
    ? series.seconds.map((x, index) => ({ x, value: series.values[index] ?? null, low: series.lows?.[index], high: series.highs?.[index] }))
    : series.points.map((point, index) => ({ ...point, x: time(point.date) + index }));
  const domain = elapsed ? [0, series.duration]
    : series.start === series.end && points.length === 1
      ? [time(series.start) - 1, time(series.end) + 1]
      : [time(series.start), time(series.end) + points.length];
  const rows = points.map((point, index) => ({
    ...point,
    index,
    band: point.low == null || point.high == null ? null : [point.low, point.high],
  }));
  const readings = rows.filter((row) => row.value !== null);
  const segments: number[] = [];
  let group = -1;
  readings.forEach((row, position) => {
    const prev = readings[position - 1];
    if (!prev || (elapsed
      ? row.index > prev.index + 1
      : time(row.date!) - time(prev.date!) > series.joinDays * DAY)) group += 1;
    segments[row.index] = group;
  });
  const groups = Array.from({ length: group + 1 }, (_, number) => number);
  const withSegments = rows.map((row) => {
    const own = segments[row.index];
    if (own === undefined) return row;
    const near = [rows[row.index - 1], row, rows[row.index + 1]].filter(
      (other) => other && segments[other.index] === own,
    );
    const outside = near.some(
      (other) => (other.low != null && other.value! < other.low) || (other.high != null && other.value! > other.high),
    );
    return { ...row, [`in${own}`]: row.value, [`out${own}`]: outside ? row.value : null };
  });

  const last = readings.at(-1);
  const banded = readings.filter((row) => row.low != null && row.high != null).at(-1);
  const values = readings.flatMap((row) => [row.value!, ...[row.low, row.high].filter((n): n is number => n != null)]);
  const span = Math.max(...values) - Math.min(...values) || 1;
  // A dated line keeps room for its band. Elapsed readings fill the plot.
  const pad = span * (elapsed ? 0.08 : 0.35);
  const bottom = Math.min(...values) - pad;
  const top = Math.max(...values) + pad;
  const at = (value: number) => MARGIN + ((top - value) / (top - bottom)) * (height - MARGIN * 2);
  const shown = readings.map((row) => row.value!);
  const labels = !last
    ? []
    : usual !== undefined
      ? [
          { text: format(Math.max(...shown)), top: at(Math.max(...shown)) - 8 },
          { text: "Usual", top: at(usual) - 8 },
          { text: format(Math.min(...shown)), top: at(Math.min(...shown)) - 8 },
        ].filter((label, index, all) => index === 1 || Math.abs(label.top - all[1].top) >= 16)
      : banded
        ? gutter(banded.high!, banded.low!, bottom, top, format, height)
        : gutter(Math.max(...values), Math.min(...values), bottom, top, format, height);
  const hasDot = (index: number) =>
    (!elapsed && series.joinDays > 1) || (segments[index - 1] !== segments[index] && segments[index + 1] !== segments[index]);
  const withUnit = (value: number) => (unit ? `${format(value)} ${unit}` : format(value));

  const low = Math.min(...values);
  const high = Math.max(...values);
  const levels = !elapsed || !last ? [] : [high, (high + low) / 2, low]
    .filter((value, i, all) => !i || format(value) !== format(all[i - 1]));

  return (
    <ChartFrame {...axis} labels={elapsed ? levels.map((value) => ({ text: withUnit(value), top: at(value) })) : labels} height={height}>
      <ComposedChart data={withSegments} margin={{ top: MARGIN, right: 0, bottom: MARGIN, left: 0 }}>
        <XAxis dataKey="x" type="number" domain={domain} hide />
        <YAxis domain={[bottom, top]} hide />
        {elapsed && series.shade?.map(([from, to], index) => <ReferenceArea key={index} x1={from} x2={to} fill="var(--goal-soft)" fillOpacity={1} ifOverflow="hidden" />)}
        {levels.map((value) => <ReferenceLine key={value} y={value} stroke="var(--line)" strokeDasharray="3 3" />)}
        <Area
          dataKey="band"
          type="monotone"
          stroke="none"
          fill="var(--goal-soft)"
          fillOpacity={1}
          isAnimationActive={false}
          activeDot={false}
        />
        {usual !== undefined && <ReferenceLine y={usual} stroke="var(--faint)" strokeDasharray="3 3" />}
        <Tooltip
          isAnimationActive={false}
          cursor={{ stroke: "var(--faint)", strokeWidth: 1 }}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as (typeof rows)[number] | undefined;
            if (!active || !row) return null;
            return (
              <div className="hover" role="tooltip">
                <b>{elapsed ? series.clock(row.x) : day(row.date!)}</b>
                <span>
                  {name}
                  <i>{row.value === null ? "No data" : withUnit(row.value)}</i>
                </span>
                {row.low != null && <span>Low<i>{format(row.low)}</i></span>}
                {row.high != null && <span>High<i>{format(row.high)}</i></span>}
              </div>
            );
          }}
        />
        {groups.map((each) => (
          <Line
            key={`in${each}`}
            dataKey={`in${each}`}
            type="monotone"
            stroke={elapsed ? "var(--goal)" : "var(--ink)"}
            strokeWidth={2.25}
            strokeLinecap="round"
            connectNulls
            isAnimationActive={false}
            dot={(dot) =>
              dot.value != null && hasDot(dot.index) ? (
                <circle key={dot.index} cx={dot.cx} cy={dot.cy} r={3} className="chart-dot" />
              ) : (
                <g key={dot.index} />
              )
            }
            activeDot={{ r: 4, fill: "var(--ink)", stroke: "var(--card)", strokeWidth: 2 }}
          />
        ))}
        {groups.map((each) => (
          <Line
            key={`out${each}`}
            dataKey={`out${each}`}
            type="monotone"
            stroke="var(--goal)"
            strokeWidth={2.75}
            strokeLinecap="round"
            isAnimationActive={false}
            dot={false}
            activeDot={false}
          />
        ))}
        {last && (
          <ReferenceDot
            x={last.x}
            y={last.value!}
            ifOverflow="visible"
            shape={({ cx, cy }: { cx?: number; cy?: number }) => (
              <g>
                <circle cx={cx} cy={cy} r={11} className="chart-halo" />
                <circle cx={cx} cy={cy} r={5.5} className="chart-today" />
              </g>
            )}
          />
        )}
      </ComposedChart>
    </ChartFrame>
  );
}
