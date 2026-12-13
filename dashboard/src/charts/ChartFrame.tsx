import { createContext, useContext, type ReactElement } from "react";
import { ResponsiveContainer } from "recharts";
import "./chart.css";

export const HEIGHT = 150;
export const MARGIN = 12;

export const day = (date: string) =>
  new Date(`${date}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** One label for a flat series. Distinct limits stay at least 16 px apart. */
export function gutter(
  high: number,
  low: number,
  bottom: number,
  top: number,
  format: (value: number) => string,
  height = HEIGHT,
) {
  const at = (value: number) => MARGIN + ((top - value) / (top - bottom)) * (height - MARGIN * 2);
  const middle = (at(high) + at(low)) / 2;
  if (format(high) === format(low)) return [{ text: format(high), top: middle }];
  const half = Math.max(8, (at(low) - at(high)) / 2);
  return [
    { text: format(high), top: middle - half },
    { text: format(low), top: middle + half },
  ];
}

type ChartFrameProps = {
  labels: { text: string; top: number }[];
  children: ReactElement;
  height?: number;
} & ({ start: string; endLabel?: string } | { timeLabels: string[] });

/** The last day of a picked period that ends before today. Charts inside end there and label its date. */
export const ChartEnd = createContext<string | undefined>(undefined);

/** The plot, its right gutter and the date or elapsed time labels below it. */
export function ChartFrame({ labels, children, height = HEIGHT, ...axis }: ChartFrameProps) {
  const end = useContext(ChartEnd);
  const ticks = "timeLabels" in axis ? axis.timeLabels : [day(axis.start), axis.endLabel ?? (end ? day(end) : "Today")];
  const single = ticks.length === 2 && ticks[0] === ticks[1];
  return (
    <>
      <div className="chart-plot" style={{ height }}>
        <div className="chart-area">
          <ResponsiveContainer width="100%" height={height}>
            {children}
          </ResponsiveContainer>
        </div>
        <div className="chart-gutter">
          {labels.map((label) => (
            <span key={label.text + label.top} style={{ top: label.top }}>
              {label.text}
            </span>
          ))}
        </div>
      </div>
      <div className="chart-x" style={single ? { justifyContent: "center" } : undefined}>
        {(single ? ticks.slice(0, 1) : ticks).map((tick, i) => <span key={i}>{tick}</span>)}
      </div>
    </>
  );
}
