import { MeshGradient } from "@paper-design/shaders-react";
import { Sparkles, X } from "lucide-react";
import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import type { components } from "../../api";
import { colours, visit } from "../../cards/Plate";
import { getJson, Unreachable } from "../../http";
import { LoadError, useBack } from "../../ui/Reach";
import { Icon } from "../../ui/Icon";
import { Spinner } from "../../ui/Spinner";
import { slides, type Recap, type Slide } from "./facts";
import { saveCard } from "./saveCard";
import "./recap2026.css";

// The 2026 recap lives in this folder. To retire it, delete the folder, its route and its sidebar link.
export const RECAP_HASH = "#recap-2026";
const HOLD_MS = 7000;
const DAY_LETTERS = "MTWTFSS";
const MONTH_LETTERS = "JFMAMJJASOND";

type Plate = components["schemas"]["Overview"]["plate"];

/** Goals are stored as typed. The plate shows them in title case, so the recap does too. */
const titled = (text: string) => text.replace(/(^|\s)(\p{Ll})/gu, (_, space, letter) => space + letter.toUpperCase());

/** The sidebar link, just above Settings. */
export function RecapLink() {
  return (
    <a href={RECAP_HASH}>
      <Icon of={Sparkles} size={20} />
      2026 Recap
    </a>
  );
}

/** Count up to a number when the slide opens. */
function Count({ to, digits = 0, plain }: { to: number; digits?: number; plain?: boolean }) {
  const [value, setValue] = useState(matchMedia("(prefers-reduced-motion: reduce)").matches ? to : 0);
  useEffect(() => {
    let frame = 0;
    const start = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / 1400);
      setValue(to * (1 - (1 - t) ** 4));
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [to]);
  return <>{plain ? Math.round(value) : value.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits })}</>;
}

/** A line that rises out of a mask, after `at` ms. */
function Rise({ at, className, children }: { at: number; className: string; children: ReactNode }) {
  return <div className="recap26-mask"><div className={className} style={{ "--at": `${at}ms` } as CSSProperties}>{children}</div></div>;
}

function Hero({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <div className="recap26-label">{label}</div>
      <Rise at={100} className="recap26-hero">{children}</Rise>
    </>
  );
}

const beat = (i: number) => ({ "--i": i } as CSSProperties);

function Elephant() {
  return (
    <svg viewBox="0 0 32 24" aria-hidden="true">
      <ellipse cx="18" cy="11" rx="11" ry="7.5" />
      <circle cx="8" cy="9" r="6" />
      <path d="M3.2 10C1.4 14 1.6 19 4.6 21.6l1.8-1.2C4.6 18.2 4.6 15 6.4 12.4Z" />
      <rect x="10.5" y="14" width="4" height="9" rx="1.6" />
      <rect x="16" y="14" width="4" height="9" rx="1.6" />
      <rect x="21.5" y="14" width="4" height="9" rx="1.6" />
    </svg>
  );
}

