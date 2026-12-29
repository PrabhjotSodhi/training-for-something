import type { components } from "../api";
import { day } from "../charts/ChartFrame";
import { number } from "./groups";
import { Head } from "./MetricCards";

type Group = components["schemas"]["ReferenceGroup"];

const WORDS = ["Low", "Below average", "Above average", "High"];

/** Where the value sits across the four equal parts. The end parts are as wide in VO2 max as the ones beside them. */
function place(value: number, [low, middle, high]: number[]) {
  const edges = [low - (middle - low), low, middle, high, high + (high - middle)];
  const part = Math.max(0, Math.min(3, edges.findIndex((edge) => value < edge) - 1 + (value >= edges[4] ? 5 : 0)));
  const within = (value - edges[part]) / (edges[part + 1] - edges[part]);
  return `${((part + Math.max(0.05, Math.min(0.95, within))) / 4) * 100}%`;
}

/** The latest VO2 max beside measured people of the same age, for each reference sex the profile leaves open. */
export function ForAge({ ages, groups, value, date }: { ages: string; groups: Group[]; value: number; date: string }) {
  return (
    <section className="card metric-card for-age">
      <Head title="For your age" note={day(date)} />
      {groups.map((group) => (
        <div key={group.sex}>
          <p className="for-age-word">{group.word}</p>
          <p className="sleep-sub">
            {group.percentile < 50 ? `Higher than ${group.percentile}%` : `Top ${100 - group.percentile}%`} of {group.sex === "male" ? "men" : "women"} aged {ages}
          </p>
          <div className="for-age-bar" aria-hidden="true">
            {WORDS.map((word) => <i key={word} data-on={word === group.word ? "" : undefined} />)}
            <u style={{ left: place(value, group.cuts) }} />
          </div>
          <div className="for-age-cuts" aria-hidden="true">{group.cuts.map((cut) => <span key={cut}>{number(Math.round(cut))}</span>)}</div>
        </div>
      ))}
      <p className="metric-period-note">Estimate, against the HUNT study</p>
    </section>
  );
}

/** The way to the comparison while the birth year is missing. */
export function AddBirthYear() {
  return (
    <section className="card metric-card for-age">
      <Head title="For your age" />
      <a className="button" href="#settings">Add your birth year</a>
    </section>
  );
}
