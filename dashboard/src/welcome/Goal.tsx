import type { PointerEvent } from "react";
import type { Colour, GoalWords } from "./types";
import { Dumbbell, Flag, Heart, PersonStanding, Scale, Star, Waves, Zap, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";

type Tile = { type: string; colour: Colour; ask: string; example: string; icon: LucideIcon };

export const tiles: Tile[] = [
  { type: "Race", colour: "orange", ask: "Which race, and when?", example: "Auckland Marathon in June",
    icon: Flag },
  { type: "Strength", colour: "purple", ask: "What do you want to lift?", example: "Squat 100 kg by winter",
    icon: Dumbbell },
  { type: "Hyrox", colour: "orange", ask: "Which event, and when?", example: "My first Hyrox in March",
    icon: Zap },
  { type: "Triathlon", colour: "blue", ask: "Which distance, and when?", example: "A sprint triathlon next summer",
    icon: Waves },
  { type: "Physique", colour: "purple", ask: "What change do you want to see?", example: "Leaner and stronger by spring",
    icon: PersonStanding },
  { type: "Weight", colour: "blue", ask: "Where do you want to get to?", example: "Reach 75 kg by the end of May",
    icon: Scale },
  { type: "Health", colour: "green", ask: "What would feel better?", example: "Sleep well and walk every day",
    icon: Heart },
  { type: "Something else", colour: "green", ask: "What are you training for?", example: "Hiking the Tongariro Crossing",
    icon: Star },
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
    <div className="grid welcome-tiles" role="radiogroup" aria-label="Goal type">
      {tiles.map((tile) => (
        <button key={tile.type} type="button" role="radio" aria-checked={picked === tile.type}
          className="welcome-tile" onPointerMove={tilt} onPointerLeave={settle} onClick={() => onPick(tile)}>
          <Icon of={tile.icon} size={24} />
          {tile.type}
        </button>
      ))}
    </div>
  );
}

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** Keep the draft in weekday order so picking the same days reuses the plan. */
export function GoalSentence({ tile, words, onChange, onDone }: {
  tile: Tile;
  words: GoalWords;
  onChange: (words: GoalWords) => void;
  onDone: () => void;
}) {
  const toggle = (day: string) => {
    const days = DAYS.filter((name) => name === day ? !words.days.includes(day) : words.days.includes(name));
    onChange({ ...words, days });
  };
  return (
    <form className="welcome-sentence" onSubmit={(event) => {
      event.preventDefault();
      onDone();
    }}>
      <label className="welcome-visually-hidden" htmlFor="goal-sentence">{tile.ask}</label>
      <textarea id="goal-sentence" className="welcome-words" rows={2} maxLength={200}
        value={words.sentence} placeholder={tile.example} onChange={(event) => onChange({ ...words, sentence: event.target.value })}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }
        }} />
      <div className="welcome-days" role="group" aria-label="Preferred training days">
        <p className="welcome-caption">Preferred training days · Optional</p>
        {DAYS.map((day) => (
          <button key={day} type="button" className={words.days.includes(day) ? "button primary" : "button"}
            aria-pressed={words.days.includes(day)}
            aria-label={day} onClick={() => toggle(day)}>
            {day.slice(0, 3)}
          </button>
        ))}
      </div>
      <div className="welcome-actions">
        <button className="button primary large">Continue</button>
      </div>
    </form>
  );
}
