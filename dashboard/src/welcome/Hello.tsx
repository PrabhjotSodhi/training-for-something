import { useEffect, useRef } from "react";
import { ease, play } from "../ui/motion";

// The reel spells the product name: training for each goal, landing on "something".
const WORDS = ["a race", "strength", "Hyrox", "a triathlon", "your health", "something"];
const HOLD_MS = 260;
const MOVE_MS = 460;

/** The first screen: "Training for" with a reel of goals that settles on "something", then Start. */
export function Hello({ onStart }: { onStart: () => void }) {
  const reel = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const list = reel.current;
    if (!list) return;
    const step = 100 / WORDS.length;
    const total = (WORDS.length - 1) * (HOLD_MS + MOVE_MS) + HOLD_MS;
    const frames: Keyframe[] = [];
    WORDS.forEach((_, index) => {
      const shown = `translateY(${-index * step}%)`;
      const start = index * (HOLD_MS + MOVE_MS);
      frames.push({ transform: shown, offset: start / total, easing: "linear" });
      if (index < WORDS.length - 1) frames.push({ transform: shown, offset: (start + HOLD_MS) / total, easing: ease.elastic });
    });
    frames.push({ transform: `translateY(${-(WORDS.length - 1) * step}%)`, offset: 1 });
    void play(list, frames, { duration: total, delay: 240 });
  }, []);

  return (
    <div className="welcome-intro">
      <h1 className="welcome-hello">
        <span className="welcome-mask"><span>Training for</span></span>
        <span className="welcome-reel" aria-hidden="true">
          <span ref={reel} className="welcome-reel-list" style={{ transform: `translateY(${-(WORDS.length - 1) * (100 / WORDS.length)}%)` }}>
            {WORDS.map((word) => <span key={word}>{word}</span>)}
          </span>
        </span>
        <span className="welcome-visually-hidden">something</span>
      </h1>
      <p className="welcome-text welcome-rise">Build your first week around your life.</p>
      <div className="welcome-actions welcome-rise">
        <button type="button" className="button primary large welcome-start" onClick={onStart} aria-label="Start">
          <span aria-hidden="true">{"Start".split("").map((letter, i) => (
            <span key={i} style={{ transitionDelay: `${i * 18}ms` }}>{letter}</span>
          ))}</span>
        </button>
      </div>
    </div>
  );
}
