import type { components } from "../../api";

export type Recap = components["schemas"]["Recap"];

// What the year is compared with. Heights are the official ones. An adult male African elephant weighs about 6 t.
export const MARATHON_KM = 42.195;
export const FIVE_K = 5;
export const BURJ_KHALIFA_M = 828;
export const EIFFEL_TOWER_M = 330;
export const EVEREST_M = 8849;
export const ELEPHANT_KG = 6000;
export const WORK_WEEK_H = 40;

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export type Stat = { value: string; label: string };
export type Slide =
  | { kind: "open"; workouts: number; through: string }
  | { kind: "time"; hours: number; weeks: number; lines: number[] }
  | { kind: "day"; top: string; topCount: number; least: string; leastCount: number; counts: number[] }
  | { kind: "run"; km: number; count: number; unit: "marathons" | "5K runs"; longest: number | null }
  | { kind: "climb"; metres: number; tower: string; height: number; times: number; everest: string }
  | { kind: "lift"; tonnes: number; elephants: number; sets: number }
  | { kind: "heart"; beats: number; resting: Change | null; vo2: Change | null }
  | { kind: "loyal"; name: string; sessions: number; months: number[]; since: string; runnerUp: string | null }
  | { kind: "share"; stats: Stat[] };
type Change = { start: number; end: number; since: string };

const whole = (n: number) => Math.round(n).toLocaleString("en-GB");
const monthOf = (yyyyMm: string) => MONTHS[Number(yyyyMm.slice(5)) - 1];

/** The slides a year has data for, in order. A slide with too little behind it is left out. */
export function slides(recap: Recap): Slide[] {
  if (!recap.workouts) return [];
  const out: Slide[] = [{ kind: "open", workouts: recap.workouts, through: recap.through }];
  const share: Stat[] = [{ value: whole(recap.workouts), label: "workouts" }];

  if (recap.minutes != null && recap.minutes >= 60 * WORK_WEEK_H) {
    const hours = Math.round(recap.minutes / 60);
    const weeks = hours / WORK_WEEK_H;
    const lines = Array.from({ length: Math.min(Math.ceil(weeks), 10) }, (_, i) => Math.min(WORK_WEEK_H, hours - i * WORK_WEEK_H));
    out.push({ kind: "time", hours, weeks: Math.round(weeks), lines });
    share.push({ value: `${whole(hours)} h`, label: `${Math.round(weeks)} work weeks` });
  }

  if (recap.workouts >= 10) {
    const counts = recap.weekdays;
    const top = counts.indexOf(Math.max(...counts));
    const least = counts.indexOf(Math.min(...counts));
    out.push({ kind: "day", top: DAYS[top], topCount: counts[top], least: DAYS[least], leastCount: counts[least], counts });
  }

  const km = recap.run_km.reduce((a, b) => a + b, 0);
  if (km >= FIVE_K) {
    const marathon = km >= MARATHON_KM;
    const count = Math.floor(km / (marathon ? MARATHON_KM : FIVE_K));
    out.push({ kind: "run", km, count, unit: marathon ? "marathons" : "5K runs", longest: recap.longest_km });
    share.push({ value: `${whole(km)} km`, label: `${count} ${marathon ? "marathons" : "5K runs"}` });
  }

  const climb = recap.ascent_m ?? 0;
  if (climb >= EIFFEL_TOWER_M) {
    const burj = climb >= BURJ_KHALIFA_M;
    const height = burj ? BURJ_KHALIFA_M : EIFFEL_TOWER_M;
    const share_ = climb / EVEREST_M;
    const everest = share_ >= 1 ? `Everest ${Math.floor(share_)} ${Math.floor(share_) === 1 ? "time" : "times"} over.` : `${Math.round(share_ * 100)}% of the way up Everest.`;
    const tower = burj ? "the Burj Khalifa" : "the Eiffel Tower";
    out.push({ kind: "climb", metres: climb, tower, height, times: Math.floor(climb / height), everest });
    share.push({ value: `${whole(climb)} m`, label: `${Math.floor(climb / height)} ${burj ? "Burj Khalifas" : "Eiffel Towers"}` });
  }

  if (recap.volume_kg >= ELEPHANT_KG) {
    const elephants = Math.floor(recap.volume_kg / ELEPHANT_KG);
    out.push({ kind: "lift", tonnes: recap.volume_kg / 1000, elephants, sets: recap.weighted_sets });
    share.push({ value: `${whole(recap.volume_kg / 1000)} t`, label: `${elephants} elephants` });
  }

  if (recap.heartbeats != null && recap.heartbeats >= 100_000) {
    const change = (c: Recap["resting_hr"]) => (c ? { start: c.start, end: c.end, since: monthOf(c.first_month) } : null);
    out.push({ kind: "heart", beats: recap.heartbeats, resting: change(recap.resting_hr), vo2: change(recap.vo2_max) });
    share.push({ value: beatsText(recap.heartbeats), label: "heartbeats" });
  }

  const [first, second] = recap.top_lifts;
  if (first && first.months.reduce((a, b) => a + b, 0) >= 10) {
    const sessions = first.months.reduce((a, b) => a + b, 0);
    const since = MONTHS[first.months.findIndex((n) => n > 0)];
    const runnerUp = second ? `${second.name}, ${second.months.reduce((a, b) => a + b, 0)} sessions.` : null;
    out.push({ kind: "loyal", name: first.name, sessions, months: first.months, since, runnerUp });
  }

  out.push({ kind: "share", stats: share.slice(0, 6) });
  return out;
}

/** 1.47 M or 640 K. */
export function beatsText(beats: number) {
  return beats >= 1e6 ? `${(beats / 1e6).toFixed(2)} M` : `${Math.round(beats / 1000)} K`;
}
