import type { Overview } from "../pages/useOverview";

export const FIRST_MEAL = "First meal logged. Nice start.";

/** A short burst of confetti from the bottom of the screen, for milestones only. */
export function confetti() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const style = getComputedStyle(document.documentElement);
  const colours = ["--goal", "--goal-ink", "--paper", "--faint"].map((name) => style.getPropertyValue(name));
  const canvas = document.createElement("canvas");
  canvas.className = "confetti";
  const ratio = devicePixelRatio || 1;
  canvas.width = innerWidth * ratio;
  canvas.height = innerHeight * ratio;
  document.body.append(canvas);
  const paint = canvas.getContext("2d")!;
  paint.scale(ratio, ratio);
  const bits = Array.from({ length: 90 }, () => ({
    x: innerWidth / 2,
    y: innerHeight - 80,
    vx: (Math.random() - 0.5) * 14,
    vy: -10 - Math.random() * 10,
    turn: Math.random() * Math.PI,
    spin: (Math.random() - 0.5) * 0.3,
    colour: colours[Math.floor(Math.random() * colours.length)],
  }));
  const start = performance.now();
  const frame = (now: number) => {
    paint.clearRect(0, 0, innerWidth, innerHeight);
    for (const bit of bits) {
      bit.vy += 0.4;
      bit.vx *= 0.985;
      bit.x += bit.vx;
      bit.y += bit.vy;
      bit.turn += bit.spin;
      paint.save();
      paint.translate(bit.x, bit.y);
      paint.rotate(bit.turn);
      paint.fillStyle = bit.colour;
      paint.fillRect(-4, -2, 8, 4);
      paint.restore();
    }
    if (now - start < 1800) requestAnimationFrame(frame);
    else canvas.remove();
  };
  requestAnimationFrame(frame);
}

// The shell shows these as its toast.
const listeners = new Set<(message: string) => void>();

export function onAnnounce(listener: (message: string) => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

const SEEN = "tfs-seen";
type Seen = { sessions: string[]; nights: string[]; weekDone?: string };

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** Compares a fresh overview with the last one this browser saw. A newly completed week gets confetti,
    and workouts or nights that arrived since get one note. The first visit only remembers. */
export function noticeNews(overview: Overview) {
  const week = overview.cards.find((card) => card.type === "week")?.data;
  const sleep = overview.cards.find((card) => card.type === "sleep")?.data;
  const now: Seen = {
    sessions: (week?.days ?? []).flatMap((day) =>
      day.sessions.filter((session) => session.state === "done").map((session) => `${day.date} ${session.sport} ${session.name}`),
    ),
    nights: (sleep?.nights ?? []).filter((night) => night.hours !== null).map((night) => night.date),
  };
  let before: Seen | undefined;
  try {
    before = JSON.parse(localStorage.getItem(SEEN) ?? "null") ?? undefined;
  } catch {
    before = undefined;
  }
  // The Monday of the week that is done, so each week celebrates once.
  const monday = week ? (week.next_week ? shift(week.days[0].date, -7) : week.days[0].date) : undefined;
  now.weekDone = week?.week_done ? monday : before?.weekDone;
  localStorage.setItem(SEEN, JSON.stringify(now));
  if (!before) return;

  if (week?.week_done && before.weekDone !== monday) {
    confetti();
    return announce("Every session this week done");
  }
  const workouts = now.sessions.filter((key) => !before.sessions.includes(key)).length;
  const nights = now.nights.filter((date) => !before.nights.includes(date)).length;
  const parts = [workouts && plural(workouts, "workout", "workouts"), nights && plural(nights, "night of sleep", "nights of sleep")].filter(Boolean);
  if (parts.length) announce(`Since you were last here: ${parts.join(" and ")} synced`);
}

function announce(message: string) {
  listeners.forEach((listener) => listener(message));
}

function shift(date: string, days: number) {
  const day = new Date(`${date}T00:00`);
  day.setDate(day.getDate() + days);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}
