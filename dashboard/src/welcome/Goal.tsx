import { useRef } from "react";
import { Shuffle } from "lucide-react";
import { Icon } from "../ui/Icon";
import type { GoalWords } from "./types";

export const examples = [
  { colour: "orange", text: "My first 10K in June. Short runs before work and a longer one on Sunday." },
  { colour: "purple", text: "Squat 100 kg by winter. I have 40 minutes after work and no gym on Fridays." },
  { colour: "orange", text: "My first Hyrox in March. I lift twice a week and run on Sundays." },
  { colour: "blue", text: "A sprint triathlon next summer. Pool access on Tuesdays and Thursdays." },
  { colour: "purple", text: "Get stronger by spring. I train at home with dumbbells." },
  { colour: "blue", text: "Reach 75 kg by May. I walk to work and have weekends free." },
  { colour: "green", text: "Walk more and sleep better. I work rotating shifts." },
  { colour: "green", text: "Hike the Tongariro Crossing. Weekends are best for longer walks." },
] as const;

export function Goal({ words, onChange, onDone }: {
  words?: GoalWords;
  onChange: (words: GoalWords) => void;
  onDone: () => void;
}) {
  const input = useRef<HTMLTextAreaElement>(null);
  const index = words?.example ?? 0;
  const sentence = words?.sentence ?? "";
  const ready = !!sentence.trim();
  return (
    <form className="welcome-sentence" onSubmit={(event) => {
      event.preventDefault();
      if (ready) onDone();
    }}>
      <label className="welcome-text" htmlFor="goal-sentence">Tell us your goal and what fits into your week.</label>
      <textarea id="goal-sentence" ref={input} className="welcome-words" rows={4} maxLength={200}
        value={sentence} placeholder={examples[index].text}
        onChange={(event) => onChange({ sentence: event.target.value, example: index })} />
      <div className="welcome-actions">
        {ready ? (
          <button className="button primary large">Continue</button>
        ) : (
          <>
            <button type="button" className="button large" onClick={(event) => {
              event.preventDefault();
              onChange({ sentence: examples[index].text, example: index });
              input.current?.focus();
            }}>Use example</button>
            <button type="button" className="button text" onClick={() =>
              onChange({ sentence: "", example: (index + 1) % examples.length })}>
              <Icon of={Shuffle} size={20} /> Another example
            </button>
          </>
        )}
      </div>
    </form>
  );
}
