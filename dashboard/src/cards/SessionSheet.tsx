import { useEffect, useRef, useState } from "react";
import { getJson, postJson, SLOW_MS } from "../http";
import { AppLogo } from "../ui/AppLogo";
import { Notice } from "../ui/Notice";
import { Sheet } from "../ui/Sheet";
import { Spinner } from "../ui/Spinner";
import { readOverviewAgain } from "../pages/useOverview";
import type { WeekProps } from "./Week";
import { Activity, Check, Dumbbell, PersonRunning, Sparkles, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";
import { distance, ExerciseRows, time, totals } from "../today/Exercises";

export type Session = WeekProps["days"][number]["sessions"][number];
export type Send = NonNullable<Session["sends"]>[number];
type Part = NonNullable<Session["parts"]>[number];
type Target = { id: string; title: string };

export const states = { done: "Done", planned: "Planned", missed: "Missed", unknown: "Unconfirmed" };

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

/** The size of a session and its time, without the ones it does not have. */
export function sizeOf({ amount, unit, minutes }: Session): [string, string, string][] {
  const size: [string, string, string][] = [];
  if (amount > 0 && unit !== "min") size.push([unit === "sets" ? "Sets" : "Distance", number(amount), unit]);
  if (minutes) size.push(["Time", String(Math.round(minutes)), "min"]);
  return size;
}

/** Folds a part, or a pair such as fast and recovery, that repeats back to back. */
function repeats(parts: Part[]) {
  const blocks: { times: number; parts: Part[] }[] = [];
  for (let at = 0; at < parts.length; ) {
    const from = (start: number, size: number) => JSON.stringify(parts.slice(start, start + size));
    const timesOf = (size: number) => {
      let times = 1;
      while (from(at + times * size, size) === from(at, size)) times++;
      return times;
    };
    const size = timesOf(1) === 1 && timesOf(2) > 1 ? 2 : 1;
    const times = timesOf(size);
    blocks.push({ times, parts: parts.slice(at, at + size) });
    at += times * size;
  }
  return blocks;
}

const SPORTS: Record<string, LucideIcon> = { run: PersonRunning, strength: Dumbbell };

/** Warm up, recovery and cool down, from the coach's own word for the step. Everything else is the work of the session. */
const easy = ({ kind, label }: Part) => /warm|cool|recover|rest/i.test(`${kind} ${label ?? ""}`);

const pace = (minutes: number, km: number) => {
  const seconds = Math.round((minutes * 60) / km);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} /km`;
};

/** One step: its name, its targets and its length. A pair that repeats counts on its first step, and the second follows each one. */
function StepRow({ part, run, times, after }: { part: Part; run: boolean; times: number; after: boolean }) {
  const targets = [
    after && "After each",
    part.reps != null && `${part.reps} reps`,
    part.weight_kg != null && `${number(part.weight_kg)} kg`,
    part.minutes != null && part.km != null && distance(part.km),
    run && part.minutes && part.km && pace(part.minutes, part.km),
    part.avg_hr != null && `${Math.round(part.avg_hr)} bpm`,
  ].filter(Boolean);
  const length = part.minutes != null ? time(part.minutes) : part.km != null && distance(part.km);
  const kind = part.kind.replaceAll("_", " ");
  return (
    <li className="row session-step" data-easy={easy(part) || undefined}>
      <div className="row-text">
        <span>{part.label ?? kind[0].toUpperCase() + kind.slice(1)}</span>
        {targets.length > 0 && <span>{targets.join(" · ")}</span>}
      </div>
      <b>{[times > 1 && !after && `${times} ×`, length].filter(Boolean).join(" ")}</b>
    </li>
  );
}

function Steps({ parts, run }: { parts: Part[]; run: boolean }) {
  return (
    <ol className="rows">
      {repeats(parts).flatMap(({ times, parts: steps }, index) =>
        steps.map((part, inner) => <StepRow key={`${index}-${inner}`} part={part} run={run} times={times} after={inner > 0} />),
      )}
    </ol>
  );
}

/** The shape of a run: steps as wide as they are long, with the work in the goal colour. Steps are all timed or all measured, or it stays away. */
function StepBar({ parts }: { parts: Part[] }) {
  const unit = (["minutes", "km"] as const).find((name) => parts.every((part) => part[name]));
  if (!unit) return null;
  return (
    <div className="session-shape" aria-hidden="true">
      {parts.map((part, index) => <i key={index} data-easy={easy(part) || undefined} style={{ flexGrow: part[unit]! }} />)}
    </div>
  );
}

/** The state and day, the size over what to do, then the coach's own words in a card that says so. */
function SessionPlan({ session, day }: { session: Session; day: string }) {
  const { exercises, parts, state, sport, why } = session;
  const when = new Date(`${day}T00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  // Exercises count their own sets.
  const size = [...sizeOf(session).filter(([label]) => label !== "Sets" || !exercises), ...(exercises ? totals(exercises) : [])];
  const run = sport === "run";
  // One part with nothing but a size says the same as the numbers above it, unless a run adds its pace.
  const steps = parts && (parts.length > 1 || (run && parts[0].km && parts[0].minutes) || Object.keys(parts[0]).some((name) => !["kind", "km", "minutes"].includes(name))) ? parts : undefined;
  return (
    <div className="session-plan">
      <p className="session-when"><Icon of={SPORTS[sport] ?? Activity} size={20} />{states[state]} · {when}</p>
      {(size.length > 0 || steps || exercises) && <div className="card lead-card session-card">
        {size.length > 0 && (
          <p className="session-size">
            {size.map(([label, value, unit]) => <span key={label} className="big-number">{value}<span> {label === "Volume" ? `${unit} total` : unit ?? label.toLowerCase()}</span></span>)}
          </p>
        )}
        {steps && <><StepBar parts={steps} /><Steps parts={steps} run={run} /></>}
        {exercises && <ExerciseRows exercises={exercises} />}
      </div>}
      {why && <div className="card session-note"><h3 className="card-title"><Icon of={Sparkles} size={20} />Coach note</h3><p>{why}</p></div>}
    </div>
  );
}

