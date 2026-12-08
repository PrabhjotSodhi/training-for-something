import "./chart.css";

type Props = { value: number | null; low: number | null; high: number | null; labelled?: boolean; past?: number[] };

/** Place the reading and the printed bounds on the same scale. With `past`, it is the vitals strip:
 * your normal as a tinted band, earlier readings as faint dots and the reading as the goal dot. */
export function RangeBand({ value, low, high, labelled = false, past }: Props) {
  if (value === null || (low === null && high === null && !past)) return null;
  const ends = [value, low ?? value, high ?? value, ...(past ?? [])];
  const min = Math.min(...ends);
  const max = Math.max(...ends);
  const position = (n: number) => max === min ? 50 : 8 + 84 * (n - min) / (max - min);
  const left = low === null ? 0 : position(low);
  const right = high === null ? 100 : position(high);
  const bounds = [low !== null && "Low " + low, high !== null && "High " + high].filter(Boolean).join(", ");
  const banded = low !== null || high !== null;
  return <div className={"range-band" + (labelled ? " labelled" : "") + (past ? " vitals" : "")} role="img" aria-label={`Value ${value}. ${bounds}.`}>
    <div className="range-track">
      {banded && <i className="range-interval" style={{ left: left + "%", width: (right - left) + "%" }} />}
      {!past && low !== null && <i className="range-tick" style={{ left: left + "%" }} />}
      {!past && high !== null && <i className="range-tick" style={{ left: right + "%" }} />}
      {past?.map((n, i) => <i key={i} className="range-past" style={{ left: position(n) + "%" }} />)}
      <i className="range-dot" style={{ left: position(value) + "%" }} />
    </div>
    {labelled && <div className="range-labels">
      <span>{low !== null && "Low " + low}</span><span>{high !== null && "High " + high}</span>
    </div>}
  </div>;
}
