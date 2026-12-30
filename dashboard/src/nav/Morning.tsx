import { useCallback, useEffect, useState, type ReactNode } from "react";
import type { components } from "../api";
import { PlateShell, useGoal } from "../cards/Plate";
import { getJson } from "../http";
import type { Suggestion } from "../suggestions/types";
import { Icon } from "../ui/Icon";
import { dayLabel } from "../ui/MonthGrid";
import { Sheet } from "../ui/Sheet";
import { Spinner } from "../ui/Spinner";
import { Sparkles } from "lucide-react";
import { Row, useDecision, type Answers } from "./Coach";
import "./morning.css";

type Schemas = components["schemas"];
type Check = Omit<Schemas["MorningCheck"], "suggestion"> & { suggestion?: Suggestion | null };

const names = {
  sleep_asleep: "Sleep", hrv_sdnn: "HRV", resting_hr: "Resting heart rate",
  respiratory_rate: "Breathing rate", blood_oxygen: "Blood oxygen", wrist_temperature: "Wrist temperature",
};
// These move by less than one, so they keep a decimal.
const rounded = (metric: string, value: number) =>
  metric === "respiratory_rate" || metric === "wrist_temperature" ? value.toFixed(1) : String(Math.round(value));

/** Opened by a tap on the morning message, so nothing else should cover the sheet. */
export const fromMessage = new URLSearchParams(location.search).has("morning");

/** Today's check, and whether its sheet is open. A tap on the morning message opens it, through the address or sw.js. */
export function useMorning(onNews: () => void) {
  const [check, setCheck] = useState<Check | null>(null);
  const [open, setOpen] = useState(fromMessage);
  const read = useCallback(() => {
    getJson<Check | null>("/api/morning").then(setCheck, () => undefined);
  }, []);
  useEffect(() => {
    if (fromMessage) history.replaceState(history.state, "", location.pathname + location.hash);
    read();
    const fresh = () => {
      read();
      onNews();
    };
    // The check can land while the app sits in the background.
    const back = () => document.visibilityState === "visible" && fresh();
    const tapped = ({ data }: MessageEvent) => {
      if (typeof data === "string" && data.startsWith("#")) location.hash = data;
      if (data !== "morning") return;
      fresh();
      setOpen(true);
    };
    document.addEventListener("visibilitychange", back);
    navigator.serviceWorker?.addEventListener("message", tapped);
    return () => {
      document.removeEventListener("visibilitychange", back);
      navigator.serviceWorker?.removeEventListener("message", tapped);
    };
  }, [read, onNews]);
  return {
    check,
    open,
    read,
    show: () => setOpen(true),
    close: () => setOpen(false),
    isFor: (suggestion?: Suggestion) => !!suggestion && suggestion.id === check?.suggestion?.id,
  };
}

const unit = (text: string) => <span className="plate-unit">{text}</span>;
const asleep = (hours: number): [number, number] => [Math.floor(Math.round(hours * 60) / 60), Math.round(hours * 60) % 60];
const time = (hours: number) => {
  const [h, m] = asleep(hours);
  return <>{h}{unit("h")} {m}{unit("min")}</>;
};
const shortTime = (hours: number) => `${asleep(hours)[0]} h ${asleep(hours)[1]}`;

type Hero = { label: string; value: ReactNode; done?: number; mark?: number | null; note?: string };

