import { useEffect, useState } from "react";
import { getJson, HttpError, postJson } from "../http";
import type { FirstPlan, GoalWords, PlanRun, PlanSession, PlanStarted, WelcomeInfo } from "./types";

const POLL_MS = 4000;

type State =
  | { name: "starting" }
  | { name: "waiting"; apps: string[] }
  | { name: "running"; run: number }
  | { name: "ready"; run: number; plan: FirstPlan }
  | { name: "no-tool" }
  | { name: "failed"; message: string };

const day = (date: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${date}T00:00`).toLocaleDateString(undefined, options);

/** Asks the AI tool for the first plan, waiting first for connected apps to send data. */
function usePlan(words: GoalWords) {
  const [state, setState] = useState<State>({ name: "starting" });
  const [withoutData, setWithoutData] = useState(false);

  useEffect(() => {
    if (state.name !== "starting" && state.name !== "waiting") return;
    let stop = false;
    const ask = () =>
      postJson<PlanStarted>("/api/welcome/plan", { ...words, wait_for_data: !withoutData }).then(
        (started) => {
          if (stop) return;
          if (started.run !== null) setState({ name: "running", run: started.run });
          else setState({ name: "waiting", apps: started.waiting_for });
        },
        (reason) => {
          if (stop) return;
          if (reason instanceof HttpError && reason.status === 409) setState({ name: "no-tool" });
          else setState({ name: "failed", message: (reason as Error).message });
        },
      );
    const timer = setTimeout(ask, state.name === "waiting" ? POLL_MS : 0);
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [state, words, withoutData]);

  useEffect(() => {
    if (state.name !== "running") return;
    const timer = setTimeout(() => {
      getJson<PlanRun>(`/api/welcome/plan/${state.run}`).then((status) => {
        if (status.status === "ready" && status.plan) setState({ name: "ready", run: state.run, plan: status.plan });
        else if (status.status === "failed") setState({ name: "failed", message: status.message ?? "" });
        else setState({ ...state });
      }, () => setState({ ...state }));
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [state]);

  const buildWithoutData = () => {
    setWithoutData(true);
    setState({ name: "starting" });
  };
  return { state, buildWithoutData };
}

/** The message to paste into any AI tool, with the goal in the person's own words. */
const message = (info: WelcomeInfo | undefined, words: GoalWords) =>
  [info?.plan_message ?? "", `I am training for: ${words.type}.`, words.sentence].filter(Boolean).join(" ");

function CopyMessage({ text }: { text: string }) {
  const [copied, setCopied] = useState<boolean>();
  return (
    <div className="welcome-copy">
      <p className="welcome-copy-text">{text}</p>
      <button type="button" className="welcome-secondary" onClick={() =>
        (navigator.clipboard?.writeText(text) ?? Promise.reject()).then(() => setCopied(true), () => setCopied(false))}>
        {copied ? "Copied" : "Copy message"}
      </button>
      {copied === false && <p className="welcome-caption" role="status">Select the message and copy it by hand.</p>}
    </div>
  );
}

const short = (date: string) => day(date, { weekday: "short", day: "numeric", month: "short" }).replace(",", "");

// Line icons on a 24 grid, from the Osmo set. Osmo has no dumbbell, so strength is drawn to match.
const ICONS = {
  race: ["M7 21V3L20 9L7 15"],
  easy: ["M12 8L10.7 6.8C9.8 6 8.7 5.5 7.5 5.5C6.3 5.5 5.2 6 4.3 6.8C3.5 7.7 3 8.8 3 10C3 11.2 3.5 12.3 4.3 13.2L12 21L19.7 13.2C20.5 12.3 21 11.2 21 10C21 8.8 20.5 7.7 19.7 6.8C18.8 6 17.7 5.5 16.5 5.5C15.3 5.5 14.2 6 13.3 6.8L12 8Z"],
  long: ["M1 6V22L8 18L16 22L23 18V2L16 6L8 2L1 6Z", "M8 2V18", "M16 6V22"],
  intervals: ["M13 3L4 14H12L11 21L20 10H12L13 3Z"],
  tempo: ["M8 7C8.1 9.4 9 10 9 10C13.4 8.8 12.5 3 12.5 3C12.5 3 19.5 6.2 19.5 13C19.5 17.1 16.1 20.5 12 20.5C7.9 20.5 4.5 17.1 4.5 13C4.5 10.5 5.9 8.2 8 7Z"],
  strength: ["M6.5 6V18", "M17.5 6V18", "M3.5 9V15", "M20.5 9V15", "M6.5 12H17.5"],
  rest: ["M16.5 15.5C12.1 15.5 8.5 11.9 8.5 7.5C8.5 5.5 9.2 3.6 10.6 2.1C5.7 2.8 2 7 2 12C2 17.5 6.5 22 12 22C17 22 21.2 18.3 21.9 13.4C20.4 14.8 18.5 15.5 16.5 15.5Z"],
  other: ["M1.5 12H5.5L9.5 3L14.5 21L18.5 12H22.5"],
};

/** Which icon a session gets, from its family and the words in its name. */
function kind({ family, label }: PlanSession): keyof typeof ICONS {
  if (/rest/i.test(label)) return "rest";
  if (family === "strength") return "strength";
  if (family !== "run") return "other";
  if (/interval|repeat|fartlek|hill/i.test(label)) return "intervals";
  if (/tempo|threshold/i.test(label)) return "tempo";
  return /long/i.test(label) ? "long" : "easy";
}

function PlanRow({ icon, label, detail, when }: { icon: keyof typeof ICONS; label: string; detail: string; when: string }) {
  return (
    <li className={`plan-row ${icon}`}>
      <span className="plan-icon">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
          {ICONS[icon].map((path) => <path key={path} d={path} />)}
        </svg>
      </span>
      <span className="plan-what">
        <span className="plan-label">{label}</span>
        <span className="plan-detail">{detail}</span>
      </span>
      <span className="plan-when">{when}</span>
    </li>
  );
}

/** The race, then each session of the first week with its type, length and day. */
function Week({ plan }: { plan: FirstPlan }) {
  return (
    <ul className="plan-rows">
      {plan.goal && <PlanRow icon="race" label={plan.goal} detail="Race day" when={plan.goal_date ? day(plan.goal_date, { day: "numeric", month: "short", year: "numeric" }) : ""} />}
      {plan.sessions.map((session) => (
        <PlanRow key={`${session.date}-${session.label}`} icon={kind(session)} label={session.label}
          detail={session.minutes ? `${session.minutes} min` : ""} when={short(session.date)} />
      ))}
    </ul>
  );
}

/** The last step: the plan as it is built, then what it holds, with one Save that opens the Overview. */
export function Plan({ words, info, onDone }: { words: GoalWords; info?: WelcomeInfo; onDone: () => void }) {
  const { state, buildWithoutData } = usePlan(words);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(run: number) {
    setSaving(true);
    setError("");
    try {
      await postJson(`/api/proposals/${run}/save`);
      onDone();
    } catch (reason) {
      setError((reason as Error).message);
      setSaving(false);
    }
  }

  const tool = info?.planner ?? "Your AI tool";
  const overview = <button type="button" className="welcome-quiet" onClick={onDone}>Open Overview</button>;

  if (state.name === "ready") {
    const { plan, run } = state;
    return (
      <>
        <h1 className="welcome-title">Your first week is ready</h1>
        <p className="welcome-text">{plan.why}</p>
        <Week plan={plan} />
        {error && <p className="welcome-error" role="alert">{error}</p>}
        <div className="welcome-actions">
          <button type="button" className="welcome-primary" disabled={saving} onClick={() => save(run)}>
            {saving ? "Saving…" : "Save plan"}
          </button>
        </div>
      </>
    );
  }

  if (state.name === "no-tool" || state.name === "failed") {
    return (
      <>
        <h1 className="welcome-title">{state.name === "no-tool" ? "Plan with your AI tool" : "The plan did not come through"}</h1>
        <p className="welcome-text">
          {state.name === "failed" && `${state.message} `}
          Copy this message into your AI tool. It asks you a few questions, then builds your first week.
        </p>
        <CopyMessage text={message(info, words)} />
        <div className="welcome-actions">{overview}</div>
      </>
    );
  }

  const waiting = state.name === "waiting";
  return (
    <>
      <h1 className="welcome-title">{waiting ? `Waiting for ${state.apps.join(" and ")} data` : "Planning your first week"}</h1>
      <p className="welcome-text">
        {waiting
          ? "Your plan starts from your recent training. The first sync usually takes a few minutes."
          : `${tool} is reading your goal and your data. This can take a few minutes.`}
      </p>
      <div className="welcome-progress" role="status" aria-label={waiting ? "Waiting for data" : "Planning"}><span /></div>
      <div className="welcome-actions">
        {waiting && <button type="button" className="welcome-secondary" onClick={buildWithoutData}>Build without my data</button>}
        {overview}
      </div>
      <p className="welcome-caption">You can open your Overview now. The plan waits there for your Save.</p>
    </>
  );
}
