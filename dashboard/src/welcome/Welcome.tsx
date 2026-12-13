import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { PlateShell } from "../cards/Plate";
import type { Profile, Town } from "../greeting/types";
import { getJson, postJson } from "../http";
import { ease, play } from "../ui/motion";
import { Apps } from "./Apps";
import { Hello } from "./Hello";
import { GoalSentence, GoalTiles, tiles } from "./Goal";
import { Plan } from "./Plan";
import { markSeen } from "./seen";
import type { Colour, GoalWords, WelcomeInfo } from "./types";
import "./welcome.css";
import { Spinner } from "../ui/Spinner";
import { Notice } from "../ui/Notice";
import { ChevronLeft } from "lucide-react";
import { Icon } from "../ui/Icon";

type Step = "hello" | "you" | "goal" | "words" | "apps" | "plan";
const ORDER: Step[] = ["hello", "you", "goal", "words", "apps", "plan"];
const DOTS: Step[] = ["you", "goal", "apps", "plan"];

/** The city part of the time zone, such as Auckland for Pacific/Auckland. A guess the person can change. */
const zoneCity = () => Intl.DateTimeFormat().resolvedOptions().timeZone.split("/").pop()?.replaceAll("_", " ") ?? "";

type Details = { name: string; town: string };

function You({ initial, onNext }: { initial: Details; onNext: (details: Details) => void }) {
  const [name, setName] = useState(initial.name);
  const [town, setTown] = useState(initial.town);
  const [busy, setBusy] = useState<"weather" | "save">();
  const [error, setError] = useState("");

  async function next(weather: boolean) {
    if (busy) return;
    setBusy(weather ? "weather" : "save");
    setError("");
    try {
      let found: Town | undefined;
      if (weather) {
        [found] = await postJson<Town[]>("/api/profile/find-town", { town: town.trim() });
        if (!found) throw new Error("TFS could not find that town. Check the spelling, or leave it empty.");
      }
      const profile: Profile = { first_name: name.trim() || null, place: null, latitude: null, longitude: null, weather: !!found, ...found };
      await postJson("/api/profile", profile);
      onNext({ name, town });
    } catch (reason) {
      setError((reason as Error).message);
      setBusy(undefined);
    }
  }

  return (
    <form onSubmit={(event) => { event.preventDefault(); void next(false); }}>
      <div className="welcome-fields">
        <label className="welcome-field">
          <span>Name</span>
          <input value={name} maxLength={40} autoComplete="given-name" placeholder="Optional" onChange={(event) => setName(event.target.value)} />
        </label>
        <label className="welcome-field">
          <span>Town</span>
          <input value={town} maxLength={80} autoComplete="address-level2" placeholder="Optional" onChange={(event) => setTown(event.target.value)} />
        </label>
      </div>
      {error && <Notice>{error}</Notice>}
      <div className="welcome-actions">
        {town.trim() && (
          <button type="button" className="button primary large" disabled={!!busy} aria-busy={busy === "weather"}
            onClick={() => next(true)}>
            {busy === "weather" && <Spinner />}
            Use local weather
          </button>
        )}
        <button type="submit" className={town.trim() ? "button text" : "button primary large"} disabled={!!busy} aria-busy={busy === "save"}>
          {busy === "save" && <Spinner />}
          {town.trim() ? "Continue without weather" : "Continue"}
        </button>
      </div>
    </form>
  );
}

const TITLES: Partial<Record<Step, string>> = {
  you: "About you",
  goal: "What are you training for?",
  apps: "Connect your apps",
};
const TEXTS: Partial<Record<Step, string>> = {
  you: "Local weather shares your town and approximate location with Open-Meteo.",
  apps: "TFS reads them on this computer, and your AI tool plans from the same data. Skip any you do not use.",
};

