import { useState, type FormEvent } from "react";
import { postJson } from "../http";
import type { Town } from "./types";
import "./profile.css";
import { Spinner } from "../ui/Spinner";
import { MapPin, Search } from "lucide-react";
import { Icon } from "../ui/Icon";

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
        <div className="log-field profile-field">
          <input
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="Town or city"
            aria-label="Town or city"
            autoComplete="address-level2"
            maxLength={120}
          />
          <button className="log-round log-send" aria-label="Find my town" disabled={busy || !text.trim()} aria-busy={busy}>
            {busy ? <Spinner /> : <Icon of={Search} size={20} />}
          </button>
        </div>
      </form>
      <p className="profile-note">
        TFS sends the town you type to Open-Meteo, a free weather service. With weather on, it sends a rounded position once an hour.
      </p>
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
                <Icon of={MapPin} size={20} />
                {town.place}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
