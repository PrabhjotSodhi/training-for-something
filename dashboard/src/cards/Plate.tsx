import { MeshGradient } from "@paper-design/shaders-react";
import { useEffect, useState } from "react";
import type { components } from "../api";
import { dayLabel } from "../ui/MonthGrid";
import { useRowHover } from "./BarRows";
import "./plate.css";

export type PlateProps = NonNullable<components["schemas"]["Overview"]["plate"]>;

export const colours = {
  orange: ["#5A1E00", "#FF8A00", "#C2453A"],
  blue: ["#071F4A", "#0A7BFF", "#1E8FA0"],
  green: ["#0B3324", "#2FBF5A", "#2A8A80"],
  purple: ["#24093E", "#B04FE0", "#5257D6"],
};

const labels: Record<string, string> = {
  readiness: "Readiness",
  sleep_asleep: "Sleep",
  resting_hr: "Resting heart rate",
  hrv_sdnn: "HRV",
  load_cardio: "Cardio load",
  load_strength: "Strength load",
  load_effort: "Effort load",
};

const stillSetting = "(prefers-reduced-motion: reduce)";

const roll = (min: number, max: number) => min + Math.random() * (max - min);
type Colour = keyof typeof colours;
const goal = () => (document.documentElement.dataset.goal ?? "orange") as Colour;

/** The plate colour can arrive after the first draw. */
export function useGoal() {
  const [colour, setColour] = useState(goal);
  useEffect(() => {
    const watch = new MutationObserver(() => setColour(goal()));
    watch.observe(document.documentElement, { attributeFilter: ["data-goal"] });
    return () => watch.disconnect();
  }, []);
  return colour;
}

/** A new look each time the dashboard opens: where the colours start, the angle and how much they swirl. */
export const visit = {
  // Frames are milliseconds. Phones run the shader at half precision, so a start past 10 s makes the motion step.
  frame: roll(0, 1e4),
  rotation: roll(0, 360),
  offsetX: roll(-0.3, 0.3),
  offsetY: roll(-0.3, 0.3),
  distortion: roll(0.5, 0.85),
  swirl: roll(0.1, 0.45),
};

export function PlateShell({ colour, children, maxPixelCount }: {
  colour: PlateProps["colour"];
  children: React.ReactNode;
  maxPixelCount?: number;
}) {
  const [deep, goal, neighbour] = colours[colour];
  return (
    <section className="plate" style={{ "--deep": deep } as React.CSSProperties}>
      <MeshGradient
        className="plate-field"
        colors={[deep, goal, deep, neighbour]}
        {...visit}
        maxPixelCount={maxPixelCount}
        grainMixer={0.6}
        grainOverlay={0.5}
        speed={window.matchMedia(stillSetting).matches ? 0 : 0.25}
      />
      <div className="plate-shade" />
      <div className="plate-body">{children}</div>
    </section>
  );
}

export function Plate({ plate }: { plate: PlateProps }) {
  const data = plate.data;
  if (!data) return null;
  const forecast = data.forecast;
  const progress = data.week && data.weeks ? (data.week / data.weeks) * 100 : 0;
  const date = dayLabel(data.date, true);

  return (
    <PlateShell colour={plate.colour}>
      <div className="plate-forecast">
        <div className="plate-label">{forecast ? forecast.label : "Countdown"}</div>
        {forecast ? (
          <>
            <div className="plate-hero">
              {forecast.low}
              <span> to </span>
              {forecast.high}
              {forecast.unit && <span className="plate-unit">{forecast.unit}</span>}
            </div>
            <div className="plate-scale">
              <span
                className="plate-fill"
                style={{ left: `${forecast.start}%`, width: `${forecast.end - forecast.start}%` }}
              />
              {forecast.target !== null && (
                <span className="plate-target" style={{ left: `${forecast.target}%` }} />
              )}
              {forecast.target !== null && (
                <span className="plate-target-label" style={{ left: `${forecast.target}%` }}>
                  Goal {forecast.target_text}
                </span>
              )}
            </div>
          </>
        ) : (
          // Until the coach saves a forecast, the time left is the number that matters.
          <div className="plate-hero">{data.days_to_go}<span className="plate-unit">{data.days_to_go === 1 ? "day to go" : "days to go"}</span></div>
        )}
      </div>
      <Readings rows={data.today} />
      <Readings phone rows={data.today.filter(({ name }) => name === "readiness" || name.startsWith("load_"))} />
      <div className="plate-road">
        <div className="plate-road-top">
          <b>{data.goal}</b> {date}
        </div>
        <div className="plate-line">
          <span className="plate-line-fill" style={{ width: `${progress}%` }} />
          {data.week && <span className="plate-dot" style={{ left: `${progress}%` }} />}
          <span className="plate-end" />
        </div>
        <div className="plate-road-bottom">
          <span>{data.week && `Week ${data.week} of ${data.weeks}`}</span>
          {forecast && <span>{data.days_to_go} days to go</span>}
        </div>
      </div>
    </PlateShell>
  );
}

function Readings({ rows, phone }: { rows: components["schemas"]["PlateRow"][]; phone?: boolean }) {
  const hover = useRowHover();
  if (!rows.length) return null;
  const today = new Date().toLocaleDateString("en-CA");
  const fresh = rows.every((row) => row.local_date === today);
  return (
    <div className={phone ? "plate-today plate-scores" : "plate-today"}>
      <div className="plate-label">{fresh ? "Today" : "Latest"}</div>
      <dl>
        {rows.map((row) => (
          <div key={row.name} {...(row.local_date ? hover.bind(row.name) : {})}>
            <dt>{labels[row.name]}</dt>
            <dd>{row.value}</dd>
            {row.local_date && hover.tip(row.name, <span>Last synced<i>{dayLabel(row.local_date, row.local_date.slice(0, 4) !== today.slice(0, 4))}</i></span>)}
          </div>
        ))}
      </dl>
    </div>
  );
}
