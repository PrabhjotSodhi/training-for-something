import { useEffect, useRef, useState } from "react";
import { getJson, postJson } from "../http";
import { AppLogo } from "../ui/AppLogo";
import { Notice } from "../ui/Notice";
import { Sheet } from "../ui/Sheet";
import { Spinner } from "../ui/Spinner";
import { readOverviewAgain } from "../pages/useOverview";
import type { WeekProps } from "./Week";
import { Check } from "lucide-react";
import { Icon } from "../ui/Icon";

export type Session = WeekProps["days"][number]["sessions"][number];
export type Send = NonNullable<Session["sends"]>[number];
type Target = { id: string; title: string };

/** A planned session: its day, size and time, then the app routine it goes into. */
export function SessionSheet({ open, day, onClose }: { open?: Session; day: string; onClose: () => void }) {
  // The last session stays drawn while the sheet slides away.
  const last = useRef(open);
  if (open) last.current = open;
  const session = last.current;
  const send = session?.sends?.[0];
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
  }, [session?.item, send?.app]);

  // A fresh overview read carries the send's own state, so the button follows that from here.
  useEffect(() => setBusy(false), [send]);

  const go = () => {
    if (!session?.item || !send || !picked) return;
    setBusy(true);
    setError(undefined);
    postJson(`/api/plan/${encodeURIComponent(session.item)}/send/${send.app}`, { target: picked }).then(readOverviewAgain, (failed: Error) => {
      setError(failed.message);
      setBusy(false);
    });
  };

  const amount = session && `${session.amount.toLocaleString(undefined, { maximumFractionDigits: 1 })} ${session.unit}`;
  const working = busy || send?.state === "sending";
  const routine = send?.state === "sending" ? send.routine : targets?.find((target) => target.id === picked)?.title;
  return (
    <Sheet open={!!open} title={session?.name ?? ""} onClose={onClose}>
      {session && (
        <ul className="date-rows">
          <li className="row"><span>Day</span><span>{day}</span></li>
          <li className="row"><span>Planned</span><span>{amount}</span></li>
          {session.minutes ? <li className="row"><span>Time</span><span>{Math.round(session.minutes)} min</span></li> : null}
        </ul>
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
          {targets?.length === 0 && <p className="card-note">No {send.label} routines yet. Make one in {send.label}, then sync.</p>}
          {!working && send.state === "sent" && <Notice done>{`In ${send.label} as ${send.routine ?? "a routine"}.`}</Notice>}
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
    </Sheet>
  );
}
