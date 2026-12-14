import { Download } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { getJson } from "../http";
import { Icon } from "../ui/Icon";
import { Chevron } from "../ui/MonthGrid";
import { Notice } from "../ui/Notice";
import { Sheet } from "../ui/Sheet";
import { Spinner } from "../ui/Spinner";
import { description, paint, stories, type Recap, type Story } from "./recapArt";
import "./recap.css";

function Viewer({ cards, through }: { cards: Story[]; through: string }) {
  const [index, setIndex] = useState(0);
  const canvas = useRef<HTMLCanvasElement>(null);
  const swipe = useRef<number | undefined>(undefined);
  const card = cards[index];
  const move = (step: number) => setIndex((i) => Math.min(cards.length - 1, Math.max(0, i + step)));

  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (dialog.open && (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
        event.preventDefault();
        move(event.key === "ArrowLeft" ? -1 : 1);
      }
    };
    const dialog = canvas.current!.closest("dialog")!;
    // Disabling an end arrow can move focus out of the dialog.
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [cards.length]);

  useEffect(() => {
    const target = canvas.current!;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    let frame: number;
    let start: number | undefined;
    const draw = (now: number) => {
      start ??= now;
      const t = reduced.matches ? 1 : Math.min(1, (now - start) / 840);
      paint(target, card, through, t);
      if (t < 1) frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [card, through]);

  function save() {
    // Always save the final frame, even during the count up.
    const target = canvas.current!;
    paint(target, card, through, 1);
    const link = document.createElement("a");
    link.download = through.slice(0, 4) + "-" + card.title.toLowerCase().replaceAll(" ", "-") + ".png";
    link.href = target.toDataURL("image/png");
    link.click();
  }

  return (
    <div className="recap">
      <canvas ref={canvas} width={1080} height={1350} role="img" aria-label={description(card)}
        onPointerDown={(event) => {
          if (!event.isPrimary) return;
          swipe.current = event.clientX;
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerCancel={() => { swipe.current = undefined; }}
        onPointerUp={(event) => {
          if (!event.isPrimary || swipe.current == null) return;
          const distance = event.clientX - swipe.current;
          swipe.current = undefined;
          if (Math.abs(distance) >= 40) move(distance < 0 ? 1 : -1);
        }} />
      <div className="recap-actions">
        <button className="metric-arrow" type="button" aria-label="Previous card" disabled={!index} onClick={() => move(-1)}>
          <Chevron />
        </button>
        <button className="button primary" type="button" onClick={save}>
          <Icon of={Download} />Save image
        </button>
        <button className="metric-arrow" type="button" aria-label="Next card" disabled={index === cards.length - 1} onClick={() => move(1)}>
          <Chevron next />
        </button>
      </div>
      <output className="card-note" aria-label={card.title}>{index + 1} / {cards.length}</output>
    </div>
  );
}

/** Open the calendar year of the latest workout in the list. */
export function YearRecap({ year }: { year: string }) {
  const [open, setOpen] = useState(false);
  const [result, setResult] = useState<{ through: string; cards: Story[] }>();
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!open) return;
    const abort = new AbortController();
    getJson<Recap>("/api/training/recap?year=" + year, { signal: abort.signal }).then(
      (data) => setResult({ through: data.through, cards: stories(data) }),
      () => { if (!abort.signal.aborted) setError(true); },
    );
    return () => abort.abort();
  }, [open, year]);

  return (
    <>
      <button className="button text" type="button" aria-haspopup="dialog" onClick={() => {
        setError(false);
        setResult(undefined);
        setOpen(true);
      }}>Recap</button>
      <Sheet open={open} onClose={() => setOpen(false)} title={year + " recap"}>
        {error ? <Notice>Recap unavailable</Notice> : !result ? <Spinner /> :
          result.cards.length ? <Viewer {...result} /> : <div className="card-note">No workouts</div>}
      </Sheet>
    </>
  );
}
