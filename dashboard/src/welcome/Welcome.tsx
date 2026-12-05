import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { PlateShell } from "../cards/Plate";
import { TownFinder } from "../greeting/TownFinder";
import type { Profile, Town } from "../greeting/types";
import { getJson, postJson } from "../http";
import { play } from "../ui/motion";
import { Apps, Coach } from "./Coach";
import { Goal } from "./Goal";
import { markSeen } from "./seen";
import type { Colour, WelcomeInfo } from "./types";
import "./welcome.css";

const STEPS = ["Welcome", "About you", "Your goal", "Your apps", "Your coach"];
const TITLES = [
  "Train for something",
  "What should TFS call you?",
  "What are you training for?",
  "Where your data comes from",
  "Your first week",
];
const standard = "cubic-bezier(0.2, 0, 0, 1)";

function You({ onNext }: { onNext: () => void }) {
  const [name, setName] = useState("");
  const [town, setTown] = useState<Town>();
  const [changing, setChanging] = useState(false);
  const [error, setError] = useState("");

  async function next() {
    const profile: Profile = { first_name: name, place: null, latitude: null, longitude: null, weather: false, ...town };
    try {
      await postJson("/api/profile", profile);
      onNext();
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  return (
    <>
      <label className="welcome-label">
        <span>First name</span>
        <input className="welcome-field" value={name} maxLength={40} autoComplete="given-name"
          placeholder="Your first name" onChange={(event) => setName(event.target.value)} />
      </label>
      <p className="welcome-caption">Your name stays on this computer.</p>
      <div className="welcome-label">
        <span>Town, for sunrise and sunset</span>
        {town && !changing ? (
          <div className="welcome-chosen">
            <span>{town.place}</span>
            <button type="button" onClick={() => setChanging(true)}>Change</button>
          </div>
        ) : (
          <TownFinder onPick={(picked) => {
            setTown(picked);
            setChanging(false);
          }} />
        )}
      </div>
      {error && <p className="welcome-error" role="alert">{error}</p>}
      <div className="welcome-actions">
        <button type="button" className="welcome-primary" onClick={next}>Next</button>
      </div>
    </>
  );
}

/** The first-run welcome: five steps on the plate, each one screen. Opens once per device. */
export function Welcome() {
  const [step, setStep] = useState(0);
  const [colour, setColour] = useState<Colour>("orange");
  const [info, setInfo] = useState<WelcomeInfo>();
  const body = useRef<HTMLDivElement>(null);
  const direction = useRef(1);

  useEffect(() => {
    markSeen();
    getJson<WelcomeInfo>("/api/welcome").then(setInfo, () => undefined);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.goal = colour;
  }, [colour]);

  useLayoutEffect(() => {
    const element = body.current;
    if (!element) return;
    const shift = `${24 * direction.current}px`;
    play(element, [{ opacity: 0, transform: `translateY(${shift})` }, { opacity: 1, transform: "none" }], {
      duration: 300,
      easing: standard,
    });
    element.querySelector<HTMLElement>("input, button.welcome-primary")?.focus({ preventScroll: true });
  }, [step]);

  const go = (next: number) => {
    direction.current = next > step ? 1 : -1;
    setStep(next);
  };
  const leave = () => {
    location.hash = "";
  };

  return (
    <div className="welcome">
      <PlateShell colour={colour}>
        <header className="welcome-top">
          {step > 0 ? (
            <button type="button" className="welcome-back" aria-label="Back" onClick={() => go(step - 1)}>
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="m15 5-7 7 7 7" />
              </svg>
            </button>
          ) : <span className="welcome-back-space" />}
          <ol className="welcome-steps" aria-label={`Step ${step + 1} of ${STEPS.length}`}>
            {STEPS.map((name, index) => (
              <li key={name} className={index < step ? "done" : index === step ? "now" : ""} />
            ))}
          </ol>
          {step < STEPS.length - 1 ? (
            <button type="button" className="welcome-skip" onClick={leave}>Skip for now</button>
          ) : <span />}
        </header>
        <div className="welcome-body" ref={body} key={step}>
          <div className="welcome-label-top">{STEPS[step]}</div>
          <h1 className="welcome-title">{TITLES[step]}</h1>
          {step === 0 && (
            <>
              <p className="welcome-text">
                TFS keeps your training and health data on this computer. Your own AI tool reads it to coach
                you, and nothing in your plan changes until you approve it.
              </p>
              <p className="welcome-note">
                TFS gives no medical advice. See a doctor or physio for advice about your health.
              </p>
              <div className="welcome-actions">
                <button type="button" className="welcome-primary" onClick={() => go(1)}>Get started</button>
              </div>
            </>
          )}
          {step === 1 && <You onNext={() => go(2)} />}
          {step === 2 && <Goal onColour={setColour} onSaved={() => go(3)} />}
          {step === 3 && (
            <>
              <p className="welcome-text">TFS reads your apps on this computer. Your coach sees the same data.</p>
              <Apps info={info} />
              <div className="welcome-actions">
                <button type="button" className="welcome-primary" onClick={() => go(4)}>Next</button>
              </div>
            </>
          )}
          {step === 4 && (
            <>
              <p className="welcome-text">
                {info?.planner
                  ? `${info.planner} can read your goal and data, then suggest your first week. Nothing changes until you tap Save.`
                  : "Copy this message into your AI tool. It asks you a few questions, then builds your first week."}
              </p>
              <Coach info={info} onDone={leave} />
            </>
          )}
        </div>
      </PlateShell>
    </div>
  );
}
