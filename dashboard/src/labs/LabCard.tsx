import { Chevron, Reading } from "./Reading";
import { markerLink, rangeLine, reportDate, type Summary } from "./types";
import "./labs.css";

export function LabCard({ data }: { data: Summary }) {
  return (
    <section className="lab-card">
      <a className="lab-card-head" href="#labs">
        <span className="card-title">Labs</span>
        <Chevron />
      </a>
      <p className="card-note">{reportDate(data.collected_on)}</p>
      {data.outside.length ? (
        <ul className="lab-rows">
          {data.outside.map((row) => (
            <li key={row.seq}>
              <a className="lab-row outside" href={markerLink(row.marker)}>
                <span className="lab-row-text">
                  <span className="lab-row-name">{row.marker}</span>
                  <span className="lab-row-note">{rangeLine(row)}</span>
                </span>
                <Reading text={row.value_text} unit={row.unit} value={row.value} low={row.range_low} high={row.range_high} />
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p className="lab-card-all">{data.all_in_range ? "All in range" : "View report results"}</p>
      )}
    </section>
  );
}
