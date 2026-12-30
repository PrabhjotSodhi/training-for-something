import { useCallback, useEffect, useState } from "react";
import { getJson, postJson } from "../http";
import { useBack } from "../ui/Reach";
import { Sheet } from "../ui/Sheet";
import { Switch } from "../ui/Switch";
import { Toast } from "../ui/Toast";
import { TownFinder } from "./TownFinder";
import type { Profile } from "./types";
import "./profile.css";
import { ChevronRight } from "lucide-react";
import { Icon } from "../ui/Icon";

/** The rows of the Settings "You" group: first name, birth year, sex, town and the weather switch. */
export function You() {
  const [profile, setProfile] = useState<Profile>();
  const [name, setName] = useState("");
  const [year, setYear] = useState("");
  const [finding, setFinding] = useState(false);
  const [toast, setToast] = useState<string>();
  const [failed, setFailed] = useState(false);
  const hideToast = useCallback(() => setToast(undefined), []);

  const load = useCallback(() => {
    setFailed(false);
    getJson<Profile>("/api/profile").then((saved) => {
      setProfile(saved);
      setName(saved.first_name ?? "");
      setYear(String(saved.birth_year ?? ""));
    }, () => setFailed(true));
  }, []);
  const back = useBack();
  // Only a failed read runs again, so a name half typed stays.
  useEffect(() => { if (!profile) load(); }, [load, back]);

  // The same rows as a loaded group, so the card keeps its shape and says what is missing.
  if (!profile) {
    return (
      <>
        {["First name", "Birth year", "Sex", "Town", "Weather"].map((label) => (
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
    setProfile({ ...profile!, ...change });
    postJson<Profile>("/api/profile", { ...profile, ...change }).then(
      (saved) => {
        setProfile(saved);
        setName(saved.first_name ?? "");
        setYear(String(saved.birth_year ?? ""));
        setToast(message);
      },
      (reason: Error) => {
        setProfile(profile);
        setToast(`Not saved: ${reason.message}`);
      },
    );
  }

  function saveYear() {
    const typed = year.trim() ? Number(year) : null;
    if (typed === profile!.birth_year) return;
    if (typed === null || (typed >= 1900 && typed <= new Date().getFullYear())) return save({ birth_year: typed });
    setYear(String(profile!.birth_year ?? ""));
    setToast("Not saved: use a year like 1990");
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
      <label className="row">
        <span className="row-label">Birth year</span>
        <input
          className="profile-field you-name"
          value={year}
          placeholder="Add the year"
          inputMode="numeric"
          autoComplete="bday-year"
          maxLength={4}
          onChange={(event) => setYear(event.target.value.replace(/\D/g, ""))}
          onBlur={saveYear}
          onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
        />
      </label>
      <label className="row">
        <span className="row-label">Sex</span>
        <select
          className="profile-field you-name you-sex"
          value={profile.reference_sex ?? ""}
          onChange={(event) => save({ reference_sex: (event.target.value || null) as Profile["reference_sex"] })}
        >
          <option value="">Not set</option>
          <option value="female">Female</option>
          <option value="male">Male</option>
        </select>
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
          <Switch on={profile.weather} labelledBy="you-weather" disabled={!hasTown}
            onToggle={() => save({ weather: !profile.weather }, profile.weather ? "Weather off" : "Weather on")} />
        </span>
      </div>
      <Sheet open={finding} title="Your town" onClose={() => setFinding(false)}>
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
