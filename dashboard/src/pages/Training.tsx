import { Activity, Dumbbell, PersonRunning, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import type { components } from "../api";
import type { Card } from "../catalogue";
import { ChartEnd, day } from "../charts/ChartFrame";
import { WeeklyBars } from "../charts/WeeklyBars";
import { getJson } from "../http";
import { keepsData, LoadError, useBack } from "../ui/Reach";
import { Muscles } from "../cards/Muscles";
import { Locked } from "../ui/Locked";
import { Icon } from "../ui/Icon";
import { datesOf, InPeriod, PeriodSwitch, usePeriod } from "../ui/Period";
import { Cards } from "./Cards";
import { keptAnswer } from "./kept";
import { useOverview } from "./useOverview";

type Workout = components["schemas"]["RecentWorkout"];
type Training = components["schemas"]["Training"];

const APPS = ["Hevy", "Garmin", "COROS", "Polar"];
// An invented week behind the blur, so the locked card shows what lifting data looks like.
const SAMPLE_MUSCLES = {
  muscles: [{ name: "back", sets: 14 }, { name: "chest", sets: 12 }, { name: "quads", sets: 10 }, { name: "shoulders", sets: 8 }, { name: "hamstrings", sets: 6 }],
};
// The answer and the period it covers.
const lastTraining = keptAnswer<{ query: string; end: string; training: Training }>();
const SPORTS: Record<string, LucideIcon> = { run: PersonRunning, strength: Dumbbell };
const km = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

/** This week's km over the usual week, or the period's total when one is picked. */
function RunDistance({ weeks, runKm, total }: { weeks: string[]; runKm: number[]; total: boolean }) {
  // The usual week is the average of the weeks before this one, from the first week with a run.
  const before = runKm.slice(runKm.findIndex(Boolean), -1);
  const usual = !total && before.length ? before.reduce((sum, value) => sum + value, 0) / before.length : undefined;
  return (
    <div className="trend">
      <div className="trend-head">
        <div className="card-title">Running</div>
      </div>
      {!total && <div className="trend-state">This week</div>}
      <div className="trend-value big-number">
        {km(total ? runKm.reduce((sum, value) => sum + value, 0) : runKm.at(-1)!)}
        <span> km</span>
      </div>
      <WeeklyBars weeks={weeks} values={runKm} verb="Ran" unit="km" format={km} usual={usual} />
    </div>
  );
}

function RecentWorkouts({ workouts }: { workouts: Workout[] }) {
  return (
    <div className="recent">
      <div className="trend-head">
        <div className="card-title">Recent workouts</div>
      </div>
      <ul className="rows">
        {workouts.map((workout) => (
          <li key={workout.id}>
            <a className="row" href={`#training/${encodeURIComponent(workout.id)}`}>
              <span className="row-icon"><Icon of={SPORTS[workout.family] ?? Activity} size={20} /></span>
              <span className="row-text">
                <span>{workout.label ?? workout.family}</span>
                <span>{[workout.minutes != null && `${Math.round(workout.minutes)} min`, workout.km != null && `${km(workout.km)} km`].filter(Boolean).join(" · ")}</span>
              </span>
              <span>{day(workout.date)}</span>
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Training() {
  const state = useOverview();
  // The last answer and the period it covers. Cards, labels and chart ends all follow it, so a slow read never mixes two periods.
  const [answer, setAnswer] = useState(lastTraining.get);
  const [failed, setFailed] = useState<Error>();
  const back = useBack();
  const [period, setPeriod] = usePeriod();
  // The server's day, like Body, so a period never starts from a browser clock that differs.
  const today = answer?.training.today ?? new Date().toLocaleDateString("en-CA");
  const dates = datesOf(period, today);
  const query = dates.latest ? "" : `?start=${dates.start}&end=${dates.end}`;
  // Start both reads together. Refresh on a sync or date change, not when Overview finishes.
  useEffect(() => {
    setFailed(undefined);
    const abort = new AbortController();
    getJson<Training>(`/api/training${query}`, { signal: abort.signal }).then(
      (training) => setAnswer(lastTraining.set({ query, end: dates.end, training })),
      (reason: Error) => { if (!abort.signal.aborted) setFailed(reason); },
    );
    return () => abort.abort();
  }, [state.refresh, query, back]);
  const training = answer?.training;
  const latest = !answer?.query;
  const refreshing = !failed && answer?.query !== query;
  const cards = state.overview?.cards;
  // A picked period keeps the person's cards and order, with the period's numbers inside them.
  const swapped = answer && !latest ? swap(cards, answer.training) : cards;
  const overview = state.overview && swapped && { ...state.overview, cards: swapped };
  const waiting = state.overview?.first_run?.waiting.map((source) => source.app) ?? [];
  // Lifts and sets only show once a workout has arrived, so without either nothing has synced yet.
  const empty = cards && !cards.some((card) => card.type === "lift" || card.type === "sets_by_muscle");
  const more = [];
  if (training?.run_km.some(Boolean)) more.push({ type: "running", node: <RunDistance weeks={training.weeks} runKm={training.run_km} total={!latest} /> });
  if (training?.workouts.length) more.push({ type: "recent", node: <RecentWorkouts workouts={training.workouts} /> });
  return (
    <InPeriod.Provider value={!latest}>
    <ChartEnd.Provider value={answer && !latest && answer.end < answer.training.today ? answer.end : undefined}>
    <div className="page-tools">
      <h1 className="page-title">Training</h1>
      <PeriodSwitch busy={refreshing} period={period} today={today} onPick={setPeriod} />
    </div>
    {/* Cards shows the same line when the overview is out of reach too. */}
    {!state.reason && <LoadError error={failed} data={!!state.overview} />}
    {keepsData(failed) && <Cards
      page="training"
      busy={refreshing}
      {...state}
      overview={overview}
      more={more}
      lead={empty && (
        <Locked
          apps={APPS}
          title="No lifts yet"
          note={waiting.length ? `Awaiting sync · ${waiting.join(", ")}` : "Sets, reps, weight"}
        >
          <Muscles muscles={SAMPLE_MUSCLES} />
        </Locked>
      )}
    />}
    </ChartEnd.Provider>
    </InPeriod.Provider>
  );
}

/** The overview's Training cards with the period's lift, sets and load. A load with no days in the period drops out. */
function swap(cards: Card[] | undefined, training: Training) {
  return cards?.flatMap((card): Card[] => {
    if (card.type === "lift") {
      const lift = training.lift;
      if (!lift) return [];
      const kept = lift.exercises.some((exercise) => exercise.id === card.data?.selected);
      return [{ ...card, data: { ...lift, selected: kept ? card.data!.selected : lift.selected } }];
    }
    if (card.type === "sets_by_muscle") return training.sets ? [{ ...card, data: training.sets }] : [];
    if (card.type === "trend" && card.metric === "training_load") return training.load ? [{ ...card, data: training.load }] : [];
    return [card];
  });
}
