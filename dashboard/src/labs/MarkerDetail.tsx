import { useEffect, useState } from "react";
import { getJson, postJson } from "../http";
import { Sheet } from "../ui/Sheet";
import { RangeChart } from "./RangeChart";
import { MarkerRow } from "./Reading";
import { outside, rangeLine, reportDate, reportFile, type History, type Result } from "./types";
import "../cards/trend.css";
import { Spinner } from "../ui/Spinner";

/** One marker: the latest result large over its trend against the printed range, and every past result. */
export function MarkerDetail({ name }: { name: string }) {
  const [history, setHistory] = useState<History>();
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<Result>();
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    getJson<History>("/api/labs/marker?name=" + encodeURIComponent(name), { signal: abort.signal })
      .then(setHistory, (reason: Error) => { if (!abort.signal.aborted) setError(reason.message); });
    return () => abort.abort();
  }, [name]);

  async function deleteReport() {
    if (!picked || busy) return;
    setBusy(true);
    try {
      await postJson("/api/labs/reports/" + picked.report_id + "/delete");
      location.hash = "#labs";
    } catch (reason) {
      setError((reason as Error).message);
      setPicked(undefined);
      setBusy(false);
    }
  }

  const latest = history?.results[0];
  const points = (history?.results ?? []).filter((row) => !row.different_unit && row.value !== null)
    .reverse().map((row) => ({ date: row.collected_on, value: row.value! }));
  return (
    <section className="labs">
      <header className="lab-title">
        <h1>{name}</h1>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      {!latest && !error && <div className="cards"><div className="card" /><div className="card" /></div>}
      {latest && history && (
        <div className="cards">
          <section className={`card lab-trend${outside(latest) ? " outside" : ""}`}>
            <div className="trend-head">
              <div className="card-title">Latest result</div>
              <span className="card-note">{rangeLine(latest)}</span>
            </div>
            <div className="trend-state">{latest.status ?? "No printed range"}</div>
            <div className="trend-value">
              {latest.value_text}
              {latest.unit && <span>{latest.unit}</span>}
            </div>
            <p className="card-note">{[reportDate(latest.collected_on), latest.lab_name].filter(Boolean).join(" · ")}</p>
            {points.length > 0 && (
              <RangeChart points={points} low={latest.range_low} high={latest.range_high} out={outside(latest)}
                large={{ name, unit: latest.unit, range: latest.range_text, date: reportDate }} />
            )}
          </section>
          <section className="lab-past">
            <h2 className="card-title">Past results</h2>
            <ul className="lab-tiles">
              {history.results.map((row) => (
                <MarkerRow key={row.report_id + "/" + row.seq} name={reportDate(row.collected_on)} row={row}
                  onClick={() => { setDeleting(false); setPicked(row); }} />
              ))}
            </ul>
          </section>
        </div>
      )}
      <Sheet open={!!picked} title={picked ? reportDate(picked.collected_on) : ""} onClose={() => { if (!busy) setPicked(undefined); }}>
        {picked && !deleting && (
          <>
            <div className="lab-sheet-value">
              {picked.value_text}
              {picked.unit && <span>{picked.unit}</span>}
            </div>
            <p className="card-note">
              {[picked.status, picked.range_text ? `Printed range ${picked.range_text}` : "No printed range", picked.lab_name].filter(Boolean).join(" · ")}
            </p>
            <a className="lab-link" href={reportFile(picked.upload_id, picked.page)} target="_blank" rel="noreferrer">
              Open page {picked.page} of the report
            </a>
            <div className="food-actions">
              <button type="button" className="button" onClick={() => setDeleting(true)}>Delete report</button>
              <button type="button" className="button primary" onClick={() => setPicked(undefined)}>Done</button>
            </div>
          </>
        )}
        {picked && deleting && (
          <>
            <p>This removes every result from the report collected on {reportDate(picked.collected_on)}.</p>
            <div className="food-actions">
              <button type="button" className="button" disabled={busy} onClick={() => setDeleting(false)}>Keep report</button>
              <button type="button" className="button primary" disabled={busy} aria-busy={busy} onClick={deleteReport}>
                {busy && <Spinner />}
                {busy ? "Deleting…" : "Delete report"}
              </button>
            </div>
          </>
        )}
      </Sheet>
    </section>
  );
}
