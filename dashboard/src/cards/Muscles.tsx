import type { components } from "../api";
import { useContext } from "react";
import { Dumbbell } from "lucide-react";
import { Empty } from "../ui/Empty";
import { InPeriod } from "../ui/Period";
import { BarRows } from "./BarRows";

export type MusclesProps = NonNullable<components["schemas"]["SetsByMuscleOverviewCard"]["data"]>;

export function Muscles({ muscles }: { muscles: MusclesProps }) {
  const total = muscles.muscles.reduce((sum, muscle) => sum + muscle.sets, 0);
  const span = useContext(InPeriod) ? "in this period" : "this week";
  if (!total) {
    return (
      <div className="muscles">
        <div className="card-title">Sets by muscle</div>
        <Empty icon={Dumbbell} title={`No sets ${span}`} />
      </div>
    );
  }
  return (
    <div className="muscles">
      <div className="card-title">Sets by muscle</div>
      <div className="card-headline big-number">{total}<span> sets</span></div>
      <BarRows
        rows={muscles.muscles.map((muscle) => ({
          key: muscle.name,
          label: muscle.name.replaceAll("_", " "),
          value: muscle.sets,
          text: String(muscle.sets),
        }))}
        max={Math.max(...muscles.muscles.map((muscle) => muscle.sets))}
        labelWidth={96}
        valueWidth={32}
      />
    </div>
  );
}
