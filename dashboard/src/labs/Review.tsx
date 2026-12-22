import { useEffect, useState } from "react";
import { getJson, postJson } from "../http";
import { LoadError, useBack } from "../ui/Reach";
import { Sheet } from "../ui/Sheet";
import { watchUpload, type Upload } from "../upload";
import { Chevron, Reading } from "./Reading";
import { reportFile, type Marker, type Report } from "./types";
import "../ui/ui.css";
import "./labs.css";
import { Spinner } from "../ui/Spinner";
import { Notice } from "../ui/Notice";

const decimal = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
function numeric(text: string) {
  return decimal.test(text.trim()) && Number.isFinite(Number(text)) ? Number(text) : null;
}

/** Editing the printed text drops any bounds that belonged to the previous text. */
function printedRange(text: string): Pick<Marker, "range_text" | "range_low" | "range_high"> {
  const pair = text.trim().match(/^([+-]?[\d.]+)\s*(?:[-–—]|to)\s*([+-]?[\d.]+)$/i);
  const limit = text.trim().match(/^(<=?|>=?|≤|≥)\s*([+-]?[\d.]+)$/);
  let low = pair ? numeric(pair[1]) : null;
  let high = pair ? numeric(pair[2]) : null;
  if (limit && /^[>≥]/.test(limit[1])) low = numeric(limit[2]);
  if (limit && /^[<≤]/.test(limit[1])) high = numeric(limit[2]);
  return { range_text: text.trim() ? text : null, range_low: low, range_high: high };
}

type DraftRow = Marker & { index: number };

function ResultSheet({ row, upload, names, onChange, onRemove, onClose }: {
  row?: DraftRow; upload: number; names: string[];
  onChange: (change: Partial<Marker>) => void; onRemove: () => void; onClose: () => void;
}) {
  const complete = !!row && row.name.trim() !== "" && row.value_text.trim() !== "";
  return (
    <Sheet open={!!row} title={row?.name.trim() || "Result"} onClose={onClose}>
      {row && (
        <form className="lab-edit" onSubmit={(event) => { event.preventDefault(); if (complete) onClose(); }}>
          <datalist id="saved-marker-names">{names.map((name) => <option key={name} value={name} />)}</datalist>
          <label className="field">
            <span>Name</span>
            <input required list="saved-marker-names" value={row.name} onChange={(event) => onChange({ name: event.target.value })} />
          </label>
          <div className="field-pair">
            <label className="field">
              <span>Result</span>
              <input required inputMode="decimal" value={row.value_text}
                onChange={(event) => onChange({ value_text: event.target.value, value: numeric(event.target.value) })} />
            </label>
            <label className="field">
              <span>Unit</span>
              <input value={row.unit ?? ""} onChange={(event) => onChange({ unit: event.target.value.trim() ? event.target.value : null })} />
            </label>
          </div>
          <label className="field">
            <span>Printed range</span>
            <input value={row.range_text ?? ""} placeholder="Not printed" onChange={(event) => onChange(printedRange(event.target.value))} />
          </label>
          <div className="lab-edit-links">
            <a className="lab-link" href={reportFile(upload, row.page)} target="_blank" rel="noreferrer">Open page {row.page} of the report</a>
            <button type="button" className="button text" onClick={onRemove}>Remove result</button>
          </div>
          <div className="food-actions">
            <button type="submit" className="button primary" disabled={!complete}>Done</button>
          </div>
        </form>
      )}
    </Sheet>
  );
}

