import { colours } from "../../cards/Plate";
import type { Stat } from "./facts";

const FONT = '"Plus Jakarta Sans", sans-serif';

/** Draw the share card as a 1080 × 1920 story image in the plate's colours and save it. */
export async function saveCard(stats: Stat[], goal: string | null, colour: keyof typeof colours) {
  await document.fonts.ready;
  const [deep, accent, neighbour] = colours[colour];
  const canvas = document.createElement("canvas");
  canvas.width = 1080;
  canvas.height = 1920;
  const g = canvas.getContext("2d")!;

  g.fillStyle = deep;
  g.fillRect(0, 0, 1080, 1920);
  for (const [x, y, r, c] of [[900, 260, 1100, accent], [0, 1920, 1200, neighbour]] as const) {
    const glow = g.createRadialGradient(x, y, 0, x, y, r);
    glow.addColorStop(0, c);
    glow.addColorStop(1, "transparent");
    g.fillStyle = glow;
    g.fillRect(0, 0, 1080, 1920);
  }
  g.fillStyle = "rgb(0 0 0 / 0.18)";
  g.fillRect(0, 0, 1080, 1920);

  g.fillStyle = "rgb(255 255 255 / 0.85)";
  g.font = `400 36px ${FONT}`;
  g.fillText("Training For Something", 96, 160);
  g.fillStyle = "#fff";
  g.font = `700 260px ${FONT}`;
  g.fillText("2026", 84, 440);

  stats.forEach((stat, i) => {
    const x = 96 + (i % 2) * 460;
    const y = 700 + Math.floor(i / 2) * 270;
    g.fillStyle = "#fff";
    g.font = `700 104px ${FONT}`;
    g.fillText(stat.value, x, y);
    g.fillStyle = "rgb(255 255 255 / 0.85)";
    g.font = `400 40px ${FONT}`;
    g.fillText(stat.label, x, y + 64);
  });

  if (goal) {
    const y = 1640;
    g.fillStyle = "rgb(255 255 255 / 0.25)";
    g.fillRect(96, y, 888, 8);
    g.fillStyle = "#fff";
    g.fillRect(96, y, 133, 8);
    g.beginPath();
    g.arc(229, y + 4, 18, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "rgb(255 255 255 / 0.85)";
    g.font = `400 36px ${FONT}`;
    g.fillText(`Next: ${goal}`, 96, y + 80);
  }

  const link = document.createElement("a");
  link.download = "tfs-2026-recap.png";
  link.href = canvas.toDataURL("image/png");
  link.click();
}
