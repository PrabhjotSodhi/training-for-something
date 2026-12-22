/** How a spring feels: seconds to settle, and bounce from 0 (none) to 1. */
export type Feel = { duration: number; bounce: number };

/** Place and speed. */
type Point = [number, number];
/** A finished motion: the point at a time, where it rests, and how long it takes to get within `slack` of that. */
type Path = { at: (time: number) => Point; to: number; end: (slack: number) => number };
/** Styles for one element, or for its backdrop, at one moment. */
type Frame = [HTMLElement | SVGElement, Record<string, string>, "::backdrop"?];

export const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

/** Pulling past an edge moves less and less, never more than `size`. */
export const rubber = (over: number, size: number) => Math.sign(over) * (1 - 1 / ((Math.abs(over) * 0.55) / size + 1)) * size;

/** How far a throw at this speed (px a second) still travels, at the rate a scroll slows down. */
export const throwBy = (speed: number) => (speed / 1000) * (0.998 / (1 - 0.998));

export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Worked by a finger, not a mouse. */
export const touch = () => matchMedia("(pointer: coarse)").matches;

export function spring([from, speed]: Point, to: number, { duration, bounce }: Feel): Path {
  const rate = (2 * Math.PI) / duration;
  const damping = 1 - bounce;
  const gap = from - to;
  const swing = rate * Math.sqrt(1 - damping * damping);
  const place = (time: number) => {
    const fade = Math.exp(-damping * rate * time);
    if (!swing) return to + fade * (gap + (speed + rate * gap) * time);
    return to + fade * (gap * Math.cos(swing * time) + ((speed + damping * rate * gap) / swing) * Math.sin(swing * time));
  };
  return {
    to,
    at: (time) => [place(time), time ? (place(time + 0.0005) - place(time - 0.0005)) / 0.001 : speed],
    end: (slack) => Math.min(Math.log(Math.max(Math.abs(gap) + Math.abs(speed) / rate, slack) / slack) / (damping * rate) + 0.05, 2),
  };
}

/** Up to 1, held for a moment, then back to 0, so a quick tap still shows. */
export function pulse(from: Point, rise: Feel, fall: Feel, hold: number): Path {
  const up = spring(from, 1, rise);
  const down = spring(up.at(hold), 0, fall);
  return { to: 0, at: (time) => (time < hold ? up.at(time) : down.at(time - hold)), end: (slack) => hold + down.end(slack) };
}

/** A straight 150 ms change, for Reduce Motion. */
export const fade = ([from]: Point, to: number): Path => ({ to, at: (time) => [from + (to - from) * clamp(time / 0.15, 0, 1), 0], end: () => 0.15 });

/** Finger speed in px a second over the last 100 ms. A finger that has stopped has none.
    `now` is the event's own time, since a busy page hears of a touch late. */
export function tracker() {
  let seen: Point[] = [];
  return {
    add(place: number, now: number) {
      // The last touch always counts, since a busy page may hear of only two.
      seen = [...seen.filter(([then], index) => now - then < 100 || index === seen.length - 1), [now, place]];
    },
    speed(now: number) {
      const [first, last] = [seen[0], seen.at(-1)!];
      return now - last[0] > 100 || last[0] - first[0] < 8 ? 0 : ((last[1] - first[1]) / (last[0] - first[0])) * 1000;
    },
  };
}

/** Named springs drawn by `paint`. `go` hands a whole path to the browser as plain keyframes, so a busy page cannot
    make it stutter. Safari plays linear() easing on the main thread, so the path is sampled instead.
    A new touch reads the place and speed the motion has reached, so nothing jumps. */
export class Mover<Key extends string> {
  state: Record<Key, Point>;
  private path?: Partial<Record<Key, Path>>;
  private runs: Animation[] = [];

  /** `slack` is the distance from rest that no one can see. */
  constructor(start: Record<Key, number>, private slack: Record<Key, number>, private paint: (state: Record<Key, Point>) => Frame[]) {
    this.state = Object.fromEntries(Object.entries<number>(start).map(([key, value]) => [key, [value, 0]])) as Record<Key, Point>;
  }

  get moving() { return !!this.path; }

  read() {
    if (this.path) {
      const time = Number(this.runs[0].currentTime ?? 0) / 1000;
      for (const key in this.path) this.state[key] = this.path[key]!.at(time);
    }
    return this.state;
  }

  private show() {
    for (const [element, style, part] of this.paint(this.state)) {
      // A backdrop has no style of its own, so its sheet carries the value.
      if (part) element.style.setProperty("--dim", style.opacity);
      else Object.assign(element.style, style);
    }
  }

  /** Stop where it is. */
  hold() {
    this.read();
    this.path = undefined;
    this.show();
    this.runs.forEach((run) => run.cancel());
    this.runs = [];
  }

  set(state: Partial<Record<Key, Point>>) {
    Object.assign(this.state, state);
    this.show();
  }

  /** Follow moving targets for one frame. */
  step(targets: Record<Key, [number, Feel]>, seconds: number) {
    for (const key in targets) {
      const [to, feel] = targets[key];
      this.state[key] = spring(this.state[key], to, feel).at(seconds);
    }
    this.show();
  }

  /** Play to the end. Resolves true at rest, or false when something else took over. */
  go(path: Partial<Record<Key, Path>>): Promise<boolean> {
    this.hold();
    const keys = Object.keys(path) as Key[];
    const end = Math.max(...keys.map((key) => path[key]!.end(this.slack[key])));
    const count = Math.ceil(end * 60);
    const tracks: { frame: Frame; styles: Record<string, string>[] }[] = [];
    for (let index = 0; index <= count; index++) {
      for (const key of keys) {
        const { at, to } = path[key]!;
        this.state[key] = index === count ? [to, 0] : at((index / count) * end);
      }
      this.paint(this.state).forEach((frame, track) => (tracks[track] ??= { frame, styles: [] }).styles.push(frame[1]));
    }
    this.show();
    this.path = path;
    const runs = tracks.map(({ frame, styles }) => frame[0].animate(styles, { duration: end * 1000, easing: "linear", pseudoElement: frame[2] }));
    this.runs = runs;
    return runs[0].finished.then(() => {
      if (this.runs !== runs) return false;
      this.path = undefined;
      this.runs = [];
      return true;
    }, () => false);
  }
}
