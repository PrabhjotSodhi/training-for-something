import { useEffect, useState } from "react";
import { getJson } from "../http";
import { AddReport } from "./AddReport";
import { MarkerDetail } from "./MarkerDetail";
import { BackLink, MarkerRow } from "./Reading";
import { markerLink, outside, rangeLine, reportDate, type Markers, type Result } from "./types";
import "../ui/ui.css";
import "./labs.css";

/** The automatic top card: how many results sit outside their printed range, the counts, then each one with how far out it is. */
function OutsideRange({ data }: { data: Markers }) {
  const { history } = data;
  const markers = data.markers.filter((row) => row.collected_on === data.collected_on);
  const flagged = markers.filter(outside).sort((a, b) => a.marker.localeCompare(b.marker));
  const below = flagged.filter((row) => row.status === "Below range").length;
  const lab = markers.find((row) => row.collected_on === data.collected_on)?.lab_name;
  const counts = [
    [markers.length, "Total"],
    [markers.filter((row) => row.status === "In range").length, "In range"],
    [below, "Below"],
    [flagged.length - below, "Above"],
  ] as const;
  return (
    <section className="card full lab-outside">
      <p className="card-note">{["Latest report", data.collected_on && reportDate(data.collected_on), lab].filter(Boolean).join(" · ")}</p>
      <div className="lab-count">
        {flagged.length}
        <span>of {markers.length} outside range</span>
      </div>
      <div className="lab-split" aria-hidden="true">
        {[...markers].sort((a, b) => Number(outside(b)) - Number(outside(a))).map((row) => (
          <i key={row.marker} className={outside(row) ? "out" : ""} />
        ))}
      </div>
      <dl className="lab-counts">
        {counts.map(([count, label]) => (
          <div key={label}><dt>{label}</dt><dd>{count}</dd></div>
        ))}
      </dl>
      {flagged.length > 0 && (
        <ul className="lab-rows lab-outside-rows">
          {flagged.map((row) => (
            <MarkerRow key={row.marker} flat href={markerLink(row.marker)} name={row.marker} row={row}
              history={history[row.marker] ?? []} note={rangeLine(row)} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** Every marker A to Z under letter headers, each its own small card, with a search field. */
function AllMarkers({ data }: { data: Markers }) {
  const [query, setQuery] = useState("");
  const letters = new Map<string, Result[]>();
  data.markers
    .filter((row) => row.marker.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => a.marker.localeCompare(b.marker))
    .forEach((row) => {
      const letter = row.marker[0].toUpperCase();
      letters.set(letter, [...(letters.get(letter) ?? []), row]);
    });
  return (
    <section className="full lab-all">
      <div className="lab-all-head">
        <h2 className="card-title">All markers</h2>
        <label className="lab-search">
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            <circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" />
          </svg>
          <input type="search" placeholder="Search markers" aria-label="Search markers" value={query}
            onChange={(event) => setQuery(event.target.value)} />
        </label>
      </div>
      {!letters.size && <p className="card-note">No marker matches “{query.trim()}”.</p>}
      <div className="lab-letters">
        {Array.from(letters, ([letter, rows]) => (
          <section key={letter} className="lab-letter">
            <h3 className="card-note">{letter}</h3>
            <ul className="lab-tiles">
              {rows.map((row) => (
                <MarkerRow key={row.marker} href={markerLink(row.marker)} name={row.marker} row={row}
                  history={data.history[row.marker] ?? []}
                  older={row.collected_on !== data.collected_on ? reportDate(row.collected_on) : undefined} />
              ))}
            </ul>
          </section>
        ))}
      </div>
    </section>
  );
}

/** The outside range card on top, then every marker in one A to Z list. */
function MarkerList() {
  const [data, setData] = useState<Markers>();
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    getJson<Markers>("/api/labs", { signal: abort.signal }).then(setData, (reason: Error) => {
      if (!abort.signal.aborted) setError(reason.message);
    });
    return () => abort.abort();
  }, []);

  return (
    <section className="labs">
      <header className="lab-title">
        <BackLink href="#" label="Back to Overview" />
        <h1>Labs</h1>
        <button type="button" className="food-button food-primary" onClick={() => setAdding(true)}>Add report</button>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      {!data && !error && <div className="cards"><div className="card full" /><div className="card full" /></div>}
      {data && !data.markers.length && (
        <div className="card lab-empty">
          <div className="card-title">No lab reports yet</div>
          <p className="card-note">Add a PDF or photo and check the results your AI reads.</p>
        </div>
      )}
      {data && data.markers.length > 0 && (
        <div className="cards">
          <OutsideRange data={data} />
          <AllMarkers data={data} />
        </div>
      )}
      <AddReport open={adding} onClose={() => setAdding(false)} />
    </section>
  );
}

export function Labs() {
  useEffect(() => {
    getJson<{ colour: string }>("/api/profile/plate-colour").then(
      (saved) => { document.documentElement.dataset.goal = saved.colour; },
      () => undefined,
    );
  }, []);
  const path = location.hash.slice("#labs/".length);
  if (!path) return <MarkerList />;
  try {
    return <MarkerDetail name={decodeURIComponent(path)} />;
  } catch {
    return <a href="#labs">Return to Labs</a>;
  }
}
