import { useEffect, useRef, useState } from "react";
import { getJson, postJson, Unreachable } from "../http";
import { Sheet } from "../ui/Sheet";
import { UploadButton } from "../ui/UploadButton";
import { sendUpload, watchUpload, type Upload } from "../upload";
import { kcal, localInput, MealEditor, TimeChip, withOffset } from "./MealEditor";
import { takenAt } from "./takenAt";
import type { Estimate, Meal, MealChange, Saved } from "./types";
import "../greeting/profile.css";
import "./food.css";
import { Notice } from "../ui/Notice";
import { confetti } from "../ui/celebrate";
import { ArrowUp, Camera, Plus, Utensils } from "lucide-react";
import { Icon } from "../ui/Icon";

type Step = "write" | "working" | "ready" | "failed";

const PHOTO = "image/jpeg,image/png";
const GENERIC = "TFS could not read the result.";

function CameraIcon() {
  return (
    <Icon of={Camera} size={24} />
  );
}

function SendIcon() {
  return (
    <Icon of={ArrowUp} size={20} />
  );
}

const FORK = (
  <Icon of={Utensils} size={20} />
);

const PLUS = (
  <Icon of={Plus} className="log-plus" />
);

/** Log a meal: log a recent one again with one tap, or type it or add a photo, wait for the person's AI,
 * check each row, then confirm. Nothing saves before the confirm check. */
