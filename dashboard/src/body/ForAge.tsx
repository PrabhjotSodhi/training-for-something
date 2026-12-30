import type { components } from "../api";
import { day } from "../charts/ChartFrame";
import { number } from "./groups";
import { Head } from "./MetricCards";

type Group = components["schemas"]["ReferenceGroup"];

const WORDS = ["Low", "Below average", "Above average", "High"];

/** The latest VO2 max beside measured people of the same age, for each reference sex the profile leaves open. */
export function ForAge({ ages, groups, date }: { ages: string; groups: Group[]; date: string }) {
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
            <u style={{ left: `${group.percentile}%` }} />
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
