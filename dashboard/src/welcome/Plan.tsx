import { confetti } from "../ui/celebrate";
import { useEffect, useState } from "react";
import { getJson, HttpError, postJson } from "../http";
import type { FirstPlan, GoalWords, PlanRun, PlanSession, PlanStarted, WelcomeInfo } from "./types";
import { Spinner } from "../ui/Spinner";
import { Notice } from "../ui/Notice";
import { Activity, Dumbbell, Flag, Flame, Heart, MapIcon, Moon, Zap } from "lucide-react";
import { Icon } from "../ui/Icon";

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
      postJson<PlanStarted>("/api/welcome/plan", {
        ...words, sentence: words.sentence.trim(), wait_for_data: !withoutData,
      }).then(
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
      }, (reason) => {
        // A missing run will never finish. Keep retrying temporary connection errors.
        if (reason instanceof HttpError && reason.status === 404) setState({ name: "failed", message: "" });
        else setState({ ...state });
      });
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [state]);

  const buildWithoutData = () => {
    setWithoutData(true);
    setState({ name: "starting" });
  };
  return { state, buildWithoutData, rebuild: () => setState({ name: "starting" }) };
}

/** The message to paste into any AI tool, with the goal in the person's own words. */
const message = (info: WelcomeInfo | undefined, words: GoalWords) =>
  [
    info?.plan_message ?? "Use TFS to build my first week of training.",
    `I am training for: ${words.type}.`,
    words.sentence,
    "For an event, verify the date against the official schedule for that year and include the link.",
  ].filter(Boolean).join(" ");

function CopyMessage({ text }: { text: string }) {
  const [copied, setCopied] = useState<boolean>();
  return (
    <div className="welcome-copy">
      <p className="welcome-copy-text">{text}</p>
      <button type="button" className="button large" onClick={() =>
        (navigator.clipboard?.writeText(text) ?? Promise.reject()).then(() => setCopied(true), () => setCopied(false))}>
        {copied ? "Copied" : "Copy message"}
      </button>
      {copied === false && <p className="welcome-caption" role="status">Select the message and copy it by hand.</p>}
    </div>
  );
}

const short = (date: string) => day(date, { weekday: "short", day: "numeric", month: "short" }).replace(",", "");

const ICONS = { race: Flag, easy: Heart, long: MapIcon, intervals: Zap, tempo: Flame, strength: Dumbbell, rest: Moon, other: Activity };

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
        <Icon of={ICONS[icon]} size={20} />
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
      {plan.goal && <PlanRow icon="race" label={plan.goal} detail="Goal" when={plan.goal_date ? day(plan.goal_date, { day: "numeric", month: "short", year: "numeric" }) : ""} />}
      {plan.sessions.map((session) => (
        <PlanRow key={`${session.date}-${session.label}`} icon={kind(session)} label={session.label}
          detail={session.minutes ? `${session.minutes} min` : ""} when={short(session.date)} />
      ))}
    </ul>
  );
}

/** The last step: the plan as it is built, then what it holds, with one Save that opens the Overview. */
export function Plan({ words, onChange, onDone }: {
  words: GoalWords;
  onChange: (words: GoalWords) => void;
  onDone: () => void;
}) {
  const { state, buildWithoutData, rebuild } = usePlan(words);
  const [edit, setEdit] = useState<string>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(run: number) {
    setSaving(true);
    setError("");
    try {
      await postJson(`/api/proposals/${run}/save`);
      onDone();
      confetti();
    } catch (reason) {
      setError((reason as Error).message);
      setSaving(false);
    }
  }

  // The copy prompt is only needed if planning fails. A normal start checks the planner once.
  const [info, setInfo] = useState<WelcomeInfo>();
  const needsCopy = state.name === "no-tool" || state.name === "failed";
  useEffect(() => {
    if (needsCopy) getJson<WelcomeInfo>("/api/welcome").then(setInfo, () => undefined);
  }, [needsCopy]);

  const overview = <button type="button" className="button text" onClick={onDone}>Open Overview</button>;

  if (state.name === "ready") {
    const { plan, run } = state;
    if (edit !== undefined) {
      return (
        <form className="welcome-sentence" onSubmit={(event) => {
          event.preventDefault();
          if (!edit.trim() || edit.trim() === words.sentence.trim()) return;
          onChange({ ...words, sentence: edit.trim() });
          setEdit(undefined);
          setError("");
          rebuild();
        }}>
          <h1 className="welcome-title">What needs to change?</h1>
          <label className="welcome-text" htmlFor="revise-week">Update your goal or schedule for a new draft.</label>
          <textarea id="revise-week" className="welcome-words" autoFocus rows={4} maxLength={200}
            placeholder="Keep Friday free. Move my long run to Sunday." value={edit}
            onChange={(event) => setEdit(event.target.value)} />
          <div className="welcome-actions">
            <button className="button primary large" disabled={!edit.trim() || edit.trim() === words.sentence.trim()}>Update draft</button>
            <button type="button" className="button text" onClick={() => setEdit(undefined)}>Cancel</button>
          </div>
        </form>
      );
    }
    return (
      <>
        <h1 className="welcome-title">Your first week</h1>
        <p className="welcome-text">{plan.why}</p>
        <Week plan={plan} />
        {error && <Notice>{error}</Notice>}
        <div className="welcome-actions">
          <button type="button" className="button primary large" disabled={saving} aria-busy={saving} onClick={() => save(run)}>
            {saving && <Spinner />}
            {saving ? "Saving…" : "Save plan"}
          </button>
          <button type="button" className="button text" disabled={saving} onClick={() => setEdit(words.sentence)}>Edit goal or schedule</button>
        </div>
      </>
    );
  }

  if (needsCopy) {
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
      <h1 className="welcome-title">{waiting ? `Waiting for ${state.apps.join(" and ")} data` : "Building your week"}</h1>
      <p className="welcome-text">
        {waiting
          ? "Your plan starts from your recent training. The first sync usually takes a few minutes."
          : "Your AI tool is reading your goal and your data. This can take a few minutes."}
      </p>
      <div className="welcome-progress" role="status" aria-label={waiting ? "Waiting for data" : "Planning"}><span /></div>
      <div className="welcome-actions">
        {waiting && <button type="button" className="button large" onClick={buildWithoutData}>Build without my data</button>}
        {overview}
      </div>
      <p className="welcome-caption">You can open your Overview now. The plan waits there for your Save.</p>
    </>
  );
}
