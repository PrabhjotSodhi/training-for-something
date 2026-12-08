import { useEffect, useState, type ReactNode } from "react";
import type { components } from "./api";
import { You } from "./greeting/You";
import { getJson, postJson } from "./http";
import { AppLogo, connectedFirst } from "./ui/AppLogo";
import { ConnectSheet } from "./welcome/Apps";
import "./settings.css";
import "./welcome/welcome.css";

type Connections = components["schemas"]["Settings"];
type Appearance = "system" | "light" | "dark";
declare global {
  interface Window { setAppearance(choice: Appearance): void }
}

const youNote = "Weather by Open-Meteo.com, town names by GeoNames.";

function Group({ title, children, note }: { title: string; children: ReactNode; note?: string }) {
  return (
    <section className={`settings-group group-${title.split(" ")[0].toLowerCase()}`}>
      <h2 className="card-title">{title}</h2>
      <div className="card settings-rows">{children}</div>
      {note && <p className="card-note">{note}</p>}
    </section>
  );
}

function Row({ label, tile, children }: { label: string; tile?: ReactNode; children: ReactNode }) {
  return <div className="settings-row"><span className="row-label">{tile}{label}</span><span>{children}</span></div>;
}

function PhoneRow({ phone }: { phone: components["schemas"]["PairedPhone"] }) {
  const [device, os] = phone.device?.split(" · ") ?? [];
  const android = device?.startsWith("Android ");
  const kind = android ? "Android" : device ?? "Phone";
  const date = phone.paired_at && new Date(phone.paired_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const value = [android ? device : os, date && `Paired ${date}`].filter(Boolean).join(" · ");
  const tile = <span className="logo-tile" aria-hidden="true">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
      <rect x="6" y="2" width="12" height="20" rx="3" /><path d="M10 18.5h4" />
    </svg>
  </span>;
  return <Row label={kind} tile={tile}>{value || "Paired"}</Row>;
}

function StatusDot({ active }: { active: boolean }) {
  return <span className={active ? "status-dot active" : "status-dot"} aria-hidden="true" />;
}

/** An app or AI tool with its state under its name. A tap opens its connect sheet. */
function ConnectRow({ label, state, active, onOpen }: { label: string; state: string; active: boolean; onOpen: () => void }) {
  return (
    <button type="button" className="settings-connect" onClick={onOpen}>
      <AppLogo label={label} />
      <span className="settings-connect-text">
        <span className="settings-connect-name">{label}</span>
        <span className="settings-connect-state"><StatusDot active={active} />{state}</span>
      </span>
      <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="m9 5 7 7-7 7" />
      </svg>
    </button>
  );
}

const plateColours = ["orange", "blue", "green", "purple"] as const;
type PlateColour = (typeof plateColours)[number];

/** Plate colour swatches. The goal's colour shows until one is picked, and a pick stays across goals. */
function PlateColours() {
  const [colour, setColour] = useState<PlateColour>();
  useEffect(() => {
    getJson<{ colour: PlateColour }>("/api/profile/plate-colour").then((saved) => {
      setColour(saved.colour);
      document.documentElement.dataset.goal = saved.colour;
    }, () => undefined);
  }, []);
  const pick = (choice: PlateColour) => {
    setColour(choice);
    document.documentElement.dataset.goal = choice;
    postJson("/api/profile/plate-colour", { colour: choice }).catch(() => undefined);
  };
  return (
    <span className="plate-colours" role="radiogroup" aria-label="Plate colour">
      {plateColours.map((choice) => (
        <button key={choice} type="button" role="radio" aria-checked={choice === colour}
          aria-label={choice[0].toUpperCase() + choice.slice(1)} data-colour={choice} onClick={() => pick(choice)} />
      ))}
    </span>
  );
}

function arrival(timestamp: string) {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(timestamp)) / 60000));
  if (minutes < 1) return "Last data just now";
  if (minutes < 60) return `Last data ${minutes} min ago`;
  if (minutes < 1440) return `Last data ${Math.floor(minutes / 60)} h ago`;
  const days = Math.floor(minutes / 1440);
  return `Last data ${days} ${days === 1 ? "day" : "days"} ago`;
}

export function Settings() {
  const [appearance, setChoice] = useState(document.documentElement.dataset.appearance);
  const [data, setData] = useState<Connections>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      for (const url of ["/api/settings?check_tools=false", "/api/settings"]) {
        const response = await fetch(url, { signal: controller.signal, cache: "no-store" });
        if (!response.ok) throw new Error(`TFS answered ${response.status}`);
        setData(await response.json());
      }
    }
    load().catch((reason: Error) => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, []);
  const [open, setOpen] = useState<string>();
  const closeSheet = () => {
    setOpen(undefined);
    getJson<Connections>("/api/settings?check_tools=false").then(
      (fresh) => setData((current) => current && { ...current, apps: fresh.apps }),
      () => undefined,
    );
  };

  return (
    <div className="settings">
      <header className="settings-title">
        <a className="round-link" href="#" aria-label="Back to Overview">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="m15 5-7 7 7 7" />
          </svg>
        </a>
        <h1>Settings</h1>
      </header>
      <div className="settings-groups">
        <Group title="You" note={youNote}>
          <You />
        </Group>
        <Group title="Appearance">
          <Row label="Theme">
            <span className="appearance-control" role="group" aria-label="Theme">
              {(["system", "light", "dark"] as const).map(choice =>
                <button key={choice} aria-pressed={choice === appearance} onClick={() => {
                  window.setAppearance(choice);
                  setChoice(choice);
                }}>{choice[0].toUpperCase() + choice.slice(1)}</button>
              )}
            </span>
          </Row>
          <Row label="Plate colour">
            <PlateColours />
          </Row>
        </Group>
        {error && <p className="error" role="alert">The page cannot reach TFS: {error}</p>}
        {data && <>
          <Group title="Apps">
            {connectedFirst(data.apps, app => app.connected).map(app => <ConnectRow key={app.name} label={app.label}
              active={app.connected && !!app.last_received_at} onOpen={() => setOpen(app.name)}
              state={app.connected ? app.last_received_at ? arrival(app.last_received_at) : "Waiting for first data" : "Not connected"} />)}
          </Group>
          <Group title="AI tools">
            {connectedFirst(data.tools, tool => tool.status === "Connected").map(tool => <ConnectRow key={tool.label} label={tool.label}
              active={tool.status === "Connected"} onOpen={() => setOpen(tool.label)}
              state={tool.status ?? (error ? "Check failed" : "Checking…")} />)}
          </Group>
          <ConnectSheet app={data.apps.find(app => app.name === open)} tool={data.tools.find(tool => tool.label === open)}
            onClose={closeSheet} onToolConnected={connected => setData({
              ...data, tools: data.tools.map(tool => tool.label === connected.label ? { ...tool, status: "Connected" } : tool),
            })} />
          <Group title="Phones" note="To remove all phones, run python -m tfs phones forget.">
            {data.phones.length
              ? data.phones.map((phone, index) => <PhoneRow key={index} phone={phone} />)
              : <Row label="Home Wi-Fi">None</Row>}
          </Group>
          <Group title="About" note={data.auto_update ? "To turn off automatic updates, run python -m tfs update --auto off." : "To turn on automatic updates, run python -m tfs update --auto on."}>
            <Row label="Version">TFS {data.version}</Row>
            <Row label="Automatic updates">{data.auto_update ? "On" : "Off"}</Row>
          </Group>
        </>}
      </div>
    </div>
  );
}