/** A session with no workout of its own: what to do, the coach's reason, then the app routine it goes into. */
export function SessionSheet({ open, day, onClose }: { open?: Session; day: string; onClose: () => void }) {
  // The last session stays drawn while the sheet slides away.
  const last = useRef({ session: open, day });
  if (open) last.current = { session: open, day };
  const { session, day: date } = last.current;
  const send = session?.state === "planned" ? session.sends?.[0] : undefined;
  const [targets, setTargets] = useState<Target[]>();
  const [picked, setPicked] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  /** The routine sent from this open sheet, so the button can say it arrived. */
  const [sentTo, setSentTo] = useState<string>();

  useEffect(() => {
    setSentTo(undefined);
    setTargets(undefined);
    setError(undefined);
    if (!send) return;
    getJson<Target[]>(`/api/apps/${send.app}/targets`, {}, SLOW_MS).then(
      (found) => {
        setTargets(found);
        setPicked(found.find((target) => target.title === send.routine)?.id);
      },
      (failed: Error) => setError(failed.message),
    );
  }, [session?.item, send?.app]);

  // A fresh overview read carries the send's own state, so the button follows that from here.
  useEffect(() => setBusy(false), [send]);

  const go = () => {
    if (!session?.item || !send || !picked) return;
    setBusy(true);
    setError(undefined);
    postJson(`/api/plan/${encodeURIComponent(session.item)}/send/${send.app}`, { target: picked }).then(() => {
      setSentTo(picked);
      readOverviewAgain();
    }, (failed: Error) => {
      setError(failed.message);
      setBusy(false);
    });
  };

  const working = busy || send?.state === "sending";
  const arrived = !working && send?.state === "sent" && !!sentTo && sentTo === picked;
  const routine = send?.state === "sending" ? send.routine : targets?.find((target) => target.id === picked)?.title;
  return (
    <Sheet open={!!open} title={session?.name ?? ""} onClose={onClose}>
      {session && <SessionPlan session={session} day={date} />}
      {send && (
        <>
          <h3 className="card-title session-app"><AppLogo label={send.label} />{send.label} routine</h3>
          {targets && targets.length > 0 && (
            <ul className="date-rows">
              {targets.map((target) => (
                <li key={target.id}>
                  <button type="button" className="row" aria-current={picked === target.id ? "true" : undefined} onClick={() => setPicked(target.id)}>
                    <span>{target.title}</span>
                    {picked === target.id && (
                      <Icon of={Check} size={20} />
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {targets?.length === 0 && <p className="card-note">No routines · Create in {send.label} and sync</p>}
          {!working && send.state === "sent" && <Notice done>{`${send.label} · ${send.routine ?? "Sent"}`}</Notice>}
          {!working && send.state === "needs_you" && send.message && <Notice>{send.message}</Notice>}
          {error && <Notice>{error}</Notice>}
          <div className="food-actions">
            <button type="button" className="button primary" disabled={!picked || working || arrived} aria-busy={working} onClick={go}>
              {working && <Spinner />}
              {arrived && <Icon of={Check} size={20} />}
              {working ? `Sending to ${routine ?? send.label}…` : arrived ? `Sent to ${send.label}` : send.retry ? "Try again" : `Send to ${send.label}`}
            </button>
          </div>
        </>
      )}
    </Sheet>
  );
}
