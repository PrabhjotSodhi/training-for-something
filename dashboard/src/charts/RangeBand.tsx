import { Fragment, type CSSProperties } from "react";
import { useRowHover } from "../cards/BarRows";
import "./chart.css";

type Props = { value: number | null; low: number | null; high: number | null; labelled?: boolean; past?: number[]; reading?: (value: number) => string };

/** Place the reading and the printed bounds on the same scale. With `past`, it is the vitals strip:
 * your normal as a tinted band, earlier readings as faint dots and the reading as the goal dot. */
export function RangeBand({ value, low, high, labelled = false, past, reading }: Props) {
  const hover = useRowHover();
  if (value === null || (low === null && high === null && !past)) return null;
  const ends = [value, low ?? value, high ?? value, ...(past ?? [])];
  const min = Math.min(...ends);
  const max = Math.max(...ends);
  const position = (n: number) => max === min ? 50 : 8 + 84 * (n - min) / (max - min);
  const left = low === null ? 0 : position(low);
  const right = high === null ? 100 : position(high);
  const bounds = [low !== null && "Low " + low, high !== null && "High " + high].filter(Boolean).join(", ");
  const banded = low !== null || high !== null;
  const points = [...new Set([...(past ?? []), value])].sort((a, b) => a - b);
  return <div className={"range-band" + (labelled ? " labelled" : "") + (past ? " vitals" : "")} role={reading ? "group" : "img"} aria-label={`Value ${value}. ${bounds}.`}>
    <div className="range-track">
      {banded && <i className="range-interval" style={{ left: left + "%", width: (right - left) + "%" }} />}
      {!past && low !== null && <i className="range-tick" style={{ left: left + "%" }} />}
      {!past && high !== null && <i className="range-tick" style={{ left: right + "%" }} />}
      {points.map((n, index) => {
        const key = String(n);
        const x = position(n);
        const text = reading?.(n);
        // Split the space between close dots so neither covers the other's target.
        const start = index ? (position(points[index - 1]) + x) / 2 : 0;
        const end = index + 1 < points.length ? (position(points[index + 1]) + x) / 2 : 100;
        return (
          <Fragment key={key}>
            <i className={n === value ? "range-dot" : "range-past"} style={{ left: x + "%" }} />
            {text && <>
              <span {...hover.bind(key)} className="range-hit" aria-label={text} role="group"
                style={{ left: `max(${start}%, ${x}% - var(--touch) / 2)`, right: `max(${100 - end}%, ${100 - x}% - var(--touch) / 2)` }} />
              {hover.open === key && (
                <div className="range-tip" data-side={x > 50 ? "left" : "right"} style={{ "--dot": x + "%" } as CSSProperties}>
                  {hover.tip(key, text)}
                </div>
              )}
            </>}
          </Fragment>
        );
      })}
    </div>
    {labelled && <div className="range-labels">
      <span>{low !== null && "Low " + low}</span><span>{high !== null && "High " + high}</span>
    </div>}
  </div>;
}
