export type BodyPoint = { date: string; value: number | null; low?: number | null; high?: number | null; stages?: Record<string, number> | null };
export type Normal = { low: number; high: number; state: string };
export type BodyMetric = { key: string; unit: string; latest: BodyPoint; normal: Normal | null; points: BodyPoint[]; average?: BodyPoint | null };
export type Body = { today: string; metrics: BodyMetric[] };
export type BodyChart = BodyMetric & {
  today: string;
  start: string;
  end: string;
  first: string;
  average: BodyPoint;
  previous: BodyPoint;
  weekdays: (number | null)[] | null;
  night: Record<string, { value: number; normal: Normal | null; past: number[]; past_dates?: string[] }> | null;
};

/** line: a line over the normal band. bars: daily bars and their average. stack: sleep stages a night. range: each day's low to high. */
export type Kind = "line" | "bars" | "stack" | "range";
export type Icon = "heart" | "wave" | "moon" | "run" | "flame" | "scale" | "drop" | "lungs" | "thermo";

/** Height has no chart and no page of its own. */
export const METRICS: Record<string, { label: string; icon: Icon; kind?: Kind; about?: string }> = {
  resting_hr: { label: "Resting HR", icon: "heart", kind: "line", about: "Your heart rate while you are still and calm, measured by your watch." },
  hrv_sdnn: { label: "HRV", icon: "wave", kind: "line", about: "Heart rate variability (SDNN): how much the time between heartbeats changes, in milliseconds. It differs a lot between people, so compare it with your own normal." },
  hrv_rmssd: { label: "HRV", icon: "wave", kind: "line", about: "Heart rate variability (RMSSD): how much the time between heartbeats changes, in milliseconds. It differs a lot between people, so compare it with your own normal." },
  heart_rate: { label: "Heart rate", icon: "heart", kind: "range", about: "Heart rate is how many times your heart beats in a minute. Your watch reads it every few minutes, and more often during a workout. TFS uses one app's readings each day, so no beat is counted twice." },
  vo2_max: { label: "VO2 max", icon: "wave", kind: "line", about: "An estimate of the most oxygen your body can use in hard exercise, in mL/kg/min. Your watch works it out from outdoor walks, runs or hikes." },
  sleep_asleep: { label: "Time asleep", icon: "moon", kind: "stack", about: "Time asleep adds up Core, Deep and REM. Time awake in bed is left out. A night counts toward the morning you wake up, so Saturday night shows on Sunday's date." },
  respiratory_rate: { label: "Respiratory rate", icon: "lungs", kind: "line", about: "Breaths per minute while you sleep, measured by your watch." },
  blood_oxygen: { label: "Blood oxygen", icon: "drop", kind: "line", about: "How much oxygen your blood carries, as a percentage, from your watch's readings." },
  wrist_temperature: { label: "Wrist temp", icon: "thermo", kind: "line", about: "The temperature of your wrist while you sleep, read by your watch. The change from your normal tells you more than the number itself." },
  breathing_disturbances: { label: "Breathing disturbances", icon: "lungs", kind: "line", about: "How often your breathing was briefly disturbed while you slept, per hour, measured by your watch." },
  steps: { label: "Steps", icon: "run", kind: "bars", about: "Steps your phone and watch counted each day. The dashed line is the average for the range." },
  active_energy: { label: "Active energy", icon: "flame", kind: "bars", about: "Energy you burned by moving each day, on top of what your body uses at rest. The dashed line is the average for the range." },
  resting_energy: { label: "Resting energy", icon: "flame", kind: "bars", about: "Energy your body burned each day just staying alive, before any movement. The dashed line is the average for the range." },
  walking_running_distance: { label: "Distance", icon: "run", kind: "bars", about: "How far you walked and ran each day, in kilometres. The dashed line is the average for the range." },
  flights_climbed: { label: "Flights climbed", icon: "run", kind: "bars", about: "Flights of stairs you climbed each day, about 3 metres of height each. The dashed line is the average for the range." },
  exercise_time: { label: "Exercise", icon: "flame", kind: "bars", about: "Minutes of brisk activity each day, as your watch counts them. The dashed line is the average for the range." },
  stand_time: { label: "Stand time", icon: "run", kind: "bars", about: "Minutes you spent standing and moving each day. The dashed line is the average for the range." },
  stand_hours: { label: "Stand hours", icon: "run", kind: "bars", about: "Hours of the day in which you stood and moved for at least a minute. The dashed line is the average for the range." },
  time_in_daylight: { label: "Daylight", icon: "run", kind: "bars", about: "Minutes you spent in daylight each day, measured by your watch. The dashed line is the average for the range." },
  walking_speed: { label: "Walking speed", icon: "run", kind: "line", about: "How fast you walk on flat ground, in kilometres per hour, from your phone." },
  walking_step_length: { label: "Step length", icon: "run", kind: "line", about: "The distance between your steps when you walk, in centimetres, from your phone." },
  weight: { label: "Weight", icon: "scale", kind: "line", about: "Your body weight from a scale or your own entries." },
  body_fat: { label: "Body fat", icon: "scale", kind: "line", about: "The share of your weight that is fat, from a scale or your own entries." },
  lean_body_mass: { label: "Lean mass", icon: "scale", kind: "line", about: "Your weight without body fat, from a scale or your own entries." },
  bmi: { label: "BMI", icon: "scale", kind: "line", about: "Body mass index: your weight in kilograms divided by your height in metres squared." },
  waist: { label: "Waist", icon: "scale", kind: "line", about: "Your waist measurement from your own entries." },
  height: { label: "Height", icon: "scale" },
  blood_glucose: { label: "Glucose", icon: "drop", kind: "line", about: "Glucose in your blood, from a glucose monitor or your own entries." },
};

