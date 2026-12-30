import type { components } from "../api";
import { Duration } from "./BodyTiles";
import { Head } from "./MetricCards";
import { Stat } from "./SleepPage";

/** Tonight's sleep: a base night, and the part of recent short nights to catch up on. */
export function SleepNeed({ need }: { need: components["schemas"]["SleepNeed"] }) {
  return (
    <section className="card metric-card sleep-need">
      <Head title="Needed tonight" />
      <p className="big-number"><Duration hours={need.hours} /></p>
      <div className="sleep-bar" aria-hidden="true">
        <div data-stage="core" style={{ flexGrow: need.base_h }} />
        {need.extra_h > 0 && <div data-stage="rem" style={{ flexGrow: need.extra_h }} />}
      </div>
      <div className="sleep-grid sleep-extras">
        <Stat dot="core" name={need.base} value={<Duration hours={need.base_h} />} />
        {need.extra_h > 0 && <Stat dot="rem" name="Catching up" value={<Duration hours={need.extra_h} />} />}
      </div>
    </section>
  );
}
