import { useRef, useState, type PointerEvent, type ReactNode } from "react";
import type { Colour, GoalWords } from "./types";

type Tile = { type: string; colour: Colour; ask: string; example: string; icon: ReactNode };

const line = { fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round", strokeLinejoin: "round" } as const;

export const tiles: Tile[] = [
  { type: "Race", colour: "orange", ask: "Which race, and when?", example: "Auckland Marathon in June",
    icon: <path {...line} d="M5 20v-5m0 0a7 7 0 0 1 5-2c3 0 4 2 6 2a5 5 0 0 0 3-1V5a5 5 0 0 1-3 1c-2 0-3-2-6-2a7 7 0 0 0-5 2v9Z" /> },
  { type: "Strength", colour: "purple", ask: "What do you want to lift?", example: "Squat 100 kg by winter",
    icon: <path {...line} d="M3 9v6M6 7v10M18 7v10M21 9v6M6 12h12" /> },
  { type: "Hyrox", colour: "orange", ask: "Which event, and when?", example: "My first Hyrox in March",
    icon: <path {...line} d="M13 3 4 14h8l-1 7 9-11h-8l1-7Z" /> },
  { type: "Triathlon", colour: "blue", ask: "Which distance, and when?", example: "A sprint triathlon next summer",
    icon: <path {...line} d="M3 16c1.5-1.3 3-1.3 4.5 0s3 1.3 4.5 0 3-1.3 4.5 0 3 1.3 4.5 0M3 11c1.5-1.3 3-1.3 4.5 0s3 1.3 4.5 0 3-1.3 4.5 0 3 1.3 4.5 0" /> },
  { type: "Physique", colour: "purple", ask: "What change do you want to see?", example: "Leaner and stronger by spring",
    icon: <><path {...line} d="M12 11.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z" /><path {...line} d="M4.5 21v-4l3-3 4.5 1.5 4.5-1.5 3 3v4" /></> },
  { type: "Weight", colour: "blue", ask: "Where do you want to get to?", example: "Reach 75 kg by the end of May",
    icon: <><rect {...line} x="4" y="4" width="16" height="16" rx="4" /><path {...line} d="M8 10.5a5 5 0 0 1 8 0M12 10.5l1.5-2" /></> },
  { type: "Health", colour: "green", ask: "What would feel better?", example: "Sleep well and walk every day",
    icon: <path {...line} d="m12 8-1.3-1.2a4.5 4.5 0 0 0-6.4 0 4.5 4.5 0 0 0 0 6.4L12 21l7.7-7.8a4.5 4.5 0 0 0 0-6.4 4.5 4.5 0 0 0-6.4 0L12 8Z" /> },
  { type: "Something else", colour: "green", ask: "What are you training for?", example: "Hiking the Tongariro Crossing",
    icon: <path {...line} d="M12 2.5 14.6 8.9 21.5 9.4 16.3 13.9 17.9 20.6 12 17 6.1 20.6 7.7 13.9 2.5 9.4 9.4 8.9Z" /> },
];

const TILT_DEG = 7;
const fine = () => matchMedia("(pointer: fine) and (prefers-reduced-motion: no-preference)").matches;

/** Lean the tile towards the pointer, as a card held in the hand. */
function tilt(event: PointerEvent<HTMLButtonElement>) {
  if (!fine()) return;
  const box = event.currentTarget.getBoundingClientRect();
  const x = (event.clientX - box.left) / box.width - 0.5;
  const y = (event.clientY - box.top) / box.height - 0.5;
  event.currentTarget.style.setProperty("--tilt-x", `${-y * TILT_DEG * 2}deg`);
  event.currentTarget.style.setProperty("--tilt-y", `${x * TILT_DEG * 2}deg`);
}

function settle(event: PointerEvent<HTMLButtonElement>) {
  event.currentTarget.style.removeProperty("--tilt-x");
  event.currentTarget.style.removeProperty("--tilt-y");
}

/** Goal tiles. A tap recolours the plate and moves on to one sentence in the person's own words. */
export function GoalTiles({ picked, onPick }: { picked?: string; onPick: (tile: Tile) => void }) {
  return (
    <div className="welcome-tiles" role="radiogroup" aria-label="Goal type">
      {tiles.map((tile) => (
        <button key={tile.type} type="button" role="radio" aria-checked={picked === tile.type}
          className="welcome-tile" onPointerMove={tilt} onPointerLeave={settle} onClick={() => onPick(tile)}>
          <svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true">{tile.icon}</svg>
          {tile.type}
        </button>
      ))}
    </div>
  );
}

/** One optional sentence about the goal. The AI looks up dates and targets from it. */
export function GoalSentence({ type, onDone }: { type: string; onDone: (words: GoalWords) => void }) {
  const tile = tiles.find((option) => option.type === type)!;
  const [sentence, setSentence] = useState("");
  const field = useRef<HTMLTextAreaElement>(null);
  return (
    <form className="welcome-sentence" onSubmit={(event) => {
      event.preventDefault();
      onDone({ type, sentence: sentence.trim(), colour: tile.colour });
    }}>
      <label className="welcome-visually-hidden" htmlFor="goal-sentence">{tile.ask}</label>
      <textarea id="goal-sentence" ref={field} className="welcome-words" rows={2} maxLength={200}
        value={sentence} placeholder={tile.example} onChange={(event) => setSentence(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }
        }} />
      <p className="welcome-caption">Your AI looks up the date and what it takes. Leave it empty to decide later.</p>
      <div className="welcome-actions">
        <button className="welcome-primary">Continue</button>
      </div>
    </form>
  );
}