/** The Body tab's groups in order. Blood ends with the Labs tile. */
export const GROUPS: [string, string[]][] = [
  ["Heart", ["resting_hr", "hrv_sdnn", "hrv_rmssd", "heart_rate", "vo2_max", "blood_oxygen"]],
  ["Sleep", ["sleep_asleep", "respiratory_rate", "wrist_temperature", "breathing_disturbances"]],
  ["Activity", ["steps", "active_energy", "resting_energy", "walking_running_distance", "flights_climbed", "exercise_time", "stand_time", "stand_hours", "time_in_daylight"]],
  ["Mobility", ["walking_speed", "walking_step_length"]],
  ["Body", ["weight", "body_fat", "lean_body_mass", "bmi", "waist", "height"]],
  ["Blood", ["blood_glucose"]],
];

/** "count" units read as plain numbers. Long stored units get their short names. */
const SHORT: Record<string, string | undefined> = { count: undefined, "count/h": "/h", "breaths/min": "br/min" };
export const unitOf = (unit: string) => (unit in SHORT ? SHORT[unit] : unit);

export const number = (value: number) =>
  value.toLocaleString(undefined, { maximumFractionDigits: Math.abs(value) >= 100 ? 0 : 1 });

/** Hours as "6 h 28 min" parts. */
export function hoursMinutes(hours: number) {
  const total = Math.round(hours * 60);
  return [Math.floor(total / 60), total % 60] as const;
}

const DAY = 86_400_000;
/** An ISO date moved by whole days. */
export const shiftDate = (date: string, days: number) => new Date(Date.parse(date) + days * DAY).toISOString().slice(0, 10);
/** Days from start to end, both counted. */
export const spanDays = (start: string, end: string) => Math.round((Date.parse(end) - Date.parse(start)) / DAY) + 1;

/** Hours as "6 h 08". */
export const hm = (hours: number) => {
  const [h, m] = hoursMinutes(hours);
  return `${h} h ${String(m).padStart(2, "0")}`;
};