/** The number that matters most this morning, with the mark it is measured against. */
function heroOf({ fired: [first], night, session, load, missed }: Check): Hero {
  if (first === "missed") return { label: `Missed ${dayLabel(missed[0].date)}`, value: missed[0].label };
  if (first === "hard_session" && session) {
    for (const [done, mark, of] of [
      [session.minutes, session.planned_minutes, "min"],
      [session.km, session.planned_km, "km"],
      [session.avg_hr, session.planned_hr, "bpm"],
    ] as const) {
      const show = (value: number) => +value.toFixed(of === "km" ? 1 : 0);
      if (done && mark) return { label: session.label, value: <>{show(done)}{unit(of)}</>, done, mark, note: `Planned ${show(mark)}` };
    }
  }
  const sleep = night.find((reading) => reading.metric === "sleep_asleep");
  if (first === "load" || (!sleep && load.length)) {
    const top = load.reduce((most, part) => (part.percent > most.percent ? part : most));
    return { label: `${top.name} load, last 7 days`, value: <>{top.percent > 0 && "+"}{top.percent}{unit("%")}</>, done: 100 + top.percent, mark: 100, note: "Usual" };
  }
  if (!sleep) return { label: "Sleep", value: "–" };
  return { label: "Sleep", value: time(sleep.value), done: sleep.value, mark: sleep.usual, note: sleep.usual ? `Usual ${shortTime(sleep.usual)}` : undefined };
}

/** The coach's morning check: what stood out on the plate, the coach's note, then what would change. */
export function Morning({ check, open, onClose, ...answers }: { check: Check; open: boolean; onClose: () => void } & Answers) {
  const { state, error, left, save, drop } = useDecision(check.suggestion, onClose, answers);
  const hero = heroOf(check);
  const note = check.note ?? check.problem;
  const colour = useGoal();
  // Room to the right of whichever is longer, so the mark's label fits.
  const at = (value: number) => `${(value / (Math.max(hero.done ?? 0, hero.mark ?? 0) * 1.25)) * 100}%`;
  return (
    <Sheet open={open} title="Morning check" cover onClose={onClose}>
      <PlateShell colour={colour}>
        <div className="morning-day">{dayLabel(check.date)}</div>
        <div className="plate-label">{hero.label}</div>
        <div className={hero.done ? "plate-hero" : "morning-title"}>{hero.value}</div>
        {hero.done && hero.mark && (
          <div className="plate-scale">
            <span className="plate-fill" style={{ left: 0, width: at(hero.done) }} />
            <span className="plate-target" style={{ left: at(hero.mark) }} />
            <span className="plate-target-label" style={{ left: at(hero.mark) }}>{hero.note}</span>
          </div>
        )}
        <dl className="morning-readings">
          {check.night.filter((reading) => names[reading.metric] !== hero.label).map(({ metric, value, unit: of, usual }) => (
            <div key={metric}>
              <dt>{names[metric]}</dt>
              <dd>{metric === "sleep_asleep" ? shortTime(value) : <>{rounded(metric, value)}<span> {of}</span></>}</dd>
              {usual != null && <dd className="morning-usual">Usual {metric === "sleep_asleep" ? shortTime(usual) : rounded(metric, usual)}</dd>}
            </div>
          ))}
        </dl>
      </PlateShell>
      {note && (
        <div className="card morning-note">
          <h3 className="card-title"><Icon of={Sparkles} size={20} />Coach note</h3>
          <p>{note}</p>
        </div>
      )}
      {left.length > 0 && (
        <ul className="coach-rows">
          {left.map(({ change, index }) => <Row key={index} change={change} startOpen={left.length === 1} onDrop={() => drop(index)} />)}
        </ul>
      )}
      {error && <p className={state === "stale" ? "suggestion-stale" : "suggestion-error"} role="alert">{error}</p>}
      <div className="food-actions morning-actions">
        {check.suggestion && state !== "stale" ? (
          <>
            <button type="button" className="button primary" disabled={state === "saving"} aria-busy={state === "saving"} onClick={save}>
              {state === "saving" && <Spinner />}
              {state === "saving" ? "Saving…" : "Change the plan"}
            </button>
            <button type="button" className="button" disabled={state === "saving"} onClick={() => { onClose(); answers.onDropAll(); }}>Keep the plan</button>
          </>
        ) : (
          <button type="button" className="button primary" onClick={onClose}>Done</button>
        )}
      </div>
    </Sheet>
  );
}
