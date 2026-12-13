import { colours } from "../cards/Plate";
import { dayLabel } from "../ui/MonthGrid";

export type Recap = {
  through: string;
  workouts: number;
  minutes: number | null;
  weekdays: number[];
  runs: number;
  run_km: number[];
  longest_km: number | null;
  sets: number[];
  weighted_sets: number;
  volume_kg: number;
};

type Stat = [string, string];
export type Story = {
  title: string;
  value: number;
  unit: string;
  colour: keyof typeof colours;
  stats: Stat[];
  bars?: number[];
  labels?: string[];
};

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);
const number = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 2 });
const months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const days = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(" ");

export function stories(data: Recap): Story[] {
  const total = sum(data.weekdays);
  if (!total) return [];
  const stats: Stat[] = [["Workouts", number(data.workouts)]];
  if (data.minutes != null) stats.push(["Training time", Math.floor(data.minutes / 60) + " h " + data.minutes % 60 + " min"]);
  const cards: Story[] = [{
    title: total === 1 ? "Training day" : "Training days", value: total, unit: "", colour: "orange", stats,
  }];
  if (data.longest_km != null && data.longest_km > 0) {
    cards.push({
      title: "Running", value: sum(data.run_km), unit: "km", colour: "blue", bars: data.run_km, labels: months,
      stats: [["Runs", number(data.runs)], ["Longest run", number(data.longest_km) + " km"]],
    });
  }
  const sets = sum(data.sets);
  if (sets) {
    cards.push({
      title: "Strength", value: sets, unit: sets === 1 ? "working set" : "working sets",
      colour: "purple", bars: data.sets, labels: months,
      stats: data.weighted_sets ? [["Weighted sets", number(data.weighted_sets)], ["Volume", number(data.volume_kg) + " kg"]] : [],
    });
  }
  if (total > 1) {
    const peak = Math.max(...data.weekdays);
    const best = days.filter((_, i) => data.weekdays[i] === peak);
    cards.push({
      title: "Most active " + (best.length === 1 ? "day" : "days"), value: peak,
      unit: best.length === 1 ? best[0] + "s" : "each", colour: "green", bars: data.weekdays, labels: days.map((day) => day.slice(0, 3)),
      stats: [["Weekdays", number(sum(data.weekdays.slice(0, 5)))], ["Weekends", number(sum(data.weekdays.slice(5)))]],
    });
  }
  return cards;
}

export function description(card: Story) {
  const bars = card.bars?.map((value, i) => card.labels![i] + " " + number(value)) ?? [];
  return [card.title, number(card.value) + " " + card.unit, ...bars, ...card.stats.map((stat) => stat.join(" "))].join(", ");
}

const ease = (t: number) => 1 - (1 - Math.max(0, Math.min(1, t))) ** 4;

// The preview and the downloaded image use the same 4:5 artwork at 1080 by 1350.
export function paint(canvas: HTMLCanvasElement, card: Story, through: string, t: number) {
  const ctx = canvas.getContext("2d")!;
  const [deep, bright, adjacent] = colours[card.colour];
  const ink = "#fff";
  const accent = "color-mix(in srgb, " + bright + " 60%, white)";
  function text(value: string, x: number, y: number, size: number, colour = ink,
    align: CanvasTextAlign = "left", max = 940, weight = 700) {
    ctx.fillStyle = colour;
    ctx.font = weight + " " + size + 'px "Plus Jakarta Sans", sans-serif';
    ctx.letterSpacing = -size * (size > 80 ? 0.06 : 0.025) + "px";
    ctx.textAlign = align;
    ctx.fillText(value, x, y, max);
  }
  function glow(x: number, y: number, radius: number, colour: string) {
    const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
    gradient.addColorStop(0, colour);
    gradient.addColorStop(1, "transparent");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }
  ctx.fillStyle = "#101014";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  glow(970, -90, 1100, bright + "88");
  glow(-80, 740, 760, adjacent + "45");
  const progress = ease(t * 1.3);
  if (!card.bars) {
    glow(540, 480, 510, deep);
    // One mark per distinct training day. The spiral fills from the centre out.
    for (let i = 0; i < card.value; i++) {
      const f = i / card.value;
      const p = ease((t - f * 0.48) * 2);
      const angle = i * 2.39996323 - (1 - p);
      const radius = Math.sqrt(260 ** 2 + f * (438 ** 2 - 260 ** 2)) + (1 - p) * 104;
      ctx.beginPath();
      ctx.arc(540 + Math.cos(angle) * radius, 480 + Math.sin(angle) * radius, (12 + f * 6) * p, 0, 2 * Math.PI);
      ctx.fillStyle = i % 7 === 0 ? ink : i % 3 === 0 ? bright : accent;
      ctx.fill();
    }
    text(number(Math.round(card.value * progress)), 534, 530 + 25 * (1 - progress), 217, ink, "center", 463);
    text(card.title, 540, 616, 49, accent, "center");
  } else {
    text(card.title, 68, 149, 65);
    const isRun = card.colour === "blue";
    const value = progress * card.value;
    const digits = number(isRun ? Math.round(value * 100) / 100 : Math.round(value));
    const limit = card.unit.length > 4 ? 570 : 740;
    text(digits, 56, 362 + 24 * (1 - progress), 206, ink, "left", limit);
    const unitX = 86 + Math.min(limit, ctx.measureText(digits).width);
    text(card.unit, unitX, 362, 62, accent, "left", 1010 - unitX);
    const peak = Math.max(...card.bars);
    const pitch = 952 / card.bars.length;
    const width = Math.min(112, 0.74 * pitch);
    card.bars.forEach((v, i) => {
      const p = ease((t - i / card.bars!.length * 0.44) * 1.8);
      const x = 64 + (i + 0.5) * pitch;
      const height = v ? Math.max(6, v / peak * 355) * p : 0;
      const y = 850 - height;
      const best = v === peak;
      if (best) glow(x, y + 48, 235, bright + "40");
      const fill = ctx.createLinearGradient(x, y, x, 850);
      fill.addColorStop(0, best ? ink : accent);
      fill.addColorStop(1, best ? bright : bright + "70");
      ctx.fillStyle = fill;
      if (card.colour === "purple") {
        for (let offset = 0; offset < height; offset += 30) {
          const block = Math.min(height - offset, 24);
          ctx.beginPath();
          ctx.roundRect(x - width / 2, 850 - offset - block, width, block, 7);
          ctx.fill();
        }
      } else {
        ctx.beginPath();
        ctx.roundRect(x - width / 2, y, width, height, card.colour === "green" ? width / 2 : 18);
        ctx.fill();
      }
      ctx.globalAlpha = p;
      if (v) text(number(v), x, y - 24, 34, ink, "center", pitch - 5);
      text(card.labels![i], x, 912, 32, best ? accent : ink, "center", pitch - 4, best ? 700 : 400);
      ctx.globalAlpha = 1;
    });
  }
  card.stats.forEach(([label, value], i) => {
    const x = i ? 1010 : 70;
    const align = i ? "right" : "left";
    text(label, x, 1056, 40, accent, align, 455, 400);
    text(value, x, 1145, 73, ink, align, 460);
  });
  text("Training For Something", 70, 1280, 36);
  const year = through.slice(0, 4);
  text(through.endsWith("12-31") ? year : "1 Jan to " + dayLabel(through) + " " + year, 1010, 1280, 36, accent, "right", 505);
}
