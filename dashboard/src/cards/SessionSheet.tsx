import { type ReactNode, useEffect, useRef, useState } from "react";
import { getJson, postJson } from "../http";
import { AppLogo } from "../ui/AppLogo";
import { Notice } from "../ui/Notice";
import { Sheet } from "../ui/Sheet";
import { Spinner } from "../ui/Spinner";
import { readOverviewAgain } from "../pages/useOverview";
import type { WeekProps } from "./Week";
import { Check, Circle, CircleCheck, CircleHelp, CircleX, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";
import { Exercises, TileStats } from "../today/Exercises";

export type Session = WeekProps["days"][number]["sessions"][number];
export type Send = NonNullable<Session["sends"]>[number];
type Part = NonNullable<Session["parts"]>[number];
type Target = { id: string; title: string };

export const STATES: Record<Session["state"], { word: string; icon: LucideIcon }> = {
  done: { word: "Done", icon: CircleCheck },
  planned: { word: "Planned", icon: Circle },
  missed: { word: "Missed", icon: CircleX },
  unknown: { word: "Unconfirmed", icon: CircleHelp },
};

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });
const distance = (km: number) => (km < 1 ? `${Math.round(km * 1000)} m` : `${number(km)} km`);

/** 90 seconds reads "1 min 30 s". */
function time(minutes: number) {
  const seconds = Math.round(minutes * 60);
  return [seconds >= 60 && `${Math.floor(seconds / 60)} min`, seconds % 60 > 0 && `${seconds % 60} s`].filter(Boolean).join(" ");
}

/** The size of a session and its time, without the ones it does not have. */
export function sizeOf({ amount, unit, minutes }: Session): [string, string, string][] {
  const size: [string, string, string][] = [];
  if (amount > 0 && unit !== "min") size.push([unit === "sets" ? "Sets" : "Distance", number(amount), unit]);
  if (minutes) size.push(["Time", String(Math.round(minutes)), "min"]);
  return size;
}

/** A session's way in: its workout page once a workout did it, else its detail. */
export function SessionLink({ session, onOpen, className, current, children }: { session: Session; onOpen: () => void; className: string; current?: boolean; children: ReactNode }) {
  if (session.workout) return <a className={className} href={`#training/${encodeURIComponent(session.workout)}`}>{children}</a>;
  return <button type="button" className={className} aria-current={current ? "true" : undefined} onClick={onOpen}>{children}</button>;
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

function PartRow({ part }: { part: Part }) {
  const targets = [
    part.reps != null && `${part.reps} reps`,
    part.weight_kg != null && `${number(part.weight_kg)} kg`,
    part.km != null && distance(part.km),
    part.minutes != null && time(part.minutes),
    part.avg_hr != null && `${Math.round(part.avg_hr)} bpm`,
  ].filter(Boolean);
  const kind = part.kind.replaceAll("_", " ");
  return (
    <li className="row">
      <div className="row-text">
        <span>{part.label ?? kind[0].toUpperCase() + kind.slice(1)}</span>
        {targets.length > 0 && <span>{targets.join(" · ")}</span>}
      </div>
    </li>
  );
}

function Parts({ parts }: { parts: Part[] }) {
  return (
    <ol className="rows">
      {repeats(parts).map((block, index) => block.times === 1 ? <PartRow key={index} part={block.parts[0]} /> : (
        <li key={index} className="session-repeat">
          <b>{block.times} times</b>
          <ol className="rows">{block.parts.map((part, inner) => <PartRow key={inner} part={part} />)}</ol>
        </li>
      ))}
    </ol>
  );
}

/** A session with no workout of its own: what to do, the coach's reason, then the app routine it goes into. */
export function SessionDetail({ session, day }: { session: Session; day: string }) {
  const send = session.state === "planned" ? session.sends?.[0] : undefined;
  const [targets, setTargets] = useState<Target[]>();
  const [picked, setPicked] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  useEffect(() => {
    setTargets(undefined);
    setError(undefined);
    if (!send) return;
    getJson<Target[]>(`/api/apps/${send.app}/targets`).then(
      (found) => {
        setTargets(found);
        setPicked(found.find((target) => target.title === send.routine)?.id);
      },
      (failed: Error) => setError(failed.message),
    );
  }, [session.item, send?.app]);

  // A fresh overview read carries the send's own state, so the button follows that from here.
  useEffect(() => setBusy(false), [send]);

  const go = () => {
    if (!session.item || !send || !picked) return;
    setBusy(true);
    setError(undefined);
    postJson(`/api/plan/${encodeURIComponent(session.item)}/send/${send.app}`, { target: picked }).then(readOverviewAgain, (failed: Error) => {
      setError(failed.message);
      setBusy(false);
    });
  };

  const { exercises, parts } = session;
  const state = STATES[session.state];
  // Exercises count their own sets.
  const size = sizeOf(session).filter(([name]) => name !== "Sets" || !exercises);
  const working = busy || send?.state === "sending";
  const routine = send?.state === "sending" ? send.routine : targets?.find((target) => target.id === picked)?.title;
  return (
    <>
      <p className="session-when">
        <Icon of={state.icon} />
        {[state.word, new Date(`${day}T00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })].join(" · ")}
      </p>
      {size.length > 0 && <TileStats stats={size} />}
      {/* One part with nothing but a size says the same as the numbers above it. */}
      {parts && (parts.length > 1 || Object.keys(parts[0]).some((name) => !["kind", "km", "minutes"].includes(name))) && <Parts parts={parts} />}
      {exercises && <Exercises exercises={exercises} />}
      {session.why && (
        <>
          <h3 className="card-title session-why">Why</h3>
          <p>{session.why}</p>
        </>
      )}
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
            <button type="button" className="button primary" disabled={!picked || working} aria-busy={working} onClick={go}>
              {working && <Spinner />}
              {working ? `Sending to ${routine ?? send.label}…` : send.retry ? "Try again" : `Send to ${send.label}`}
            </button>
          </div>
        </>
      )}
    </>
  );
}

export function SessionSheet({ open, day, onClose }: { open?: Session; day: string; onClose: () => void }) {
  // The last session stays drawn while the sheet slides away.
  const last = useRef({ session: open, day });
  if (open) last.current = { session: open, day };
  const { session } = last.current;
  return (
    <Sheet open={!!open} title={session?.name ?? ""} onClose={onClose}>
      {session && <SessionDetail session={session} day={last.current.day} />}
    </Sheet>
  );
}
