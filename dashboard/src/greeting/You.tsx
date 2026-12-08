import { useCallback, useEffect, useState } from "react";
import { getJson, postJson } from "../http";
import { Sheet } from "../ui/Sheet";
import { Toast } from "../ui/Toast";
import { TownFinder } from "./TownFinder";
import type { Profile } from "./types";
import "./profile.css";
import { ChevronRight } from "lucide-react";
import { Icon } from "../ui/Icon";

/** The rows of the Settings "You" group: first name, town and the weather switch. */
export function You() {
  const [profile, setProfile] = useState<Profile>();
  const [name, setName] = useState("");
  const [finding, setFinding] = useState(false);
  const [toast, setToast] = useState<string>();
  const [failed, setFailed] = useState(false);
  const hideToast = useCallback(() => setToast(undefined), []);

  const load = useCallback(() => {
    setFailed(false);
    getJson<Profile>("/api/profile").then((saved) => {
      setProfile(saved);
      setName(saved.first_name ?? "");
    }, () => setFailed(true));
  }, []);
  useEffect(load, [load]);

  // The same three rows as a loaded group, so the card keeps its shape and says what is missing.
  if (!profile) {
    return (
      <>
        {["First name", "Town", "Weather"].map((label) => (
          <div className="row" key={label}>
            <span className="row-label">{label}</span>
            <span>{failed ? "Not loaded" : "Loading…"}</span>
          </div>
        ))}
        {failed && <button type="button" className="row you-reload" onClick={load}>Load again</button>}
      </>
    );
  }

  function save(change: Partial<Profile>, message = "Saved") {
    postJson<Profile>("/api/profile", { ...profile, ...change }).then(
      (saved) => {
        setProfile(saved);
        setName(saved.first_name ?? "");
        setToast(message);
      },
      (reason: Error) => setToast(`Not saved: ${reason.message}`),
    );
  }

  const hasTown = profile.latitude !== null;
  return (
    <>
      <label className="row">
        <span className="row-label">First name</span>
        <input
          className="profile-field you-name"
          value={name}
          placeholder="Add your name"
          autoComplete="given-name"
          maxLength={40}
          onChange={(event) => setName(event.target.value)}
          onBlur={() => name.trim() !== (profile.first_name ?? "") && save({ first_name: name })}
          onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
        />
      </label>
      <div className="row">
        <span className="row-label">Town</span>
        <button type="button" className="you-town" onClick={() => setFinding(true)}>
          {profile.place?.split(",")[0] ?? "Add your town"}
          <Icon of={ChevronRight} />
        </button>
      </div>
      <div className="row">
        <span className="row-label" id="you-weather">Weather</span>
        <span className="you-weather">
          {!hasTown && <span>Add your town first</span>}
          <button
            type="button"
            role="switch"
            className="you-switch"
            aria-checked={profile.weather}
            aria-labelledby="you-weather"
            disabled={!hasTown}
            onClick={() => save({ weather: !profile.weather }, profile.weather ? "Weather off" : "Weather on")}
          />
        </span>
      </div>
      <Sheet open={finding} title="Your town" onClose={() => setFinding(false)}>
        <p className="you-sheet-copy">
          Your town shows sunrise and sunset on the Overview. TFS works them out on this computer. With weather on, TFS
          sends your town's rounded position to Open-Meteo once an hour.
        </p>
        <TownFinder
          onPick={(town) => {
            setFinding(false);
            save(town);
          }}
        />
        {hasTown && (
          <button
            type="button"
            className="button you-remove"
            onClick={() => {
              setFinding(false);
              save({ place: null, latitude: null, longitude: null, weather: false }, "Town removed");
            }}
          >
            Remove {profile.place?.split(",")[0]}
          </button>
        )}
      </Sheet>
      <Toast message={toast} onDone={hideToast} />
    </>
  );
}