/** The first-run welcome on the goal plate: hello, you, goal, apps, then the first plan. Opens once per device. */
export function Welcome() {
  const [details, setDetails] = useState(() => ({ name: "", town: zoneCity() }));
  const [step, setStep] = useState<Step>("hello");
  const [colour, setColour] = useState<Colour>("orange");
  const [type, setType] = useState<string>();
  const [words, setWords] = useState<GoalWords>();
  const [info, setInfo] = useState<WelcomeInfo>();
  const body = useRef<HTMLDivElement>(null);
  const direction = useRef(1);

  useEffect(() => markSeen(), []);

  // Read again on the plan step, since an AI tool may have been connected on the apps step.
  const planStep = step === "plan";
  useEffect(() => {
    getJson<WelcomeInfo>("/api/welcome").then(setInfo, () => undefined);
  }, [planStep]);

  useEffect(() => {
    document.documentElement.dataset.goal = colour;
  }, [colour]);

  useLayoutEffect(() => {
    const element = body.current;
    if (!element) return;
    // Each part of the new step slides in from the side it came from, a beat after the one above.
    if (step !== "hello") {
      const items = ".welcome-tile, .welcome-app, .welcome-field, .plan-row";
      const parts = [...element.children].flatMap((child) => {
        const inside = [...child.querySelectorAll(items)];
        return inside.length ? inside : [child];
      });
      parts.forEach((part, index) => {
        const from = `translateX(${48 * direction.current}px)`;
        play(part, [{ opacity: 0, transform: from }, { opacity: 1, transform: "none" }],
          { duration: 760, delay: Math.min(index, 12) * 45, easing: ease.open, fill: "backwards" });
      });
    }
    // Focus lands on the step's heading, so no field starts out selected.
    const heading = element.querySelector<HTMLElement>("h1");
    if (heading) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
    }
  }, [step]);

  const go = (next: Step) => {
    direction.current = ORDER.indexOf(next) > ORDER.indexOf(step) ? 1 : -1;
    setStep(next);
  };
  const back = () => go(step === "apps" && !type ? "goal" : ORDER[ORDER.indexOf(step) - 1]);
  const leave = () => {
    location.hash = "";
  };
  const dot = DOTS.indexOf(step === "words" ? "goal" : step);
  const skip: Partial<Record<Step, () => void>> = { you: () => go("goal"), goal: () => go("apps") };
  const tile = tiles.find((option) => option.type === type);

  return (
    <div className="welcome">
      <PlateShell colour={colour}>
        <header className="welcome-top">
          {step !== "hello" ? (
            <button type="button" className="round-button glass" aria-label="Back" onClick={back}>
              <Icon of={ChevronLeft} size={20} />
            </button>
          ) : <span className="welcome-back-space" />}
          {dot >= 0 ? (
            <div className="welcome-steps" role="progressbar" aria-label="Setup" aria-valuemin={1} aria-valuemax={DOTS.length} aria-valuenow={dot + 1}>
              <span style={{ width: `${((dot + 1) / DOTS.length) * 100}%` }} />
            </div>
          ) : <span />}
          {skip[step] ? <button type="button" className="button text welcome-skip" onClick={skip[step]}>{step === "goal" ? "Not now" : "Skip"}</button> : <span />}
        </header>
        <div className="welcome-body" ref={body} key={step}>
          {step === "hello" && <Hello onStart={() => go("you")} />}
          {TITLES[step] && <h1 className="welcome-title">{TITLES[step]}</h1>}
          {TEXTS[step] && <p className="welcome-text">{TEXTS[step]}</p>}
          {step === "you" && <You initial={details} onNext={(next) => { setDetails(next); go("goal"); }} />}
          {step === "goal" && (
            <GoalTiles picked={type} onPick={(picked) => {
              setType(picked.type);
              setColour(picked.colour);
              go("words");
            }} />
          )}
          {step === "words" && tile && (
            <>
              <div className="welcome-picked">
                <Icon of={tile.icon} size={20} />
                {tile.type}
              </div>
              <h1 className="welcome-title">{tile.ask}</h1>
              <GoalSentence type={tile.type} onDone={(next) => {
                setWords(next);
                go("apps");
              }} />
            </>
          )}
          {step === "apps" && (
            <>
              <Apps />
              <div className="welcome-actions">
                <button type="button" className="button primary large" onClick={() => (words ? go("plan") : leave())}>
                  {words ? "Continue" : "Open Overview"}
                </button>
              </div>
            </>
          )}
          {step === "plan" && words && <Plan words={words} info={info} onDone={leave} />}
        </div>
        {step === "hello" && <p className="welcome-fine">TFS gives no medical advice. See a doctor or physio for advice about your health.</p>}
      </PlateShell>
    </div>
  );
}