function Body({ slide, plate }: { slide: Slide; plate: Plate }) {
  switch (slide.kind) {
    case "open": {
      const through = new Date(slide.through + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
      return (
        <>
          <div className="recap26-label">{plate?.data ? titled(plate.data.goal) : "Training For Something"}</div>
          <div className="recap26-middle">
            <Rise at={150} className="recap26-hero recap26-year"><Count to={2026} plain /></Rise>
            <Rise at={500} className="recap26-say">{slide.workouts.toLocaleString("en-GB")} workouts.</Rise>
            <Rise at={650} className="recap26-say recap26-tight">Here is what they added up to.</Rise>
          </div>
          <Rise at={1000} className="recap26-quiet">1 Jan to {through}. Tap to start.</Rise>
        </>
      );
    }
    case "time":
      return (
        <>
          <Hero label="Time training"><Count to={slide.hours} /><span className="recap26-unit">hours</span></Hero>
          <Rise at={500} className="recap26-say">That's {slide.weeks} full-time work weeks.</Rise>
          <Rise at={700} className="recap26-quiet">40 hours each. You just didn't get paid.</Rise>
          <div className="recap26-art recap26-weeks">
            {slide.lines.map((hours, i) => (
              <div key={i}>
                <span>Week {i + 1}</span>
                <span className="recap26-track"><b style={{ ...beat(i), "--w": hours / 40 } as CSSProperties} /></span>
                <span>{hours} h</span>
              </div>
            ))}
          </div>
        </>
      );
    case "day": {
      const most = Math.max(...slide.counts, 1);
      return (
        <>
          <Hero label="Favourite day"><span className="recap26-word">{slide.top}</span></Hero>
          <Rise at={500} className="recap26-say">{slide.topCount} of your workouts.</Rise>
          <Rise at={700} className="recap26-quiet">{slide.least} got {slide.leastCount || "none"}. {slide.least} knows what it did.</Rise>
          <div className="recap26-art recap26-days">
            {slide.counts.map((count, i) => (
              <div key={i} className={count === most ? "top" : undefined}>
                <b style={{ ...beat(i), height: `${(count / most) * 100}%` }} />
                {DAY_LETTERS[i]}
              </div>
            ))}
          </div>
        </>
      );
    }
    case "run":
      return (
        <>
          <Hero label="Distance run"><Count to={slide.km} /><span className="recap26-unit">km</span></Hero>
          <Rise at={500} className="recap26-say">That's {slide.count} {slide.unit}, back to back.</Rise>
          {slide.longest != null && <Rise at={700} className="recap26-quiet">Longest run: {slide.longest.toFixed(1)} km.</Rise>}
          <div className="recap26-art recap26-pop recap26-medals">
            {Array.from({ length: Math.min(slide.count, 35) }, (_, i) => <i key={i} style={beat(i)}>{i + 1}</i>)}
          </div>
        </>
      );
    case "climb":
      return (
        <>
          <Hero label="Height climbed"><Count to={slide.metres} /><span className="recap26-unit">m</span></Hero>
          <Rise at={500} className="recap26-say">That's {slide.tower}, {slide.times} {slide.times === 1 ? "time" : "times"}.</Rise>
          <Rise at={700} className="recap26-quiet">{slide.everest}</Rise>
          <div className="recap26-art recap26-towers">
            <span>{slide.height} m each</span>
            {Array.from({ length: Math.min(slide.times, 10) }, (_, i) => (
              <svg key={i} viewBox="0 0 20 100" preserveAspectRatio="none" style={beat(i)} aria-hidden="true">
                <path d="M0 100 3 64h2l1-26h2l1.4-32L10 0l.6 6L12 38h2l1 26h2l3 36Z" />
              </svg>
            ))}
          </div>
        </>
      );
    case "lift":
      return (
        <>
          <Hero label="Weight lifted"><Count to={slide.tonnes} /><span className="recap26-unit">tonnes</span></Hero>
          <Rise at={500} className="recap26-say">That's {slide.elephants} {slide.elephants === 1 ? "elephant" : "elephants"}.</Rise>
          <Rise at={700} className="recap26-quiet">Across {slide.sets.toLocaleString("en-GB")} sets.</Rise>
          <div className="recap26-art recap26-pop recap26-herd">
            {Array.from({ length: Math.min(slide.elephants, 100) }, (_, i) => <span key={i} style={beat(i)}><Elephant /></span>)}
          </div>
        </>
      );
    case "heart": {
      const million = slide.beats >= 1e6;
      const calmer = slide.resting && slide.resting.end < slide.resting.start;
      return (
        <>
          <Hero label="Heartbeats while training">
            <Count to={million ? slide.beats / 1e6 : slide.beats / 1000} digits={million ? 2 : 0} />
            <span className="recap26-unit">{million ? "million" : "thousand"}</span>
          </Hero>
          <Rise at={500} className="recap26-say">{calmer ? "And your heart got calmer." : "Every one of them counted."}</Rise>
          {(slide.resting || slide.vo2) && (
            <div className="recap26-pairs">
              {slide.resting && <Rise at={800} className="recap26-pair"><b>{Math.round(slide.resting.start)} → {Math.round(slide.resting.end)}</b><span>Resting heart rate since {slide.resting.since}, bpm</span></Rise>}
              {slide.vo2 && <Rise at={900} className="recap26-pair"><b>{slide.vo2.start.toFixed(1)} → {slide.vo2.end.toFixed(1)}</b><span>VO2 max since {slide.vo2.since}</span></Rise>}
            </div>
          )}
          <svg className="recap26-heart" viewBox="0 0 32 29" aria-hidden="true">
            <path d="M23.6 0c-3.4 0-6.3 2.7-7.6 5.6C14.7 2.7 11.8 0 8.4 0 3.8 0 0 3.8 0 8.4c0 9.4 9.5 11.9 16 21.2 6.1-9.3 16-12.1 16-21.2C32 3.8 28.2 0 23.6 0Z" />
          </svg>
        </>
      );
    }
    case "loyal": {
      const most = Math.max(...slide.months, 1);
      return (
        <>
          <div className="recap26-label">Most loyal exercise</div>
          <Rise at={150} className="recap26-say recap26-first">Some people have a best friend.</Rise>
          <Rise at={300} className="recap26-say recap26-tight">You have {slide.name}.</Rise>
          <div className="recap26-flip"><div>
            <div className="recap26-face recap26-front">
              <div className="recap26-label">#1 of 2026</div>
              <div className="recap26-name">{slide.name}</div>
              <div className="recap26-months">
                {slide.months.map((n, i) => <div key={i}><b style={{ ...beat(i), height: `${(n / most) * 100}%` }} />{MONTH_LETTERS[i]}</div>)}
              </div>
              <div className="recap26-hero">{slide.sessions}<span className="recap26-unit">sessions, every month since {slide.since}</span></div>
            </div>
            <div className="recap26-face recap26-face-back" />
          </div></div>
          {slide.runnerUp && <Rise at={2200} className="recap26-quiet">Runner up: {slide.runnerUp}</Rise>}
        </>
      );
    }
    case "share":
      return <Share stats={slide.stats} plate={plate} />;
  }
}

function Share({ stats, plate }: { stats: Extract<Slide, { kind: "share" }>["stats"]; plate: Plate }) {
  const [copied, setCopied] = useState(false);
  const goal = plate?.data ? `${titled(plate.data.goal)} · ${plate.data.days_to_go} days` : null;
  const text = ["My 2026 in Training For Something", ...stats.map((s) => `${s.value} ${s.label}`), ...(goal ? [`Next: ${goal}`] : [])].join("\n");
  return (
    <>
      <div className="recap26-label">Your 2026</div>
      <Rise at={150} className="recap26-share">
        <div className="recap26-label">Training For Something</div>
        <dl>
          {stats.map((s) => <div key={s.label}><dt>{s.label}</dt><dd>{s.value}</dd></div>)}
        </dl>
        {goal && <div className="recap26-goal">Next: {goal}</div>}
      </Rise>
      <div className="recap26-buttons">
        <button type="button" className="button primary" onClick={() => saveCard(stats, goal, plate?.colour ?? "purple")}>Save image</button>
        <button type="button" className="button" onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true))}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
    </>
  );
}

