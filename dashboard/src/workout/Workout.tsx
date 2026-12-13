import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { Activity, Gauge, Heart, MoveVertical, Ruler, Route, Timer, Zap, type LucideIcon } from "lucide-react";
import { BarRows } from "../cards/BarRows";
import { Scrub } from "../body/BodyTiles";
import { Head } from "../body/MetricCards";
import { day } from "../charts/ChartFrame";
import { getJson } from "../http";
import { Exercises, Label, Spark } from "../today/Tiles";
import { Locked } from "../ui/Locked";
import "../body/body.css";
import "../today/tiles.css";
import "./workout.css";

type Readings = (number | null)[];

export type WorkoutDetail = {
  label: string | null;
  family: string;
  start_utc: string;
  utc_offset_min: number | null;
  minutes: number | null;
  km: number | null;
  kcal: number | null;
  total_kcal?: number | null;
  elapsed_s?: number | null;
  avg_hr: number | null;
  max_hr: number | null;
  effort: number | null;
  hr_recovery_bpm: number | null;
  temperature_c: number | null;
  humidity_pct: number | null;
  ascent_m: number | null;
  zones: { zone: number; low: number | null; high: number | null; seconds: number }[];
  streams: Record<string, Readings>;
  route: [number, number][];
  splits: { km: number; seconds: number; hr: number | null }[];
  exercises: { name: string; sets: number; reps: number | null; weight_kg: number | null; volume_kg: number }[];
  locked: ("sets" | "form")[];
};

// Invented samples behind the blur of a locked card.
const SAMPLE_SETS = [
  { name: "Squat", sets: 4, reps: 6, weight_kg: 100, volume_kg: 2400 },
  { name: "Bench press", sets: 4, reps: 8, weight_kg: 70, volume_kg: 2240 },
  { name: "Barbell row", sets: 3, reps: 10, weight_kg: 60, volume_kg: 1800 },
  { name: "Overhead press", sets: 3, reps: 8, weight_kg: 40, volume_kg: 960 },
];
const wave = (phase: number) => Array.from({ length: 24 }, (_, index) => Math.sin(index / 3 + phase));
const SAMPLE_FORM: [string, LucideIcon, string, string][] = [
  ["Power", Zap, "262", "W avg"],
  ["Vertical oscillation", MoveVertical, "8.2", "cm avg"],
  ["Ground contact", Activity, "248", "ms avg"],
  ["Stride length", Ruler, "1.10", "m avg"],
];

const clock = (seconds: number) => {
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
};
const whole = (value: number) => Math.round(value).toLocaleString();
const average = (values: Readings) => {
  const shown = values.filter((value): value is number => value != null);
  return shown.length ? shown.reduce((sum, value) => sum + value, 0) / shown.length : null;
};

/** One workout at #training/<id>, opened from Recent workouts. */
export function Workout() {
  const id = decodeURIComponent(location.hash.slice("#training/".length));
  const [workout, setWorkout] = useState<WorkoutDetail>();
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    getJson<WorkoutDetail>(`/api/training/workouts/${encodeURIComponent(id)}`, { signal: abort.signal }).then(setWorkout, (reason: Error) => {
      if (!abort.signal.aborted) setError(reason.message);
    });
    return () => abort.abort();
  }, [id]);
  if (error) return <p className="error">The page cannot reach TFS: {error}</p>;
  return workout ? <WorkoutView workout={workout} /> : null;
}

