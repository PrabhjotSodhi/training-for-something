import { Bar, ComposedChart, Tooltip, XAxis, YAxis } from "recharts";
import { ChartFrame, day, gutter, MARGIN } from "./ChartFrame";

/** One goal coloured bar per week, oldest first, with the week's total on hover. */
export function WeeklyBars({ weeks, values, verb, unit, format, endLabel }: {
  weeks: string[];
  endLabel?: string;
  values: (number | null)[];
  verb: string;
  unit: string;
  format: (value: number) => string;
}) {
  const rows = weeks.map((date, index) => ({ index, date, value: values[index] }));
  const high = Math.max(...values.map((value) => value ?? 0));
  const top = high * 1.15 || 1;
  return (
    <ChartFrame start={weeks[0]} endLabel={endLabel} labels={high ? gutter(high, 0, 0, top, format) : []}>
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
              </div>
            );
          }}
        />
        <Bar dataKey="value" fill="var(--goal)" maxBarSize={18} radius={[4, 4, 0, 0]} isAnimationActive={false} />
      </ComposedChart>
    </ChartFrame>
  );
}
