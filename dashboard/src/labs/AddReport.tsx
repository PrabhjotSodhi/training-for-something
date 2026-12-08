import { useEffect, useRef, useState } from "react";
import { postJson } from "../http";
import { Sheet } from "../ui/Sheet";
import { UploadButton } from "../ui/UploadButton";
import { sendUpload, watchUpload, type Upload } from "../upload";
import type { Report } from "./types";
import "../ui/ui.css";
import "./labs.css";

type Step = "pick" | "working" | "failed";

const REPORT = "application/pdf,image/jpeg,image/png";
const PHOTO = "image/jpeg,image/png";

function DocumentIcon() {
  return (
    <svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round">
      <path d="M6 3h8l4 4v14H6Z" />
      <path d="M14 3v4h4M9 12h6M9 15.5h6M9 19h3" />
    </svg>
  );
}

/** Add a lab report: pick a PDF or photo, wait while the person's AI reads it, then check it on the review page. */
export function AddReport({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [step, setStep] = useState<Step>("pick");
  const [file, setFile] = useState<File>();
  const [photo, setPhoto] = useState<string>();
  const [upload, setUpload] = useState<Upload<Report>>();
  const [error, setError] = useState<string>();
  const openUpload = useRef<number | undefined>(undefined);

  const sends = useRef(0);

  const discard = () => {
    sends.current += 1;
    if (openUpload.current !== undefined) postJson(`/api/uploads/${openUpload.current}/discard`).catch(() => undefined);
    openUpload.current = undefined;
  };

  useEffect(() => {
    if (!open) return;
    setStep("pick");
    setFile(undefined);
    setUpload(undefined);
    setError(undefined);
  }, [open]);

  useEffect(() => () => {
    if (photo) URL.revokeObjectURL(photo);
  }, [photo]);

  useEffect(() => {
    if (step !== "working" || !upload) return;
    const settle = (next: Upload<Report>) => {
      setUpload(next);
      if (next.state === "ready") {
        openUpload.current = undefined;
        location.hash = `#lab-review/${next.id}`;
      } else if (next.state !== "working") setStep("failed");
    };
    if (upload.state !== "working") return settle(upload);
    return watchUpload<Report>(upload.id, settle, (reason) => {
      setError(reason.message);
      setStep("failed");
    });
  }, [step, upload?.id]);

  const start = (picked: File) => {
    discard();
    setFile(picked);
    setPhoto(picked.type.startsWith("image/") ? URL.createObjectURL(picked) : undefined);
    setUpload(undefined);
    setError(undefined);
    setStep("working");
    const send = ++sends.current;
    sendUpload<Report>("lab", picked).then(
      (sent) => {
        // Discarded while it was still sending.
        if (send !== sends.current) return void postJson(`/api/uploads/${sent.id}/discard`).catch(() => undefined);
        openUpload.current = sent.id;
        setUpload(sent);
      },
      (reason: Error) => {
        setError(reason.message);
        setStep("failed");
      },
    );
  };

  const close = () => {
    discard();
    onClose();
  };

  const source = file && (
    <div className="lab-file">
      {photo ? <img src={photo} alt="" /> : <span className="lab-file-icon"><DocumentIcon /></span>}
      <span className="lab-file-name">{file.name}</span>
    </div>
  );

  return (
    <Sheet open={open} title="Add lab report" onClose={close}>
      {step === "pick" && (
        <div className="lab-pick">
          <span className="lab-pick-icon"><DocumentIcon /></span>
          <p className="lab-pick-title">A PDF or a photo of your report</p>
          <p className="card-note">Your AI reads each result as printed. You check them before anything saves.</p>
          <div className="lab-pick-actions">
            <UploadButton accept={REPORT} className="food-button food-primary" onFile={start}>
              Choose a file
            </UploadButton>
            <UploadButton accept={PHOTO} capture className="food-button lab-camera" onFile={start}>
              Take a photo
            </UploadButton>
          </div>
        </div>
      )}

      {step === "working" && (
        <div aria-busy="true">
          {source}
          <p className="lab-status" role="status">Your AI is reading the report. This can take a minute.</p>
          <ul className="meal-items">
            {[0, 1, 2, 3].map((row) => (
              <li key={row} className="meal-item skeleton">
                <span />
                <span />
              </li>
            ))}
          </ul>
          <div className="food-actions">
            <button type="button" className="food-button" onClick={close}>
              Discard
            </button>
          </div>
        </div>
      )}

      {step === "failed" && (
        <div>
          {source}
          <p className="log-failed-title" role="alert">TFS could not read this report.</p>
          {(error ?? upload?.message) && <p className="card-note">{error ?? upload?.message}</p>}
          <div className="food-actions">
            <button type="button" className="food-button" onClick={close}>
              Close
            </button>
            <UploadButton accept={REPORT} className="food-button food-primary" onFile={start}>
              Choose another
            </UploadButton>
          </div>
        </div>
      )}
    </Sheet>
  );
}
