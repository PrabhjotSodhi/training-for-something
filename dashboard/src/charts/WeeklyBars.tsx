import { Bar, ComposedChart, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts";
import { ChartFrame, day, gutter, HEIGHT, MARGIN } from "./ChartFrame";

/** One goal coloured bar per week, oldest first, with the week's total on hover. `usual` adds a dashed line labelled Usual, like the trend chart. */
export function WeeklyBars({ weeks, values, verb, unit, format, endLabel, usual }: {
  weeks: string[];
  endLabel?: string;
  usual?: number;
  values: (number | null)[];
  verb: string;
  unit: string;
  format: (value: number) => string;
}) {
  const rows = weeks.map((date, index) => ({ index, date, value: values[index] }));
  const high = Math.max(...values.map((value) => value ?? 0));
  const top = high * 1.15 || 1;
  const at = (value: number) => MARGIN + ((top - value) / top) * (HEIGHT - MARGIN * 2);
  const labels = !high ? [] : usual === undefined ? gutter(high, 0, 0, top, format) : [
    { text: format(high), top: at(high) - 8 },
    { text: "Usual", top: at(usual) - 8 },
    { text: format(0), top: at(0) - 8 },
  ].filter((label, index, all) => index === 1 || Math.abs(label.top - all[1].top) >= 16);
  return (
    <ChartFrame start={weeks[0]} endLabel={endLabel} labels={labels}>
      <ComposedChart data={rows} margin={{ top: MARGIN, right: 0, bottom: MARGIN, left: 0 }}>
        <XAxis dataKey="index" type="number" domain={[-0.5, rows.length - 0.5]} hide />
        <YAxis domain={[0, top]} hide />
        <Tooltip
          isAnimationActive={false}
          cursor={{ fill: "var(--fill)" }}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as (typeof rows)[number] | undefined;
            if (!active || !row?.value) return null;
            return (
              <div className="hover" role="tooltip">
                <b>Week of {day(row.date)}</b>
                <span>
                  {verb}<i>{format(row.value)} {unit}</i>
                </span>
                {usual !== undefined && <span>Usual<i>{format(usual)} {unit}</i></span>}
              </div>
            );
          }}
        />
        <Bar dataKey="value" fill="var(--goal)" maxBarSize={18} radius={[4, 4, 0, 0]} isAnimationActive={false} />
        {usual !== undefined && <ReferenceLine y={usual} stroke="var(--faint)" strokeDasharray="3 3" />}
      </ComposedChart>
    </ChartFrame>
  );
}