/** Each result as a row, Check rows first. A tap opens the row in a sheet. Nothing saves before Save. */
function Editor({ upload, report, names }: { upload: number; report: Report; names: string[] }) {
  const [date, setDate] = useState(report.collected_on ?? "");
  const [lab, setLab] = useState(report.lab_name ?? "");
  // Sorted once, so a row keeps its place after it is checked.
  const [rows, setRows] = useState<DraftRow[]>(() =>
    report.markers.map((row, index) => ({ ...row, index })).sort((a, b) => Number(b.unsure) - Number(a.unsure)));
  const [editing, setEditing] = useState<number>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"save" | "discard">();
  const [discarding, setDiscarding] = useState(false);
  const update = (index: number, change: Partial<Marker>) =>
    setRows((current) => current.map((row) => row.index === index ? { ...row, ...change } : row));
  const toCheck = rows.filter((row) => row.unsure).length;
  const incomplete = rows.some((row) => !row.name.trim() || !row.value_text.trim());

  async function finish(save: boolean) {
    setBusy(save ? "save" : "discard");
    setError("");
    try {
      if (save) {
        await postJson("/api/labs/reports", {
          upload, collected_on: date, lab_name: lab.trim() || null,
          markers: [...rows].sort((a, b) => a.index - b.index).map(({ index, ...marker }) => marker),
        });
      } else {
        await postJson("/api/uploads/" + upload + "/discard");
      }
      location.hash = "#labs";
    } catch (reason) {
      setError((reason as Error).message);
      setBusy(undefined);
    }
  }

  const open = rows.find((row) => row.index === editing);
  return (
    <>
      <div className="card lab-report">
        <label className={`lab-field${date ? "" : " missing"}`}>
          <span>{date ? "Collected" : "Collection date"}</span>
          <input type="date" required value={date} onChange={(event) => setDate(event.target.value)} />
        </label>
        <label className="lab-field">
          <span>Lab</span>
          <input value={lab} placeholder="Not stated" onChange={(event) => setLab(event.target.value)} />
        </label>
        <a className="lab-link" href={reportFile(upload)} target="_blank" rel="noreferrer">Open the report</a>
      </div>
      <div className="card lab-results-card">
      <div className="card-title">
        {rows.length} {rows.length === 1 ? "result" : "results"}
      </div>
      {toCheck > 0 && <p className="card-note">{toCheck} to check against the report</p>}
      <ul className="lab-rows">
        {rows.map((row) => (
          <li key={row.index}>
            <button type="button" className={`lab-row${row.unsure ? " check" : ""}`} onClick={() => setEditing(row.index)}>
              <span className="lab-row-text">
                <span className="lab-row-name">{row.name || "Unnamed result"}</span>
                <span className="lab-row-note">
                  {row.unsure && <b className="lab-check">Check</b>}
                  {row.range_text ? `Range ${row.range_text}` : "No printed range"}
                </span>
              </span>
              <Reading text={row.value_text} unit={row.unit} value={row.value} low={row.range_low} high={row.range_high} />
              <Chevron />
            </button>
          </li>
        ))}
      </ul>
      </div>
      {error && <Notice>{error}</Notice>}
      <div className="lab-actions">
        {discarding ? (
          <>
            <p className="card-note">This throws away the report and every result on it.</p>
            <div>
              <button type="button" className="button" disabled={!!busy} onClick={() => setDiscarding(false)}>Keep report</button>
              <button type="button" className="button primary" disabled={!!busy} aria-busy={busy === "discard"} onClick={() => finish(false)}>
                {busy === "discard" && <Spinner />}
                {busy === "discard" ? "Discarding…" : "Discard"}
              </button>
            </div>
          </>
        ) : (
          <>
            {!date && <p className="card-note">Add the collection date to save.</p>}
            {date && incomplete && <p className="card-note">Give each result a name and a value to save.</p>}
            <div>
              <button type="button" className="button" disabled={!!busy} onClick={() => setDiscarding(true)}>Discard</button>
              <button type="button" className="button primary" disabled={!!busy || !date || !rows.length || incomplete}
                aria-busy={busy === "save"} onClick={() => finish(true)}>
                {busy === "save" && <Spinner />}
                {busy === "save" ? "Saving…" : "Save report"}
              </button>
            </div>
          </>
        )}
      </div>
      <ResultSheet row={open} upload={upload} names={names}
        onChange={(change) => open && update(open.index, change)}
        onRemove={() => { setRows(rows.filter((row) => row.index !== editing)); setEditing(undefined); }}
        onClose={() => {
          if (open?.name.trim() && open.value_text.trim()) update(open.index, { unsure: false });
          setEditing(undefined);
        }} />
    </>
  );
}

export function Review({ hash }: { hash: string }) {
  const id = Number(hash.split("/")[1]);
  const [upload, setUpload] = useState<Upload<Report>>();
  const [names, setNames] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [failure, setFailure] = useState<Error>();
  const back = useBack();
  const [discarding, setDiscarding] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    let stop: (() => void) | undefined;
    const failed = (reason: Error) => { if (!abort.signal.aborted) setFailure(reason); };
    getJson<string[]>("/api/labs/names", { signal: abort.signal }).then(setNames, failed);
    getJson<Upload<Report>>("/api/uploads/" + id, { signal: abort.signal }).then((first) => {
      if (abort.signal.aborted) return;
      if (first.kind !== "lab") { setError("Choose a lab report."); return; }
      setUpload(first);
      setFailure(undefined);
      if (first.state === "working") stop = watchUpload<Report>(id, setUpload, failed);
    }, failed);
    return () => { abort.abort(); stop?.(); };
  }, [id, back]);
  async function discard() {
    try { await postJson("/api/uploads/" + id + "/discard"); location.hash = "#labs"; }
    catch (reason) { setError((reason as Error).message); }
  }
  return (
    <section className="labs lab-review">
      <header className="lab-title">
        <h1>Check results</h1>
      </header>
      <LoadError error={failure} data={!!upload} />
      {error && <p className="error" role="alert">{error}</p>}
      {upload?.state === "ready" && upload.result ? <Editor upload={id} report={upload.result} names={names} /> : (
        <div className="card lab-waiting">
          <p className="lab-status" role="status">{upload?.state === "failed" ? upload.message :
            upload?.state === "working" ? "Your AI is reading the report. This can take a minute." : upload ? "This review is closed." : "Opening report…"}</p>
          {(upload?.state === "working" || upload?.state === "failed") && (discarding ? (
            <>
              <p className="lab-status">This throws away the report and what your AI has read so far.</p>
              <div>
                <button type="button" className="button" onClick={() => setDiscarding(false)}>Keep report</button>
                <button type="button" className="button primary" onClick={discard}>Discard</button>
              </div>
            </>
          ) : <button type="button" className="button" onClick={() => setDiscarding(true)}>Discard</button>)}
        </div>
      )}
    </section>
  );
}
