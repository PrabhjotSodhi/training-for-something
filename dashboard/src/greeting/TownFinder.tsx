import { useState, type FormEvent } from "react";
import { postJson } from "../http";
import type { Town } from "./types";
import "./profile.css";

/** Search Open-Meteo for the typed town once, on tap, and let the person pick a match. */
export function TownFinder({ onPick }: { onPick: (town: Town) => void }) {
  const [text, setText] = useState("");
  const [towns, setTowns] = useState<Town[]>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function find(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      setTowns(await postJson<Town[]>("/api/profile/find-town", { town: text.trim() }));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="town-finder">
      <form className="town-search" onSubmit={find}>
        <input
          className="profile-field"
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Town or city"
          aria-label="Town or city"
          autoComplete="address-level2"
          maxLength={120}
        />
        <button className="profile-button primary" disabled={busy || !text.trim()}>
          {busy ? "Finding…" : "Find my town"}
        </button>
      </form>
      <p className="profile-note">TFS sends only the town you type to Open-Meteo, a free weather service.</p>
      {error && <p className="profile-note" role="alert">{error}</p>}
      {towns && !towns.length && (
        <p className="profile-note" role="status">
          No town found. Check the spelling, or add the country, like Hamilton, New Zealand.
        </p>
      )}
      {towns && towns.length > 0 && (
        <ul className="town-results">
          {towns.map((town) => (
            <li key={`${town.place} ${town.latitude} ${town.longitude}`}>
              <button type="button" onClick={() => onPick(town)}>
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                  <path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11Z" />
                  <circle cx="12" cy="10" r="2.3" />
                </svg>
                {town.place}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
