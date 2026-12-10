import type { Overview } from "../pages/useOverview";

export const FIRST_MEAL = "First meal logged. Nice start.";

/** A short burst of confetti from the bottom of the screen, for milestones only. */
export function confetti() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  // The browser resolves each theme colour, so the canvas gets a colour it can read.
  const probe = document.body.appendChild(document.createElement("i"));
  const colours = ["--goal", "--goal-ink", "--muted"].map((name) => {
    probe.style.color = `var(${name})`;
    return getComputedStyle(probe).color;
  });
  probe.remove();
  const canvas = document.createElement("canvas");
  canvas.className = "confetti";
  // A popover sits in the top layer, above any open sheet.
  canvas.popover = "manual";
  const ratio = devicePixelRatio || 1;
  canvas.width = innerWidth * ratio;
  canvas.height = innerHeight * ratio;
  document.body.append(canvas);
  canvas.showPopover();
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
// Done workouts per day and slept nights. Counts, not names, so a workout that gets sorted or renamed is not new.
type Seen = { sessions: Record<string, number>; nights: string[]; weekDone?: string };

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

function remembered(): Seen | undefined {
  try {
    const seen = JSON.parse(localStorage.getItem(SEEN) ?? "null");
    return seen && typeof seen.sessions === "object" && !Array.isArray(seen.sessions) && Array.isArray(seen.nights) ? seen : undefined;
  } catch {
    return undefined;
  }
}

/** Compares a fresh overview with what this browser has seen. A newly completed week gets confetti,
    and workouts or nights that arrived since get one note. The first visit only remembers.
    What was seen is kept even while a card is gone or shows next week, so nothing is announced twice. */
export function noticeNews(overview: Overview) {
  try {
    const week = overview.cards.find((card) => card.type === "week")?.data;
    const sleep = overview.cards.find((card) => card.type === "sleep")?.data;
    const before = remembered();
    const sessions: Record<string, number> = {};
    for (const day of week?.days ?? []) sessions[day.date] = day.sessions.filter((session) => session.state === "done").length;
    const nights = (sleep?.nights ?? []).filter((night) => night.hours !== null).map((night) => night.date);

    // The Monday of the week that is done, so each week celebrates once.
    const monday = week ? (week.next_week ? shift(week.days[0].date, -7) : week.days[0].date) : undefined;
    // Days older than the overview can show never come back, so they are forgotten.
    const oldest = [monday, nights[0]].filter((date): date is string => !!date).sort()[0] ?? "";
    const kept = Object.entries({ ...before?.sessions, ...sessions }).filter(([date]) => date >= oldest);
    const seen: Seen = {
      sessions: Object.fromEntries(kept.map(([date, count]) => [date, Math.max(count, before?.sessions[date] ?? 0)])),
      nights: [...new Set([...(before?.nights ?? []), ...nights])].filter((date) => date >= oldest),
      weekDone: week?.week_done ? monday : before?.weekDone,
    };
    localStorage.setItem(SEEN, JSON.stringify(seen));
    if (!before) return;

    if (week?.week_done && before.weekDone !== monday) {
      confetti();
      return announce("Every session this week done");
    }
    const workouts = Object.entries(sessions).reduce((sum, [date, count]) => sum + Math.max(0, count - (before.sessions[date] ?? 0)), 0);
    const newNights = nights.filter((date) => !before.nights.includes(date)).length;
    const parts = [workouts && plural(workouts, "workout", "workouts"), newNights && plural(newNights, "night of sleep", "nights of sleep")].filter(Boolean);
    if (parts.length) announce(`Since you were last here: ${parts.join(" and ")} synced`);
  } catch {
    // Storage can be full or blocked. A missed note is fine.
  }
}

function announce(message: string) {
  listeners.forEach((listener) => listener(message));
}

function shift(date: string, days: number) {
  const day = new Date(`${date}T00:00`);
  day.setDate(day.getDate() + days);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}
