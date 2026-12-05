import { useState, type FormEvent, type ReactNode } from "react";
import { postJson } from "../http";
import type { Colour } from "./types";

type Tile = { type: string; colour: Colour; name: string; value: string; unit: string; icon: ReactNode };

const stroke = { fill: "none", stroke: "currentColor", strokeWidth: 1.7, strokeLinecap: "round", strokeLinejoin: "round" } as const;

export const tiles: Tile[] = [
  { type: "Race", colour: "orange", name: "Harbour 10K", value: "50", unit: "min",
    icon: <path {...stroke} d="M5 21V4m0 0h11l-2 4 2 4H5" /> },
  { type: "Strength", colour: "purple", name: "100 kg squat", value: "100", unit: "kg",
    icon: <path {...stroke} d="M3 9v6M6 7v10M18 7v10M21 9v6M6 12h12" /> },
  { type: "Hyrox", colour: "orange", name: "Hyrox Open", value: "90", unit: "min",
    icon: <path {...stroke} d="M13 3 5 13h6l-1 8 8-10h-6l1-8Z" /> },
  { type: "Triathlon", colour: "blue", name: "Sprint triathlon", value: "80", unit: "min",
    icon: <path {...stroke} d="M3 16c1.5-1.3 3-1.3 4.5 0s3 1.3 4.5 0 3-1.3 4.5 0 3 1.3 4.5 0M3 11c1.5-1.3 3-1.3 4.5 0s3 1.3 4.5 0 3-1.3 4.5 0 3 1.3 4.5 0" /> },
  { type: "Physique", colour: "purple", name: "Summer shape", value: "15", unit: "% body fat",
    icon: <path {...stroke} d="M12 7a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Zm-6 2 6 1 6-1m-6 1v5m0 0-3 6m3-6 3 6" /> },
  { type: "Weight", colour: "blue", name: "Reach 75 kg", value: "75", unit: "kg",
    icon: <><rect {...stroke} x="4" y="4" width="16" height="16" rx="4" /><path {...stroke} d="M9 10a4 4 0 0 1 6 0l-2 2" /></> },
  { type: "Health", colour: "green", name: "Fitter by spring", value: "8000", unit: "steps a day",
    icon: <path {...stroke} d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10Z" /> },
];

const daysTo = (date: string) =>
  Math.round((new Date(`${date}T00:00`).getTime() - new Date(new Date().toDateString()).getTime()) / 86400000);

/** Goal tiles, the goal's name, date and optional target, and a live preview of the plate's road. */
export function Goal({ onColour, onSaved }: { onColour: (colour: Colour) => void; onSaved: () => void }) {
  const [tile, setTile] = useState<Tile>();
  const [name, setName] = useState("");
  const [date, setDate] = useState("");
  const [value, setValue] = useState("");
  const [unit, setUnit] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  function pick(next: Tile) {
    setTile(next);
    onColour(next.colour);
    setError("");
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!tile) return;
    setSaving(true);
    setError("");
    const target = value.trim() && unit.trim() ? { value: Number(value), unit } : {};
    try {
      await postJson("/api/welcome/goal", { type: tile.type, name, date, colour: tile.colour, ...target });
      onSaved();
    } catch (reason) {
      setError((reason as Error).message);
      setSaving(false);
    }
  }

  const days = date ? daysTo(date) : undefined;
  return (
    <form className="welcome-goal" onSubmit={save}>
      <div className="welcome-tiles" role="radiogroup" aria-label="Goal type">
        {tiles.map((option) => (
          <button
            key={option.type}
            type="button"
            role="radio"
            aria-checked={tile === option}
            className={`welcome-tile tile-${option.colour}`}
            onClick={() => pick(option)}
          >
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">{option.icon}</svg>
            {option.type}
          </button>
        ))}
      </div>
      {tile && (
        <div className="welcome-fields">
          <label>
            <span>Goal name</span>
            <input className="welcome-field" value={name} required maxLength={80} placeholder={tile.name}
              onChange={(event) => setName(event.target.value)} />
          </label>
          <label>
            <span>Date</span>
            <input className="welcome-field" type="date" value={date} required
              onChange={(event) => setDate(event.target.value)} />
          </label>
          <div className="welcome-target">
            <label>
              <span>Target, if you have one</span>
              <input className="welcome-field" type="number" step="any" inputMode="decimal" value={value}
                placeholder={tile.value} onChange={(event) => setValue(event.target.value)} />
            </label>
            <label>
              <span>Unit</span>
              <input className="welcome-field" value={unit} maxLength={20} placeholder={tile.unit}
                onChange={(event) => setUnit(event.target.value)} />
            </label>
          </div>
          <div className="welcome-road" aria-hidden="true">
            <div className="welcome-road-top">
              <b>{name.trim() || tile.name}</b>
              {date && new Date(`${date}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}
            </div>
            <div className="welcome-road-line" />
            <div className="welcome-road-bottom">
              <span>Today</span>
              {days !== undefined && days > 0 && <span>{days} {days === 1 ? "day" : "days"} to go</span>}
            </div>
          </div>
          {error && <p className="welcome-error" role="alert">{error}</p>}
        </div>
      )}
      <div className="welcome-actions">
        <button className="welcome-primary" disabled={!tile || !name.trim() || !date || saving}>
          {saving ? "Saving…" : "Save goal"}
        </button>
      </div>
    </form>
  );
}
