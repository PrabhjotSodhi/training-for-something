import { Dumbbell, EllipsisVertical, Share, SquarePlus, Sunrise, Unplug } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { PlateShell, useGoal } from "../cards/Plate";
import { Recovery } from "../cards/Recovery";
import { getJson, postJson } from "../http";
import { canAsk, turnOn } from "../nav/Notifications";
import { Icon } from "../ui/Icon";
import { ease, play } from "../ui/motion";
import { Sheet } from "../ui/Sheet";
import { Toast } from "../ui/Toast";
import { newest, releases, type Art, type Page, type Row } from "./releases";
import "../food/food.css";
import "./whats-new.css";

function TMark() {
  return (
    <svg className="wn-mark" viewBox="0 0 96 96" aria-hidden="true">
      <rect x="18" y="22" width="44" height="9" rx="1" />
      <rect x="35.5" y="22" width="9" height="52" rx="1" />
      <rect className="wn-cursor" x="52" y="66" width="26" height="8" rx="4" />
    </svg>
  );
}

function Mark({ version }: { version: string }) {
  return (
    <PlateShell colour={useGoal()}>
      <TMark />
      <div className="wn-version">
        <span className="plate-label">TFS</span>
        <span>{version}</span>
      </div>
    </PlateShell>
  );
}

/** The TFS icon as it sits on a Home Screen. */
function AppIcon() {
  return (
    <div className="wn-glow">
      <div className="wn-app-icon"><PlateShell colour={useGoal()}><TMark /></PlateShell></div>
    </div>
  );
}

const messages = [
  ["You slept 5 h 10", "Swap today’s intervals for an easy run?", "7:40"],
  ["Easy run synced", "8.2 km · 46 min · 142 bpm", "18:12"],
];

/** Two notifications as a phone shows them. */
function Messages() {
  const colour = useGoal();
  return (
    <div className="wn-glow wn-messages">
      {messages.map(([title, text, time], i) => (
        <div key={title} className="wn-message" style={{ "--i": i } as CSSProperties}>
          <span className="wn-message-icon"><PlateShell colour={colour}><TMark /></PlateShell></span>
          <div><b>{title}</b><span>{text}</span></div>
          <time>{time}</time>
        </div>
      ))}
    </div>
  );
}

function Rings() {
  return (
    <div className="wn-glow">
      <div className="wn-card">
        <Recovery channels={[{ name: "Cardio", percent: 82, hours_left: 8 }, { name: "Strength", percent: 46, hours_left: 30 }]} />
      </div>
    </div>
  );
}

// Lanes from the top: awake, REM, core, deep. Minutes from bedtime.
const night: [lane: number, from: number, to: number][] = [
  [2, 0, 38], [3, 38, 92], [2, 92, 150], [1, 150, 172], [0, 172, 178], [2, 178, 226], [3, 226, 254],
  [2, 254, 312], [1, 312, 348], [2, 348, 396], [0, 396, 401], [1, 401, 438], [2, 438, 452],
];
const NIGHT_END = 452;

function Night() {
  return (
    <div className="wn-glow">
      <div className="wn-card">
        <div className="wn-card-top"><span>Last night</span><span>23:10 to 06:42</span></div>
        <div className="wn-number big-number">7<span> h </span>32<span> min</span></div>
        <div className="wn-night">
          {night.map(([lane, from, to], i) => (
            <i key={i} className={`wn-stage-${lane}`} style={{ "--i": i, left: `${(from / NIGHT_END) * 100}%`, width: `${((to - from) / NIGHT_END) * 100}%`, top: `${lane * 25}%` } as CSSProperties} />
          ))}
        </div>
      </div>
    </div>
  );
}

const macros = [["protein_g", "Protein", 42], ["carbs_g", "Carbs", 71], ["fat_g", "Fat", 18]] as const;

function Meal() {
  const total = macros.reduce((sum, [, , grams]) => sum + grams, 0);
  return (
    <div className="wn-glow">
      <div className="wn-card">
        <div className="wn-card-top"><span>Lunch</span><span>12:40</span></div>
        <div className="wn-number big-number">640<span> kcal</span></div>
        <div className="wn-macros">
          {macros.map(([key, , grams], i) => <i key={key} className={`macro-${key}`} style={{ "--i": i, flexGrow: grams / total } as CSSProperties} />)}
        </div>
        <div className="wn-legend">
          {macros.map(([key, name, grams]) => <span key={key}><i className={`macro-${key}`} />{name} {grams} g</span>)}
        </div>
      </div>
    </div>
  );
}

const arts: Record<Art, (props: { version: string }) => ReactNode> = { mark: Mark, night: Night, meal: Meal, icon: AppIcon, messages: Messages, recovery: Rings };