/** The one line shown when there are no slides. */
const Words = ({ children }: { children: string }) => (
  <div className="recap26-slide" role="alert"><div className="recap26-middle"><div className="recap26-say">{children}</div></div></div>
);

/** The 2026 recap: full screen story slides on the goal plate's shader, with the plate's line as progress. */
export function Recap2026() {
  const [deck, setDeck] = useState<Slide[]>();
  const [plate, setPlate] = useState<Plate>(null);
  const [failed, setFailed] = useState<Error>();
  const back = useBack();
  const [at, setAt] = useState(0);

  useEffect(() => {
    const abort = new AbortController();
    Promise.all([
      getJson<Recap>("/api/training/recap?year=2026", { signal: abort.signal }),
      getJson<components["schemas"]["Overview"]>("/api/overview", { signal: abort.signal }).catch(() => null),
    ]).then(
      ([recap, overview]) => { setDeck(slides(recap)); setPlate(overview?.plate ?? null); setFailed(undefined); },
      (reason: Error) => { if (!abort.signal.aborted) setFailed(reason); },
    );
    return () => abort.abort();
  }, [back]);

  const last = (deck?.length ?? 1) - 1;
  const go = (step: number) => setAt((i) => Math.min(last, Math.max(0, i + step)));
  const close = () => { location.hash = "#today"; };

  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key === "ArrowRight" || event.key === " ") { event.preventDefault(); go(1); }
      if (event.key === "ArrowLeft") go(-1);
      if (event.key === "Escape") { event.preventDefault(); close(); }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [last]);

  useEffect(() => {
    if (!deck || at >= last) return;
    const timer = setTimeout(() => go(1), HOLD_MS);
    return () => clearTimeout(timer);
  }, [deck, at, last]);

  const [deep, goal, neighbour] = colours[plate?.colour ?? "purple"];
  const progress = last ? (at / last) * 100 : 0;
  const slide = deck?.[at];

  return (
    <div className="recap26">
      <section className="recap26-stage" style={{ "--deep": deep } as CSSProperties} aria-roledescription="story" aria-label="Your 2026 recap">
        <MeshGradient className="recap26-field" colors={[deep, goal, deep, neighbour]} {...visit} fit="cover"
          grainMixer={0.6} grainOverlay={0.5} speed={matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 0.25} />
        <div className="recap26-shade" />
        {failed instanceof Unreachable && !deck ? <LoadError error={failed} data={false} />
          : failed && !deck ? <Words>Recap unavailable</Words>
          : deck && !slide ? <Words>No workouts in 2026 yet</Words>
          : !slide ? <div className="recap26-slide recap26-wait"><Spinner /></div>
          : <div key={at} className="recap26-slide" aria-live="polite"><Body slide={slide} plate={plate} /></div>}
        {slide && slide.kind !== "share" && (
          <>
            <button type="button" className="recap26-tap back" aria-label="Previous" onClick={() => go(-1)} />
            <button type="button" className="recap26-tap next" aria-label="Next" onClick={() => go(1)} />
          </>
        )}
        <button type="button" className="round-button recap26-close" aria-label="Close" onClick={close}><Icon of={X} size={20} /></button>
        {deck && slide && slide.kind !== "share" && (
          <div className="recap26-road">
            <div className="recap26-road-labels"><span>2026</span><span>{at + 1} of {deck.length}</span></div>
            <div className="recap26-line">
              <span className="recap26-line-fill" style={{ width: `${progress}%` }} />
              <span className="recap26-dot" style={{ left: `${progress}%` }} />
              <span className="recap26-end" />
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