/** Body's tiles for a workout: each total, and each reading through the workout as a line to point at. */
export function WorkoutView({ workout }: { workout: WorkoutDetail }) {
  const { streams } = workout;
  // The contract keeps time free of gaps.
  const time = (streams.time ?? []) as number[];
  const pace = (speed: number) => speed > 0 ? `${clock(1000 / speed)} /km` : "Stopped";
  const start = new Date(Date.parse(workout.start_utc) + (workout.utc_offset_min ?? 0) * 60_000);
  const when = `${day(start.toISOString().slice(0, 10))} · ${start.toISOString().slice(11, 16)}`;

  // Name, icon, shown value, unit, then the line's readings and how one reads in the hover.
  const tiles: [string, LucideIcon, string | null, string, Readings?, ((value: number) => string)?][] = [
    ["Workout time", Timer, workout.minutes == null ? null : clock(workout.minutes * 60), ""],
    ["Distance", Route, workout.km == null ? null : workout.km.toFixed(2), "km"],
    ["Average pace", Gauge, workout.minutes && workout.km ? clock((workout.minutes * 60) / workout.km) : null, "/km", streams.speed, pace],
    ["Heart rate", Heart, workout.avg_hr == null ? null : whole(workout.avg_hr), "bpm avg", streams.heart_rate, (value) => `${whole(value)} bpm`],
  ];
  const visible = tiles.filter(([, , value]) => value != null);
  const form: [string, ...ReturnType<typeof reading>][] = [
    ["Cadence", ...reading(streams.cadence, whole, "spm")],
    ["Power", ...reading(streams.power, whole, "W")],
    ["Vertical oscillation", ...reading(streams.vertical_oscillation, (value) => (value / 10).toFixed(1), "cm")],
    ["Ground contact time", ...reading(streams.ground_contact, whole, "ms")],
    ["Stride length", ...reading(streams.stride_length, (value) => value.toFixed(2), "m")],
  ];
  const details: [string, number | string | null, string][] = [
    ["Elapsed time", workout.elapsed_s == null ? null : clock(workout.elapsed_s), ""],
    ["Active calories", workout.kcal, "kcal"],
    ["Total calories", workout.total_kcal ?? null, "kcal"],
    ["Effort", workout.effort, "of 10"],
    ["Elevation gain", workout.ascent_m, "m"],
    ["Temperature", workout.temperature_c, "°C"],
    ["Humidity", workout.humidity_pct, "%"],
  ];
  const recovery = workout.hr_recovery_bpm;
  const altitude = (streams.altitude ?? []).filter((v): v is number => v != null);
  const zoneMax = Math.max(...workout.zones.map((zone) => zone.seconds));
  const fastest = Math.min(...workout.splits.map((split) => split.seconds));
  const hasRoute = workout.route.length > 1;
  const splits = workout.splits.length > 0 && (
    <div className="card metric-card">
      <Head title="Splits" note="Pace per km" />
      <BarRows
        rows={workout.splits.map((split) => ({
          key: String(split.km),
          label: String(split.km),
          value: 1000 / split.seconds,
          text: clock(split.seconds),
          hover: split.hr == null ? undefined : <span>Heart rate<i>{split.hr} bpm</i></span>,
        }))}
        max={1000 / fastest}
        labelWidth={24}
        valueWidth={44}
        highlight={String(workout.splits.find((split) => split.seconds === fastest)?.km)}
      />
    </div>
  );

  return (
    <section className="metric">
      <header className="metric-head">
        <div>
          <h1>{workout.label ?? workout.family}</h1>
          <p className="metric-key">{when}</p>
        </div>
      </header>
      <div className="grid metric-layout workout">
        <div className="metric-column span-2 workout-details">
          {visible.length > 0 && <div className="grid body-grid" style={{ "--desktop-columns": visible.length } as CSSProperties}>
            {visible.map(([name, icon, value, unit, line, format]) => (
              <Tile key={name} name={name} icon={icon} value={value!} unit={unit}>
                {line && format && <Line name={name} time={time} values={line} format={format} />}
              </Tile>
            ))}
          </div>}
          {workout.exercises.length > 0 && (
            <div className="card metric-card">
              <Head title="Exercises" />
              <Exercises exercises={workout.exercises} shown={Infinity} />
            </div>
          )}
          {workout.locked.includes("sets") && (
            <div className="card metric-card">
              <Locked apps={["Hevy"]} title="See every set" note="Hevy adds each exercise with its sets, reps and weight.">
                <Exercises exercises={SAMPLE_SETS} />
              </Locked>
            </div>
          )}
          {workout.locked.includes("form") && (
            <div className="card metric-card">
              <Locked apps={["Health Auto Export", "Garmin", "Polar", "COROS"]} title="See your running form" note="Connect Health Auto Export, Garmin, Polar or COROS to see power, vertical oscillation, ground contact and stride length.">
                <div className="grid body-grid" style={{ "--desktop-columns": 2 } as CSSProperties}>
                  {SAMPLE_FORM.map(([name, icon, value, unit], index) => (
                    <Tile key={name} name={name} icon={icon} value={value} unit={unit}>
                      <Spark values={wave(index)} />
                    </Tile>
                  ))}
                </div>
              </Locked>
            </div>
          )}
          {form.some(([, value]) => value != null) && (
            <div className="card metric-card">
              <Head title={workout.family === "run" ? "Running form" : "Movement"} note="Averages" />
              <dl className="metric-vitals workout-form">
                {form.map(([name, value, unit, line, format]) => value != null && line && format && (
                  <div key={name}>
                    <dt>{name}</dt>
                    <dd>{value}<span> {unit}</span></dd>
                    <Line name={name} time={time} values={line} format={format} />
                  </div>
                ))}
              </dl>
            </div>
          )}
          {hasRoute && splits}
          {details.some(([, value]) => value != null) && (
            <div className="card metric-card">
              <Head title="Workout details" />
              <dl className="metric-stats metric-stages workout-facts">
                {details.map(([label, value, unit]) => value != null && (
                  <div key={label}><dt>{label}</dt><dd>{typeof value === "number" ? whole(value) : value}<span> {unit}</span></dd></div>
                ))}
              </dl>
            </div>
          )}
        </div>
        <div className="metric-column">
          {hasRoute && <RouteShape route={workout.route} />}
          {(zoneMax > 0 || workout.max_hr != null || recovery != null) && (
            <div className="card metric-card">
              <Head title="Heart rate" note={workout.max_hr == null ? undefined : `Peak ${whole(workout.max_hr)} bpm`} />
              {zoneMax > 0 && <>
                <p className="card-note">Time in each zone</p>
                <BarRows
                  rows={workout.zones.map((zone) => ({
                    key: String(zone.zone),
                    label: String(zone.zone),
                    value: zone.seconds,
                    text: clock(zone.seconds),
                    hover: <span>Heart rate<i>{zone.low == null ? `Under ${zone.high}` : zone.high == null ? `${zone.low} and up` : `${zone.low} to ${zone.high}`} bpm</i></span>,
                  }))}
                  max={zoneMax}
                  labelWidth={24}
                  valueWidth={44}
                />
              </>}
              {recovery != null && (
                <p className="workout-recovery">About a minute after you stopped, your heart rate was {recovery === 0 ? "the same as" : `${whole(Math.abs(recovery))} bpm ${recovery > 0 ? "lower" : "higher"} than`} the first reading after the workout.</p>
              )}
            </div>
          )}
          {altitude.length > 0 && (
            <div className="card metric-card">
              <Head title="Altitude" note={`${whole(Math.min(...altitude))} to ${whole(Math.max(...altitude))} m`} />
              <Line name="Altitude" time={time} values={streams.altitude} format={(value) => `${whole(value)} m`} />
            </div>
          )}
          {!hasRoute && splits}
        </div>
      </div>
    </section>
  );
}

