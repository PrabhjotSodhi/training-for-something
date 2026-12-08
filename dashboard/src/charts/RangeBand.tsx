import "./chart.css";

type Props = { value: number | null; low: number | null; high: number | null; labelled?: boolean };

/** Place the reading and the printed bounds on the same scale. */
export function RangeBand({ value, low, high, labelled = false }: Props) {
  if (value === null || (low === null && high === null)) return null;
  const ends = [value, low ?? value, high ?? value];
  const min = Math.min(...ends);
  const max = Math.max(...ends);
  const position = (n: number) => max === min ? 50 : 8 + 84 * (n - min) / (max - min);
  const left = low === null ? 0 : position(low);
  const right = high === null ? 100 : position(high);
  const bounds = [low !== null && "Low " + low, high !== null && "High " + high].filter(Boolean).join(", ");
  return <div className={"range-band" + (labelled ? " labelled" : "")} role="img" aria-label={`Value ${value}. ${bounds}.`}>
    <div className="range-track">
      <i className="range-interval" style={{ left: left + "%", width: (right - left) + "%" }} />
      {low !== null && <i className="range-tick" style={{ left: left + "%" }} />}
      {high !== null && <i className="range-tick" style={{ left: right + "%" }} />}
      <i className="range-dot" style={{ left: position(value) + "%" }} />
    </div>
    {labelled && <div className="range-labels">
      <span>{low !== null && "Low " + low}</span><span>{high !== null && "High " + high}</span>
    </div>}
  </div>;
}