/** A cover sheet of one or more pages: a picture, a heading, a line and rows. Continue leads to the last page's button, which runs onFinish. */
function PagesSheet({ title, version, pages, finish, onFinish, onClose }: { title: string; version: string; pages: Page[]; finish: string; onFinish?: () => void; onClose: () => void }) {
  const [at, setAt] = useState(0);
  const [open, setOpen] = useState(true);
  const content = useRef<HTMLDivElement>(null);
  const page = pages[at];
  const last = at === pages.length - 1;
  const Art = arts[page.art];
  const close = () => {
    setOpen(false);
    onClose();
  };
  // The page that leaves fades up and out, then the next one rises in on its own key.
  const next = () => {
    if (last) {
      onFinish?.();
      return close();
    }
    play(content.current!, [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-12px)" }], { duration: 160, easing: ease.exit })
      .then(() => setAt(at + 1));
  };

  return (
    <Sheet open={open} title={title} cover tall={pages.length > 1} onClose={close}>
      <div className="wn" ref={content} key={at}>
        <div className="wn-art"><Art version={version} /></div>
        <div className="wn-mask"><h3 className="wn-title">{page.title}</h3></div>
        <p className="wn-text">{page.text}</p>
        {page.rows && (
          <ul className="wn-rows">
            {page.rows.map((row, i) => (
              <li key={row.title} style={{ "--i": i } as CSSProperties}>
                <span className="wn-icon"><Icon of={row.icon} size={24} /></span>
                <div><b>{row.title}</b><span>{row.text}</span></div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <footer className="wn-footer">
        {pages.length > 1 && (
          <div className="step-progress" role="progressbar" aria-label="Page" aria-valuemin={1} aria-valuemax={pages.length} aria-valuenow={at + 1}>
            <span style={{ width: `${((at + 1) / pages.length) * 100}%` }} />
          </div>
        )}
        <button type="button" className="button primary large wn-next" onClick={next}>{last ? finish : "Continue"}</button>
      </footer>
    </Sheet>
  );
}

const APP_SHEET_KEY = "tfs-app-sheet-seen";
const ASKED_KEY = "tfs-notifications-asked";
const agent = navigator.userAgent;
const apple = /iPhone|iPad|iPod/.test(agent) || (agent.includes("Macintosh") && navigator.maxTouchPoints > 1);
const android = agent.includes("Android");

/** TFS opened from its Home Screen icon. */
export const installed = () =>
  matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;

const inPhoneBrowser = () => matchMedia("(pointer: coarse)").matches && !installed();

const appleSteps: Row[] = [
  { icon: Share, title: "Tap Share in Safari", text: "It sits at the bottom. If you cannot see it, tap the three dots first." },
  { icon: SquarePlus, title: "Tap Add to Home Screen", text: "Then tap Add. TFS shows up with your apps." },
];
const androidSteps: Row[] = [
  { icon: EllipsisVertical, title: "Tap the menu in Chrome", text: "The three dots at the top right." },
  { icon: SquarePlus, title: "Tap Add to Home screen", text: "Some phones say Install app. Then tap Install." },
];

const appPage: Page[] = [{
  art: "icon",
  title: "Use TFS like an app",
  text: "Highly recommended. TFS opens full screen from its own icon.",
  rows: apple ? appleSteps : android ? androidSteps : [...appleSteps, ...androidSteps],
}];

const notificationsPage: Page[] = [{
  art: "messages",
  title: "Would you like notifications?",
  text: "Know if today’s plan still fits before you open TFS. Choose which ones you get in Settings.",
  rows: [
    { icon: Sunrise, title: "Morning message", text: "Once a day, after your sleep syncs." },
    { icon: Dumbbell, title: "New workouts", text: "When one syncs, with its numbers." },
    { icon: Unplug, title: "Connection problems", text: "When an app stops syncing." },
  ],
}];

/** One sheet a visit. After an update, What's new shows once across all devices. A phone browser then hears once about the
    Home Screen icon. A device that can show notifications is asked about them once. */
export function UpdateSheets() {
  const [toast, setToast] = useState<string>();
  const [due, setDue] = useState<"news" | "app" | "notifications">();
  useEffect(() => {
    const app = async () => {
      if (inPhoneBrowser() && !localStorage.getItem(APP_SHEET_KEY)) setDue("app");
      else if (!localStorage.getItem(ASKED_KEY) && (await canAsk())) setDue("notifications");
    };
    getJson<{ show: boolean }>(`/api/profile/whats-new?newest=${newest}`).then(
      (answer) => (answer.show ? setDue("news") : app()),
      () => undefined,
    );
  }, []);

  if (due === "news") {
    return <PagesSheet title={`What's new in TFS ${newest}`} version={newest} pages={releases[newest]} finish="Done"
      onClose={() => postJson("/api/profile/whats-new", { version: newest }).catch(() => undefined)} />;
  }
  if (due === "app") return <PagesSheet title="Use TFS like an app" version={newest} pages={appPage} finish="Got it" onClose={() => localStorage.setItem(APP_SHEET_KEY, "1")} />;
  if (due === "notifications") {
    return (
      <>
        <PagesSheet title="Notifications" version={newest} pages={notificationsPage} finish="Allow notifications"
          onFinish={() => turnOn().then(() => setToast("Notifications are on"), (reason: Error) => setToast(reason.message))}
          onClose={() => localStorage.setItem(ASKED_KEY, "1")} />
        <Toast message={toast} onDone={() => setToast(undefined)} />
      </>
    );
  }
  return null;
}