/** A reading's average and its line, or nothing when the device never recorded it. */
function reading(values: Readings | undefined, format: (value: number) => string, unit: string): [string | null, string, Readings?, ((value: number) => string)?] {
  const mean = values && average(values);
  return mean == null ? [null, unit] : [format(mean), unit, values, (value) => `${format(value)} ${unit}`];
}

function Tile({ name, icon, value, unit, children }: { name: string; icon: LucideIcon; value: string; unit: string; children?: ReactNode }) {
  return (
    <div className="tile">
      <Label icon={icon}>{name}</Label>
      <div className="tile-value">{value}{unit && <span> {unit}</span>}</div>
      {children}
    </div>
  );
}

function Line({ name, time, values, format }: { name: string; time: number[]; values: Readings; format: (value: number) => string }) {
  const kept = values.flatMap((value, index) => (value == null ? [] : [{ value, second: time[index] }]));
  return (
    <Scrub touch label={name} rows={kept.map((row) => ({ when: clock(row.second), text: format(row.value) }))}>
      <Spark values={kept.map((row) => row.value)} />
    </Scrub>
  );
}

/** The route's shape. No map tiles, so where you ran stays on this computer. */
function RouteShape({ route }: { route: [number, number][] }) {
  // A longitude degree shrinks away from the equator, so x is scaled by the middle latitude.
  const lats = route.map(([lat]) => lat);
  const squeeze = Math.cos((((Math.min(...lats) + Math.max(...lats)) / 2) * Math.PI) / 180);
  const points = route.map(([lat, lon]) => [lon * squeeze, -lat]);
  const [left, top] = [Math.min(...points.map(([x]) => x)), Math.min(...points.map(([, y]) => y))];
  const width = Math.max(...points.map(([x]) => x)) - left;
  const height = Math.max(...points.map(([, y]) => y)) - top;
  const size = Math.max(width, height) || 1;
  const path = points.map(([x, y]) => `${(((x - left) / size) * 100).toFixed(1)},${(((y - top) / size) * 100).toFixed(1)}`);
  return (
    <div className="card metric-card workout-route">
      <Head title="Route" />
      <svg viewBox={`${50 * width / size - 54} ${50 * height / size - 54} 108 108`} role="img" aria-label="Route">
        <polyline points={path.join(" ")} />
      </svg>
    </div>
  );
}
