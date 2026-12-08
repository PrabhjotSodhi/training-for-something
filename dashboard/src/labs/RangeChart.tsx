import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { HEIGHT } from "../charts/ChartFrame";
import "../charts/chart.css";

// The printed range is the middle 60% of the box. The pale strips above and below mean outside.
const TOP = 0.2;
const MID = 0.6;

export type RangePoint = { value: number; date?: string };

type Props = {
  points: RangePoint[];
  low: number | null;
  high: number | null;
  /** The latest result sits outside its printed range, from the report's own status. */
  out: boolean;
  /** The marker page version: full width, gutter labels, dates and a hover. */
  large?: { name: string; unit: string | null; range: string | null; date: (day: string) => string };
};

/** One drawing for every Labs range: a goal tinted box, the printed range as a deeper block, and the results as a line. */
export function RangeChart({ points, low, high, out, large }: Props) {
  const clip = useId();
  const area = useRef<HTMLDivElement>(null);
  const [measured, setMeasured] = useState(0);
  const [active, setActive] = useState<number>();
  useEffect(() => {
    if (!large || !area.current) return;
    const observer = new ResizeObserver(([entry]) => setMeasured(entry.contentRect.width));
    observer.observe(area.current);
    return () => observer.disconnect();
  }, [large]);

  const width = large ? measured : 96;
  const height = large ? HEIGHT : 48;
  const values = points.map((point) => point.value);
  // A one-sided range runs to its open edge, so the scale needs a stand-in for the missing bound.
  const floor = low ?? (high === null ? Math.min(...values) : Math.min(0, ...values));
  const ceiling = high ?? (low === null ? Math.max(...values) : Math.max(low * 2, ...values));
  const y = (value: number) => {
    if (high !== null && value > high) return height * TOP * 0.45;
    if (low !== null && value < low) return height * (TOP + MID + (1 - TOP - MID) * 0.55);
    const share = ceiling === floor ? 0.5 : (ceiling - value) / (ceiling - floor);
    return height * (TOP + 0.08 + share * (MID - 0.16));
  };
  const times = points.map((point) => (point.date ? new Date(point.date + "T12:00").getTime() : 0));
  const pad = large ? 12 : 10;
  const x = (index: number) => {
    if (points.length === 1) return width / 2;
    const span = large ? (times[index] - times[0]) / (times[times.length - 1] - times[0] || 1) : index / (points.length - 1);
    return pad + span * (width - pad * 2);
  };
  const xy = points.map((point, index) => [x(index), y(point.value)] as const);
  const blockTop = high === null ? 0 : height * TOP;
  const blockBottom = low === null ? height : height * (TOP + MID);
  const [lastX, lastY] = xy[xy.length - 1] ?? [0, 0];

  const svg = width > 0 && points.length > 0 && (
    <svg width={width} height={height} className="lab-range" aria-hidden={!large}
      role={large ? "img" : undefined} aria-label={large ? `${large.name} results against the printed range` : undefined}>
      <clipPath id={clip}><rect width={width} height={height} rx="6" /></clipPath>
      <g clipPath={`url(#${clip})`}>
        <rect width={width} height={height} fill="var(--goal-soft)" />
        {(low !== null || high !== null) && <rect y={blockTop} width={width} height={blockBottom - blockTop} fill="var(--goal-band)" />}
      </g>
      {active !== undefined && <line className="lab-range-guide" x1={xy[active][0]} x2={xy[active][0]} y1={0} y2={height} />}
      {xy.length > 1 && (
        <polyline points={xy.map((point) => point.join(",")).join(" ")} fill="none" stroke="var(--goal-ink)"
          strokeWidth={large ? 2.25 : 2} strokeLinejoin="round" strokeLinecap="round" />
      )}
      {xy.slice(0, -1).map(([cx, cy], index) => <circle key={index} cx={cx} cy={cy} r={large ? 3 : 2.5} fill="var(--goal-ink)" />)}
      <circle cx={lastX} cy={lastY} r={large ? 6 : 5.5} strokeWidth="2.5"
        fill={out ? "var(--goal)" : "var(--card)"} stroke={out ? "var(--card)" : "var(--goal-ink)"} />
    </svg>
  );
  if (!large) return <span className="lab-thumb">{svg}</span>;

  const nearest = (event: PointerEvent<HTMLDivElement>) => {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left;
    let best = 0;
    xy.forEach(([cx], index) => { if (Math.abs(cx - left) < Math.abs(xy[best][0] - left)) best = index; });
    setActive(best);
  };
  const step = (event: KeyboardEvent<HTMLDivElement>) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    setActive((index) => Math.min(points.length - 1, Math.max(0, (index ?? points.length - 1) + move)));
  };
  const shown = active === undefined ? undefined : points[active];
  const labels = [high !== null && { text: String(high), top: blockTop }, low !== null && { text: String(low), top: blockBottom }]
    .filter((label) => label !== false);
  return (
    <>
      <div className="chart-plot" style={{ height }}>
        <div className="chart-area lab-range-area" ref={area} tabIndex={0} onPointerMove={nearest} onPointerLeave={() => setActive(undefined)}
          onFocus={() => setActive(points.length - 1)} onBlur={() => setActive(undefined)} onKeyDown={step}>
          {svg}
          {shown && active !== undefined && (
            <div className={`hover lab-range-hover${xy[active][0] > width / 2 ? " left" : ""}`} role="tooltip" style={{ left: xy[active][0], top: xy[active][1] }}>
              {shown.date && <b>{large.date(shown.date)}</b>}
              <span>{large.name}<i>{shown.value}{large.unit ? ` ${large.unit}` : ""}</i></span>
              <span>Range<i>{large.range ?? "Not printed"}</i></span>
            </div>
          )}
        </div>
        <div className="chart-gutter">
          {labels.map((label) => <span key={label.text} style={{ top: label.top }}>{label.text}</span>)}
        </div>
      </div>
      {points[0].date && (
        <div className="chart-x">
          <span>{large.date(points[0].date)}</span>
          {points.length > 1 && <span>{large.date(points[points.length - 1].date!)}</span>}
        </div>
      )}
    </>
  );
}
