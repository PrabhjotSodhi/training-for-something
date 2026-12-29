import { useEffect, useState } from "react";
import type { components } from "../api";
import { getJson, onThisComputer, postJson } from "../http";
import { Switch } from "../ui/Switch";

// iPhones offer messages only to a page opened from the Home Screen.
const works = isSecureContext && !onThisComputer && "PushManager" in window && "serviceWorker" in navigator;
const instead = onThisComputer ? "Turn on from your phone" : isSecureContext ? "Add TFS to your Home Screen first" : "Needs Tailscale";

const push = async () => (await navigator.serviceWorker.ready).pushManager;

async function turnOn() {
  // The phone asks only right after a tap, so this comes first.
  if ((await Notification.requestPermission()) !== "granted") throw new Error("Allow notifications for TFS in your phone’s settings.");
  const { key } = await getJson<components["schemas"]["PublicKey"]>("/api/messages/key");
  const phone = await (await push()).subscribe({ userVisibleOnly: true, applicationServerKey: key });
  await postJson("/api/messages/on", phone.toJSON());
}

async function turnOff() {
  const phone = await (await push()).getSubscription();
  if (!phone) return;
  await postJson("/api/messages/off", { endpoint: phone.endpoint });
  await phone.unsubscribe();
}

/** The switch for the coach's morning message on this phone. */
export function MorningMessage({ onToast }: { onToast: (message: string) => void }) {
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (works) push().then((each) => each.getSubscription()).then((phone) => setOn(!!phone), () => undefined);
  }, []);
  const toggle = () => {
    setBusy(true);
    setOn(!on);
    (on ? turnOff() : turnOn()).catch((reason: Error) => {
      setOn(on);
      onToast(reason.message);
    }).finally(() => setBusy(false));
  };
  // The online dashboard has no TFS behind it to send a message.
  if (import.meta.env.BASE_URL !== "/") return null;
  return (
    <div className="row">
      <span className="row-label" id="morning-message">Morning message</span>
      {works ? <Switch on={on} disabled={busy} labelledBy="morning-message" onToggle={toggle} /> : <span>{instead}</span>}
    </div>
  );
}
