import type { PointerEvent } from "react";
import type { Colour, GoalWords } from "./types";
import { Dumbbell, Flag, Heart, PersonStanding, Scale, Star, Waves, Zap, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";

type Tile = { type: string; colour: Colour; ask: string; icon: LucideIcon };

const tiles: Tile[] = [
  { type: "Race", colour: "orange", ask: "Which race, and when?", icon: Flag },
  { type: "Strength", colour: "purple", ask: "What do you want to lift?", icon: Dumbbell },
  { type: "Hyrox", colour: "orange", ask: "Which event, and when?", icon: Zap },
  { type: "Triathlon", colour: "blue", ask: "Which distance, and when?", icon: Waves },
  { type: "Physique", colour: "purple", ask: "What change do you want to see?", icon: PersonStanding },
  { type: "Weight", colour: "blue", ask: "Where do you want to get to?", icon: Scale },
  { type: "Health", colour: "green", ask: "What would feel better?", icon: Heart },
  { type: "Something else", colour: "green", ask: "What are you training for?", icon: Star },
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

/** Keep the schedule when the person changes the goal. */
export function Goal({ words, onChange, onDone }: {
  words?: GoalWords;
  onChange: (words: GoalWords) => void;
  onDone: () => void;
}) {
  const picked = tiles.find((tile) => tile.type === words?.type);
  return (
    <form onSubmit={(event) => {
      event.preventDefault();
      if (picked && words) onDone();
    }}>
      <div className="grid welcome-tiles" role="group" aria-label="Goal">
        {tiles.map((tile) => (
          <button key={tile.type} type="button" aria-pressed={picked === tile}
            className="welcome-tile" onPointerMove={tilt} onPointerLeave={settle}
            onClick={() => onChange({ type: tile.type, colour: tile.colour, sentence: words?.sentence ?? "" })}>
            <Icon of={tile.icon} size={24} />
            {tile.type}
          </button>
        ))}
      </div>
      <div className="welcome-sentence">
        <label className="welcome-visually-hidden" htmlFor="goal-sentence">Goal and schedule (optional)</label>
        <textarea id="goal-sentence" className="welcome-words" rows={3} maxLength={200}
          value={words?.sentence ?? ""} placeholder={picked ? `${picked.ask} What days work for you? (Optional)` : "Add a target or schedule (optional)"}
          onChange={(event) => onChange({
            type: words?.type ?? "", colour: words?.colour ?? "orange", sentence: event.target.value,
          })} />
      </div>
      <div className="welcome-actions">
        <button className="button primary large" disabled={!picked}>Continue</button>
      </div>
    </form>
  );
}
