import { useEffect, useState } from "react";
import type { components } from "../api";
import { getJson, onThisComputer, postJson } from "../http";
import { Switch } from "../ui/Switch";

type Choices = components["schemas"]["Choices"];

/** The online dashboard has no TFS behind it to send a message. */
export const hasNotifications = import.meta.env.BASE_URL === "/";

// iPhones offer notifications only to a page opened from the Home Screen.
const works = hasNotifications && isSecureContext && !onThisComputer && "PushManager" in window && "serviceWorker" in navigator;
const instead = onThisComputer ? "Turn on from your phone" : isSecureContext ? "Add TFS to your Home Screen first" : "Needs Tailscale";

const kinds = [
  ["morning", "Morning message", "If today’s plan still fits"],
  ["workouts", "New workouts", "When one syncs"],
  ["problems", "Connection problems", "When an app stops syncing"],
] as const;

const push = async () => (await navigator.serviceWorker.ready).pushManager;
const subscription = async () => (await push()).getSubscription();

/** This device can show notifications, and nobody has said yes or no to them here. */
export const canAsk = async () => works && Notification.permission !== "denied" && !(await subscription());

export async function turnOn() {
  // The phone asks only right after a tap, so this comes first.
  if ((await Notification.requestPermission()) !== "granted") throw new Error("Allow notifications for TFS in your phone’s settings.");
  const { key } = await getJson<components["schemas"]["PublicKey"]>("/api/messages/key");
  const phone = await (await push()).subscribe({ userVisibleOnly: true, applicationServerKey: key });
  await postJson("/api/messages/on", phone.toJSON());
}

async function turnOff() {
  const phone = await subscription();
  if (!phone) return;
  await postJson("/api/messages/off", { endpoint: phone.endpoint });
  await phone.unsubscribe();
}

/** Save the changed choices for this phone. With none, only read them. */
async function choose(change: Partial<Choices> = {}) {
  const phone = await subscription();
  return phone ? postJson<Choices>("/api/messages/choices", { endpoint: phone.endpoint, ...change }) : undefined;
}

/** The Settings rows: one switch for this phone, then one for each kind of message. */
export function Notifications({ onToast }: { onToast: (message: string) => void }) {
  const [choices, setChoices] = useState<Choices>();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (works) choose().then(setChoices, () => undefined);
  }, []);
  /** The switch moves at once, and goes back if TFS refuses. */
  const change = (next: Choices | undefined, save: () => Promise<unknown>) => {
    setBusy(true);
    setChoices(next);
    save().catch((reason: Error) => {
      setChoices(choices);
      onToast(reason.message);
    }).finally(() => setBusy(false));
  };
  const toggle = () => choices
    ? change(undefined, turnOff)
    : change({ morning: true, workouts: true, problems: true }, turnOn);
  return (
    <>
      <div className="row">
        <span className="row-label" id="notifications">Allow notifications</span>
        {works ? <Switch on={!!choices} disabled={busy} labelledBy="notifications" onToggle={toggle} /> : <span>{instead}</span>}
      </div>
      {choices && kinds.map(([kind, title, text]) => (
        <div className="row" key={kind}>
          <span className="row-text">
            <span id={`notify-${kind}`}>{title}</span>
            <span>{text}</span>
          </span>
          <Switch on={choices[kind]} disabled={busy} labelledBy={`notify-${kind}`}
            onToggle={() => change({ ...choices, [kind]: !choices[kind] }, () => choose({ [kind]: !choices[kind] }))} />
        </div>
      ))}
    </>
  );
}
