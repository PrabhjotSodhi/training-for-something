import { useEffect, useState, type ReactNode } from "react";
import type { components } from "./api";
import { colours as plateMesh, PlateShell, type PlateProps } from "./cards/Plate";
import { You } from "./greeting/You";
import { hasNotifications, Notifications } from "./nav/Notifications";
import { getJson, HttpError, onThisComputer, postJson, SLOW_MS, WAIT_MS } from "./http";
import { LoadError, useBack } from "./ui/Reach";
import { AppLogo, connectedFirst } from "./ui/AppLogo";
import { Sheet } from "./ui/Sheet";
import { arrival, StatusDot } from "./ui/StatusDot";
import { Switch } from "./ui/Switch";
import { Toast } from "./ui/Toast";
import { ConnectSheet, importing, TailscaleSteps, type PhoneLink } from "./welcome/Apps";
import "./settings.css";
import "./welcome/welcome.css";
import { ArrowUpRight, ChevronRight, Laptop, Smartphone } from "lucide-react";
import { Confirm } from "./ui/Confirm";
import { Icon } from "./ui/Icon";
import { useGlide } from "./ui/glide";
import { installed } from "./whats-new/WhatsNew";

type Connections = components["schemas"]["Settings"];
type Appearance = "system" | "light" | "dark";
declare global {
  interface Window { setAppearance(choice: Appearance): void }
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={`settings-group group-${title.split(" ")[0].toLowerCase()}`}>
      <h2 className="card-title">{title}</h2>
      <div className="card settings-rows">{children}</div>
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className="row"><span className="row-label">{label}</span><span>{children}</span></div>;
}

/** A phone or computer that opens TFS. A tap opens its name. */
function DeviceRow({ name, detail, computer, onOpen }: { name: string; detail: string; computer?: boolean; onOpen: () => void }) {
  return (
    <button type="button" className="row" onClick={onOpen}>
      <span className="logo-tile" aria-hidden="true"><Icon of={computer ? Laptop : Smartphone} size={20} /></span>
      <span className="row-text">
        <span>{name}</span>
        <span>{detail}</span>
      </span>
      <Icon of={ChevronRight} />
    </button>
  );
}

type Phone = components["schemas"]["PairedPhone"];