/** `first` marks the first meal ever saved, which gets confetti here and its own note from the caller. */
export function LogFood({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: (saved: Saved & { first?: boolean }) => void }) {
  const [step, setStep] = useState<Step>("write");
  const [upload, setUpload] = useState<Upload<Estimate>>();
  const [photo, setPhoto] = useState<string>();
  const [typed, setTyped] = useState("");
  const [sentText, setSentText] = useState<string>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [recent, setRecent] = useState<Meal[]>([]);
  // An empty recent list that loaded means nothing was ever logged. A failed load proves nothing.
  const firstMeal = useRef(false);
  /** The time picked before sending, as a datetime-local value. Empty means now. */
  const [time, setTime] = useState("");
  /** The time the estimate opens with: the time picked, else the photo's own time, else now. */
  const [mealTime, setMealTime] = useState("");
  const openUpload = useRef<number | undefined>(undefined);
  const box = useRef<HTMLTextAreaElement>(null);

  const sends = useRef(0);
  const [unsent, setUnsent] = useState<File>();

  const discard = () => {
    sends.current += 1;
    if (openUpload.current !== undefined) postJson(`/api/uploads/${openUpload.current}/discard`).catch(() => undefined);
    openUpload.current = undefined;
  };

  useEffect(() => {
    if (!open) return;
    setStep("write");
    setUpload(undefined);
    setTyped("");
    setSentText(undefined);
    setError(undefined);
    setBusy(false);
    setTime("");
    const abort = new AbortController();
    firstMeal.current = false;
    getJson<Meal[]>("/api/food/recent", { signal: abort.signal }).then(
      (meals) => {
        firstMeal.current = meals.length === 0;
        setRecent(meals);
      },
      () => setRecent([]),
    );
    return () => abort.abort();
  }, [open]);

  // Runs after the sheet opens, which would otherwise put focus on Close.
  // A phone skips it, so its keyboard does not cover the Recent list.
  useEffect(() => {
    if (open && step === "write" && matchMedia("(hover: hover)").matches) box.current?.focus();
  }, [open, step]);

  useEffect(() => () => {
    if (photo) URL.revokeObjectURL(photo);
  }, [photo]);

  useEffect(() => {
    if (step !== "working" || !upload) return;
    return watchUpload<Estimate>(
      upload.id,
      (next) => {
        setUpload(next);
        if (next.state === "ready") setStep("ready");
        else if (next.state !== "working") setStep("failed");
      },
      (reason) => {
        setError(reason.message);
        setStep("failed");
      },
    );
  }, [step, upload?.id]);

  const start = async (input: File | string) => {
    const taken = typeof input === "string" ? null : await takenAt(input);
    setMealTime(time || taken || localInput(new Date()));
    discard();
    setError(undefined);
    setUnsent(undefined);
    setUpload(undefined);
    setPhoto(typeof input === "string" ? undefined : URL.createObjectURL(input));
    setSentText(typeof input === "string" ? input : undefined);
    setStep("working");
    const send = ++sends.current;
    sendUpload<Estimate>("food", input).then(
      (sent) => {
        // Discarded while it was still sending.
        if (send !== sends.current) return void postJson(`/api/uploads/${sent.id}/discard`).catch(() => undefined);
        openUpload.current = sent.id;
        setUpload(sent);
      },
      (reason: Error) => {
        setError(reason.message);
        // Typed words stay in the box and a photo stays on screen, ready to send again.
        setUnsent(reason instanceof Unreachable && typeof input !== "string" ? input : undefined);
        setStep(reason instanceof Unreachable && typeof input === "string" ? "write" : "failed");
      },
    );
  };

  const close = () => {
    discard();
    onClose();
  };

  const again = (meal: Meal) => {
    setBusy(true);
    postJson<Saved>(`/api/food/meals/${meal.id}/again`, { eaten_at: withOffset(time || localInput(new Date())) }).then(
      (saved) => {
        onSaved(saved);
        onClose();
      },
      (reason: Error) => {
        setError(reason.message);
        setBusy(false);
      },
    );
  };

  const confirm = (change: MealChange) => {
    setBusy(true);
    postJson<Saved>("/api/food/meals", { upload: upload!.id, ...change }).then(
      (saved) => {
        openUpload.current = undefined;
        if (firstMeal.current) confetti();
        onSaved({ ...saved, first: firstMeal.current });
        onClose();
      },
      (reason: Error) => {
        setError(reason.message);
        setBusy(false);
      },
    );
  };

  const source = (
    <>
      {photo && <img className="meal-photo" src={photo} alt="The meal photo" />}
      {sentText && <blockquote className="meal-quote">{sentText}</blockquote>}
    </>
  );

  return (
    <Sheet open={open} title="Log a meal" onClose={close} saves tall>
      {step === "write" && (
        <>
          {recent.length > 0 && (
            <section className="log-recent">
              <h3 className="log-caption">Recent</h3>
              <ul>
                {recent.map((meal) => (
                  <li key={meal.id}>
                    <button type="button" className="log-recent-row" disabled={busy} aria-label={`Log ${meal.title} again`} onClick={() => again(meal)}>
                      {meal.photo === null ? (
                        <span className="log-thumb">{FORK}</span>
                      ) : (
                        <img className="log-thumb" src={`/api/uploads/${meal.photo}/file`} alt="" />
                      )}
                      <span className="log-recent-name">{meal.title}</span>
                      <span className="log-recent-kcal">
                        {kcal(meal.kcal)}
                        <span>kcal</span>
                      </span>
                      {PLUS}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <form
            className="log-bar"
            onSubmit={(event) => {
              event.preventDefault();
              if (typed.trim()) start(typed.trim());
            }}
          >
            {error && <Notice>{error}</Notice>}
            <TimeChip value={time} onChange={setTime} />
            <div className="log-bar-row">
              <UploadButton accept={PHOTO} className="log-round log-photo" label="Add a photo" onFile={start}>
                <CameraIcon />
              </UploadButton>
              <div className="log-field profile-field">
                <textarea
                  rows={1}
                  maxLength={2000}
                  ref={box}
                  aria-label="What did you eat?"
                  value={typed}
                  placeholder="Describe what you ate"
                  onChange={(event) => setTyped(event.target.value)}
                  onKeyDown={(event) => {
                    // Enter sends, like a message. Shift and Enter starts a new line.
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      event.currentTarget.form?.requestSubmit();
                    }
                  }}
                />
                <button type="submit" className="log-round log-send" aria-label="Estimate" disabled={!typed.trim()}>
                  <SendIcon />
                </button>
              </div>
            </div>
          </form>
        </>
      )}

      {step === "working" && (
        <div className="log-working" aria-busy="true">
          <div className="meal-head">{source}</div>
          <p className="log-status" role="status">Your AI is estimating. This can take a minute.</p>
          <ul className="meal-items">
            {[0, 1, 2].map((row) => (
              <li key={row} className="meal-item skeleton">
                <span />
                <span />
              </li>
            ))}
          </ul>
          <div className="food-actions">
            <button type="button" className="button" onClick={close}>
              Discard
            </button>
          </div>
        </div>
      )}

      {step === "failed" && (
        <div className="log-failed">
          <div className="meal-head">{source}</div>
          <p className="log-failed-title" role="alert">{unsent ? error : "TFS could not estimate this. Retake or type it."}</p>
          {!unsent && (error ?? upload?.message) && (error ?? upload?.message) !== GENERIC && (
            <p className="card-note">{error ?? upload?.message}</p>
          )}
          <div className="food-actions">
            <button type="button" className="button" onClick={() => setStep("write")}>
              Type it
            </button>
            {unsent ? (
              <button type="button" className="button primary" onClick={() => start(unsent)}>Try again</button>
            ) : (
              <UploadButton accept={PHOTO} capture className="button primary" onFile={start}>
                Retake
              </UploadButton>
            )}
          </div>
        </div>
      )}

      {step === "ready" && upload?.result && (
        <MealEditor
          base={upload.result.items}
          title={upload.result.title}
          time={mealTime}
          photo={photo}
          quote={sentText}
          estimate
          confirm="Confirm"
          busy={busy ? "confirm" : undefined}
          error={error}
          onConfirm={confirm}
        />
      )}
    </Sheet>
  );
}