function describePhone(phone: Phone) {
  const [device, os] = phone.device?.split(" · ") ?? [];
  const android = device?.startsWith("Android ");
  const kind = android ? "Android" : device ?? "Phone";
  const date = phone.paired_at && new Date(phone.paired_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const detail = [android ? device : os, date ? `Paired ${date}` : "Paired"].filter(Boolean).join(" · ");
  return { name: phone.name ?? kind, detail };
}

type Device = components["schemas"]["TailscaleDevice"];
const systems: Record<string, string> = { windows: "Windows", linux: "Linux", android: "Android" };

const isPhone = (device: Device) => device.os === "iOS" || device.os === "android";
const describeDevice = (device: Device) =>
  [device.os && (systems[device.os] ?? device.os), arrival(device.last_seen_at, "Last seen")].filter(Boolean).join(" · ");

type Renaming = { url: string; name: string; device?: Device };

/** One device: its name to change, and on the computer a way to remove it. */
function DeviceSheet({ of, onSaved, onRemove, onClose }: { of?: Renaming; onSaved: () => void; onRemove: (device: Device) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  useEffect(() => {
    if (!of) return;
    setName(of.name);
    setError(undefined);
  }, [of]);
  const save = () => {
    setBusy(true);
    postJson(`${of!.url}/rename`, { name }).then(onSaved, (reason: Error) => setError(`Not saved: ${reason.message}`)).finally(() => setBusy(false));
  };
  return (
    <Sheet open={!!of} title="Device" onClose={onClose}>
      <form className="device-form" onSubmit={(event) => {
        event.preventDefault();
        save();
      }}>
        <label className="device-name">
          <span>Name</span>
          <input className="profile-field" value={name} maxLength={40} autoComplete="off" onChange={(event) => setName(event.target.value)} />
        </label>
        <p className="profile-note" role={error && "alert"}>{error ?? "Leave it empty to use the device’s own name."}</p>
        <div className="food-actions">
          {onThisComputer && of?.device && <button type="button" className="button settings-danger" onClick={() => onRemove(of.device!)}>Remove</button>}
          <button type="submit" className="button primary" disabled={busy || name.trim() === of?.name}>Save</button>
        </div>
      </form>
    </Sheet>
  );
}

/** The phone's address to open: the Tailscale address, or a one-time Wi-Fi code. */
function PairPhoneSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [phone, setPhone] = useState<PhoneLink>();
  useEffect(() => {
    if (open) setPhone(undefined);
  }, [open]);
  return (
    <Sheet open={open} title="Pair a phone" onClose={onClose}>
      {phone ? (
        <div className="welcome-pair">
          <img className="welcome-qr" src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(phone.qr)}`} alt={`Code for ${phone.link}`} />
          {new URL(phone.link).hostname.endsWith(".ts.net") ? <>
            <p className="pair-address">{phone.link}</p>
            <ol className="welcome-steps-list">
              <li>Turn on <a href="https://tailscale.com/download" target="_blank" rel="noopener noreferrer">Tailscale</a> on your phone.</li>
              <li>Open this address on your phone. Scan the code with your camera, or type it.</li>
              <li>Add TFS to your Home Screen: Share in Safari, or the menu in Chrome.</li>
            </ol>
          </> : (
            <ol className="welcome-steps-list">
              <li>Scan the code with your phone camera. Your phone must be on this Wi-Fi. The code works once, for 10 minutes.</li>
              <li>Add TFS to your Home Screen: Share in Safari, or the menu in Chrome.</li>
            </ol>
          )}
        </div>
      ) : <TailscaleSteps active={open} onReady={() => postJson<PhoneLink>("/api/phones/pair").then(setPhone)} />}
    </Sheet>
  );
}

/** An app or AI tool with its state under its name. A tap opens its connect sheet. */
function ConnectRow({ label, state, active, quiet, onOpen }: { label: string; state: string; active: boolean; quiet?: boolean; onOpen: () => void }) {
  return (
    <button type="button" className="row" onClick={onOpen}>
      <AppLogo label={label} />
      <span className="row-text">
        <span>{label}</span>
        <span><StatusDot active={active} quiet={quiet} />{state}</span>
      </span>
      <Icon of={ChevronRight} />
    </button>
  );
}

const plateColours = ["orange", "blue", "green", "purple"] as const;
type PlateColour = (typeof plateColours)[number];
const named = (word: string) => word[0].toUpperCase() + word.slice(1);

/** The person's own plate, small: goal, forecast and road in the picked colour. */
function PlatePreview({ plate, colour }: { plate?: PlateProps["data"]; colour: PlateColour }) {
  const forecast = plate?.forecast;
  const progress = plate?.week && plate.weeks ? (plate.week / plate.weeks) * 100 : 0;
  return (
    <div className="plate-preview" aria-hidden="true">
      <PlateShell colour={colour}>
        <div className="plate-preview-goal">{plate?.goal ?? "Your goal"}</div>
        <div className="plate-hero">
          {forecast ? <>{forecast.low}<span> to </span>{forecast.high}</> : "No forecast yet"}
        </div>
        {plate && (
          <div className="plate-road">
            <div className="plate-line">
              <span className="plate-line-fill" style={{ width: `${progress}%` }} />
              {plate.week && <span className="plate-dot" style={{ left: `${progress}%` }} />}
              <span className="plate-end" />
            </div>
          </div>
        )}
      </PlateShell>
    </div>
  );
}

/** Theme and plate colour over a live copy of the person's plate. The goal's colour shows until one is picked, and a pick stays across goals. */
const THEMES = ["system", "light", "dark"] as const;

function AppearancePicker({ appearance, onTheme }: { appearance?: string; onTheme: (choice: Appearance) => void }) {
  const [colour, setColour] = useState<PlateColour>();
  const [plate, setPlate] = useState<PlateProps["data"]>();
  const themes = useGlide<HTMLSpanElement>(THEMES.indexOf((appearance ?? "system") as Appearance));
  useEffect(() => {
    getJson<{ colour: PlateColour }>("/api/profile/plate-colour").then((saved) => {
      setColour(saved.colour);
      document.documentElement.dataset.goal = saved.colour;
    }, () => undefined);
    getJson<{ plate: PlateProps | null }>("/api/overview").then((overview) => setPlate(overview.plate?.data), () => undefined);
  }, []);
  const pick = (choice: PlateColour) => {
    setColour(choice);
    document.documentElement.dataset.goal = choice;
    postJson("/api/profile/plate-colour", { colour: choice }).catch(() => undefined);
  };
  return (
    <>
      {colour && <PlatePreview plate={plate} colour={colour} />}
      <div className="row">
        <span className="row-label" id="theme-label">Theme</span>
        <span ref={themes} className="metric-ranges" role="radiogroup" aria-labelledby="theme-label">
          <span className="glider" />
          {THEMES.map((choice) => (
            <button key={choice} data-glide type="button" role="radio"
              aria-checked={choice === (appearance ?? "system")} onClick={() => onTheme(choice)}>
              {named(choice)}
            </button>
          ))}
        </span>
      </div>
      <div className="row">
        <span className="row-label" id="plate-label">Plate colour</span>
        <span className="plate-swatches" role="radiogroup" aria-labelledby="plate-label">
          {plateColours.map((choice) => {
            const [deep, goal] = plateMesh[choice];
            return (
              <button key={choice} type="button" role="radio" aria-checked={choice === colour} aria-label={named(choice)}
                className="plate-swatch" onClick={() => pick(choice)}>
                <span style={{ background: `radial-gradient(circle at 70% 25%, ${goal}, ${deep} 75%)` }} />
              </button>
            );
          })}
        </span>
      </div>
    </>
  );
}

function LinkRow({ label, href, children }: { label: string; href: string; children: ReactNode }) {
  return (
    <a className="row settings-link" href={href} target="_blank" rel="noreferrer">
      <span className="row-label">{label}</span>
      <span>
        {children}
        <Icon of={ArrowUpRight} />
      </span>
    </a>
  );
}

// The phone's copy of the dashboard has no routes for these, so the computer's screen is the only place they work.
const failure = (reason: Error) => reason instanceof HttpError && reason.status === 404 ? "Only on this computer" : `Not saved: ${reason.message}`;

export function Settings() {
  const [appearance, setChoice] = useState(document.documentElement.dataset.appearance);
  const [data, setData] = useState<Connections>();
  const [error, setError] = useState<Error>();
  const back = useBack();
  // An app can send data while this page is open, so coming back to the window reads it again.
  const [loads, setLoads] = useState(0);
  useEffect(() => {
    const again = () => document.visibilityState === "visible" && setLoads((count) => count + 1);
    window.addEventListener("focus", again);
    document.addEventListener("visibilitychange", again);
    return () => {
      window.removeEventListener("focus", again);
      document.removeEventListener("visibilitychange", again);
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      // The quick read holds the last known tool states and is only for the first draw. Later reads keep the page as it is until the full answer comes.
      for (const url of loads ? ["/api/settings"] : ["/api/settings?check_tools=false", "/api/settings"]) {
        setData(await getJson<Connections>(url, { signal: controller.signal, cache: "no-store" }, url.endsWith("false") ? WAIT_MS : SLOW_MS));
        setError(undefined);
      }
    }
    load().catch((reason: Error) => {
      if (!controller.signal.aborted) setError(reason);
    });
    return () => controller.abort();
  }, [loads, back]);
  const [open, setOpen] = useState<string>();
  const [toast, setToast] = useState<string>();
  const [forgetting, setForgetting] = useState(false);
  const [pairing, setPairing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<Device>();
  const [renaming, setRenaming] = useState<Renaming>();
  /** The switch moves at once, and goes back if TFS refuses. */
  const toggle = (url: string, name: "auto_update" | "start_at_sign_in", on: boolean) => {
    const set = (value: boolean) => setData((current) => current && { ...current, [name]: value });
    set(on);
    postJson<{ on: boolean }>(url, { on }).then((saved) => set(saved.on), (reason: Error) => {
      set(!on);
      setToast(failure(reason));
    });
  };
  const forgetPhones = () => {
    setBusy(true);
    postJson("/api/phones/forget").then(
      () => {
        setData((current) => current && { ...current, phones: [] });
        setForgetting(false);
      },
      (reason: Error) => setToast(failure(reason)),
    ).finally(() => setBusy(false));
  };
  const removeDevice = (device: Device) => {
    setBusy(true);
    postJson(`/api/devices/${encodeURIComponent(device.node_id)}/remove`).then(
      () => setData((current) => current && {
        ...current, devices: current.devices.filter((each) => each.node_id !== device.node_id),
      }),
      (reason: Error) => setToast(failure(reason)),
    ).finally(() => {
      setBusy(false);
      setRemoving(undefined);
    });
  };
  /** Read everything but the tool states, which take longer. */
  const readAgain = () => getJson<Connections>("/api/settings?check_tools=false").then(
    (fresh) => setData((current) => current && { ...fresh, tools: current.tools }),
    () => undefined,
  );
  const closeSheet = () => {
    setOpen(undefined);
    readAgain();
  };
  const watching = data?.apps.some((app) => importing(app) || (app.way === "file" && app.name === open));
  useEffect(() => {
    if (!watching) return;
    const timer = window.setInterval(readAgain, 1500);
    return () => clearInterval(timer);
  }, [watching]);

  return (
    <div className="settings">
      <header className="settings-title">
        <h1>Settings</h1>
      </header>
      <LoadError error={error} data={!!data} />
      <div className="grid settings-groups">
        <div className="settings-column">
          <Group title="You">
            <You />
          </Group>
          {data && <>
            <Group title="Apps">
              {connectedFirst(data.apps, app => app.connected).map(app => <ConnectRow key={app.name} label={app.label}
                active={app.connected && !!app.last_received_at} quiet={app.quiet} onOpen={() => setOpen(app.name)}
                state={importing(app) ? "Importing" : app.connected ? app.last_received_at ? arrival(app.last_received_at) : "Waiting for first data" : "Not connected"} />)}
            </Group>
            <Group title="Devices">
              {data.devices.map((device) => <DeviceRow key={device.node_id} name={device.name} detail={describeDevice(device)} computer={!isPhone(device)}
                onOpen={() => setRenaming({ url: `/api/devices/${encodeURIComponent(device.node_id)}`, name: device.name, device })} />)}
              {data.phones.map((phone) => <DeviceRow key={phone.id} {...describePhone(phone)}
                onOpen={() => setRenaming({ url: `/api/phones/${phone.id}`, name: describePhone(phone).name })} />)}
              {!data.devices.length && !data.phones.length && <Row label="Phones">None yet</Row>}
              {onThisComputer ? (
                <button type="button" className="row" onClick={() => setPairing(true)}>
                  <span className="row-label">Pair a phone</span>
                  <Icon of={ChevronRight} />
                </button>
              ) : <Row label="Pair a phone">Only on this computer</Row>}
              {!installed() && <div className="row settings-home-screen">
                <span className="row-text">
                  <span>Add to Home Screen</span>
                  <span>Recommended: Share in Safari, menu in Chrome</span>
                </span>
              </div>}
              {data.phones.length > 0
                && <button type="button" className="row settings-danger" onClick={() => setForgetting(true)}>Forget all phones</button>}
            </Group>
            <Group title="About">
              <Row label="Version">TFS {data.version}</Row>
              <div className="row">
                <span className="row-label" id="auto-update">Automatic updates</span>
                <Switch on={data.auto_update} labelledBy="auto-update"
                  onToggle={() => toggle("/api/settings/auto-update", "auto_update", !data.auto_update)} />
              </div>
              {onThisComputer && data.start_at_sign_in != null && <div className="row">
                <span className="row-label" id="start-at-sign-in">Start TFS when I sign in</span>
                <Switch on={data.start_at_sign_in} labelledBy="start-at-sign-in"
                  onToggle={() => toggle("/api/settings/start-at-sign-in", "start_at_sign_in", !data.start_at_sign_in)} />
              </div>}
              <LinkRow label="Weather data" href="https://open-meteo.com/">Open-Meteo</LinkRow>
              <LinkRow label="Town names" href="https://www.geonames.org/">GeoNames</LinkRow>
            </Group>
          </>}
        </div>
        <div className="settings-column">
          <Group title="Appearance">
            <AppearancePicker appearance={appearance} onTheme={(choice) => {
              window.setAppearance(choice);
              setChoice(choice);
            }} />
          </Group>
          {hasNotifications && <Group title="Notifications">
            <Notifications onToast={setToast} />
          </Group>}
          {data && <Group title="AI tools">
            {connectedFirst(data.tools, tool => tool.status === "Connected").map(tool => <ConnectRow key={tool.label} label={tool.label}
              active={tool.status === "Connected"} onOpen={() => setOpen(tool.label)}
              state={tool.status ?? (error ? "Check failed" : "Checking…")} />)}
          </Group>}
        </div>
      </div>
      {data && <>
        <ConnectSheet app={data.apps.find(app => app.name === open)} tool={data.tools.find(tool => tool.label === open)}
          onClose={closeSheet} onToolConnected={connected => setData({
            ...data, tools: data.tools.map(tool => tool.label === connected.label ? { ...tool, status: "Connected" } : tool),
          })} />
        <PairPhoneSheet open={pairing} onClose={() => {
          setPairing(false);
          setLoads((count) => count + 1);
        }} />
        <DeviceSheet of={renaming} onClose={() => setRenaming(undefined)}
          onSaved={() => {
            setRenaming(undefined);
            readAgain();
          }}
          onRemove={(device) => {
            setRenaming(undefined);
            setRemoving(device);
          }} />
        <Confirm open={!!removing} title={`Remove ${removing?.name ?? "this device"}?`}
          body="It can't open TFS again, even on Tailscale."
          action="Remove" busy={busy ? "Removing…" : undefined}
          onConfirm={() => removing && removeDevice(removing)} onCancel={() => setRemoving(undefined)} />
        <Confirm open={forgetting} title="Forget all phones?"
          body="Every paired phone loses access to TFS. You can pair a phone again here."
          action="Forget all" busy={busy ? "Forgetting…" : undefined}
          onConfirm={forgetPhones} onCancel={() => setForgetting(false)} />
      </>}
      <Toast message={toast} onDone={() => setToast(undefined)} />
    </div>
  );
}
