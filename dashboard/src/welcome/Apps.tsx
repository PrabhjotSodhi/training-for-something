import { Fragment, useEffect, useState, type FormEvent } from "react";
import { ArrowRight, Check } from "lucide-react";
import type { components } from "../api";
import { ICONS } from "../body/BodyTiles";
import { GROUPS, METRICS } from "../body/groups";
import { getJson, HttpError, onThisComputer, postBody, postJson, SLOW_MS } from "../http";
import { icons } from "../today/Tiles";
import { AppLogo, connectedFirst } from "../ui/AppLogo";
import { Notice } from "../ui/Notice";
import { Sheet } from "../ui/Sheet";
import { Confirm } from "../ui/Confirm";
import { Icon } from "../ui/Icon";
import { dayName } from "../ui/Period";
import { Spinner } from "../ui/Spinner";
import { arrival, StatusDot } from "../ui/StatusDot";
import { UploadButton } from "../ui/UploadButton";

type Connections = components["schemas"]["Settings"];
type App = components["schemas"]["AppStatus"];
type Tool = components["schemas"]["ToolStatus"];

const POLL_MS = 3000;
const away = "Connect apps on this computer's TFS page. Your phone cannot start a connection.";

/** An export file is on its way in. */
export const importing = (app: App) => ["copying", "reading"].includes(app.file_import?.state ?? "");

const appState = (app: App) =>
  importing(app) ? "Importing" : app.connected
    ? app.last_received_at ? "Connected" : `Waiting for ${app.label} data`
    : { key: "Add your API key", sign_in: "Signs in on this computer", phone: "Needs the iPhone app", file: "Export from your iPhone" }[app.way];

const toolState = (tool: Tool) =>
  tool.status === "Connected" ? "Connected" : tool.status === "Not installed" ? "Not on this computer" : tool.status ? "Not connected" : "Checking…";

/** Start the slow tool check while the person chooses a goal. Poll apps only on their step. */
export function useConnections(started: boolean, polling: boolean) {
  const [data, setData] = useState<Connections>();
  const [tools, setTools] = useState<Tool[]>();
  const [toolsFailed, setToolsFailed] = useState(false);
  const [appsFailed, setAppsFailed] = useState(false);

  useEffect(() => {
    if (!started) return;
    let stop = false;
    getJson<Connections>("/api/settings", {}, SLOW_MS).then((full) => {
      if (stop) return;
      setTools(full.tools);
      setData((current) => current ?? full);
    }, () => { if (!stop) setToolsFailed(true); });
    return () => { stop = true; };
  }, [started]);

  useEffect(() => {
    if (!started) return;
    let stop = false;
    let timer = 0;
    const read = () =>
      getJson<Connections>("/api/settings?check_tools=false").then(
        (fresh) => { if (!stop) setData(fresh); },
        () => { if (!stop) setAppsFailed(true); },
      ).finally(() => {
        if (!stop && polling) timer = window.setTimeout(read, POLL_MS);
      });
    read();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [started, polling]);

  return { data, tools, setTools, toolsFailed, appsFailed };
}

export function Apps({ connections, showTools }: {
  connections: ReturnType<typeof useConnections>;
  showTools: boolean;
}) {
  const [open, setOpen] = useState<string>();
  const { data, tools, setTools, toolsFailed } = connections;
  if (!data) return toolsFailed && connections.appsFailed ? <Notice>Connections unavailable</Notice> : <Spinner />;
  const toolList = tools ?? data.tools;
  const app = showTools ? undefined : data.apps.find((item) => item.name === open);
  const tool = showTools ? toolList.find((item) => item.label === open) : undefined;
  return (
    <div className="welcome-apps">
      {showTools && toolsFailed && !tools && <Notice>Tool status unavailable</Notice>}
      {showTools ? (
        <ul className="welcome-grid">
          {connectedFirst(toolList, (item) => item.status === "Connected").map((item) => (
            <li key={item.label}>
              <button type="button" disabled={!item.status} className={`welcome-app${item.status === "Connected" ? " on" : ""}`} onClick={() => setOpen(item.label)}>
                <AppLogo label={item.label} />
                <span className="welcome-app-name">{item.label}</span>
                <span className="welcome-app-state">{toolsFailed && !item.status ? "Unavailable" : toolState(item)}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <ul className="welcome-grid">
          {connectedFirst(data.apps, (item) => item.connected).map((item) => (
            <li key={item.name}>
              <button type="button" className={`welcome-app${item.connected ? " on" : ""}`} onClick={() => setOpen(item.name)}>
                <AppLogo label={item.label} />
                <span className="welcome-app-name">{item.label}</span>
                <span className="welcome-app-state">{appState(item)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <ConnectSheet app={app} tool={tool} onClose={() => setOpen(undefined)} onToolConnected={(connected) =>
        setTools(toolList.map((item) => (item.label === connected.label ? { ...item, status: "Connected" } : item)))} />
    </div>
  );
}

type ConnectProps = { app?: App; tool?: Tool; onClose: () => void; onToolConnected: (tool: Tool) => void };

/** The sheet that connects one app or AI tool. Tool checks are cached for a minute, so callers trust onToolConnected. */
export function ConnectSheet({ app, tool, onClose, onToolConnected }: ConnectProps) {
  if (app?.way === "phone") return <PhoneSheet app={app} onClose={onClose} />;
  if (app?.way === "file") return <FileSheet app={app} onClose={onClose} />;
  if (app) return <AppSheet app={app} onClose={onClose} />;
  if (tool) return <ToolSheet tool={tool} onClose={onClose} onConnected={() => onToolConnected(tool)} />;
  return null;
}

function problem(reason: unknown) {
  if (reason instanceof HttpError && reason.status === 404) return away;
  return reason instanceof Error ? reason.message : String(reason);
}

/** What an app can send, named and ordered as on the Body and Training tabs. */
const SENDS = [
  { name: "Workouts", icon: icons.lift, metrics: ["workouts"] },
  ...GROUPS.map(([name, metrics]) => ({ name, icon: ICONS[METRICS[metrics[0]].icon], metrics })),
  { name: "Food", icon: icons.fork, metrics: ["dietary_energy", "protein", "carbohydrates", "fat"] },
];

type Sent = Record<string, string>;

/** The last day an app sent each kind of data. Undefined for a moment on a connected app, so its sheet can rise at its full height. */
function useSent({ name, last_received_at: last }: App) {
  const [sent, setSent] = useState<Sent | undefined>(last ? undefined : {});
  useEffect(() => {
    if (!last) return;
    // A slow or failed read does not hold the sheet back.
    const late = window.setTimeout(() => setSent((now) => now ?? {}), 300);
    getJson<Sent>(`/api/body/apps/${name}`).then(setSent, () => undefined);
    return () => clearTimeout(late);
  }, [name, last]);
  return sent;
}

/** What a connected app or AI tool's cover sheet shows: its logo, how fresh it is, then what it sends and when each last came. */
function Connected({ label, app, sent }: { label: string; app?: App; sent?: Sent }) {
  const last = app?.last_received_at;
  const today = new Date().toLocaleDateString("en-CA");
  const rows = SENDS.flatMap(({ name, icon, metrics }) => {
    const day = metrics.flatMap((metric) => sent?.[metric] ?? []).sort().at(-1);
    return day ? [{ name, icon, day }] : [];
  });
  return (
    <>
      <div className="connected">
        <AppLogo label={label} />
        <p className="connected-name" aria-hidden="true">{label}</p>
        <p className="connected-state" role="status">
          <StatusDot active={!app || !!last} quiet={app?.quiet} />
          {!app ? "Connected" : last ? arrival(last) : "Waiting for first data"}
        </p>
      </div>
      {rows.length > 0 && (
        <div className="card connected-rows">
          {rows.map(({ name, icon, day }) => (
            <div key={name} className="row">
              <span className="row-label"><Icon of={icon} />{name}</span>
              <span>{dayName(day, today)}</span>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

export type PhoneLink = { link: string; qr: string };

type PhoneAccess = {
  step: "install" | "sign_in" | "turn_on" | "approve" | "port_taken" | "ready";
  link: string | null;
  command: string | null;
  home_wifi: boolean;
};

const DONE = { install: 0, sign_in: 1, turn_on: 2, approve: 2, port_taken: 2, ready: 3 };

/** The Tailscale steps left before a phone reaches TFS. TFS checks each one, and calls onReady after the last. */
export function TailscaleSteps({ active = true, onReady }: { active?: boolean; onReady: () => Promise<void> }) {
  const [access, setAccess] = useState<PhoneAccess>();
  const [turningOn, setTurningOn] = useState(false);
  const [unread, setUnread] = useState("");
  const [error, setError] = useState("");
  const [pairing, setPairing] = useState(false);

  function pair() {
    setError("");
    setPairing(true);
    onReady().catch((reason) => setError(problem(reason))).finally(() => setPairing(false));
  }

  useEffect(() => {
    if (!active) {
      setTurningOn(false);
      setError("");
      return;
    }
    let stop = false;
    let timer = 0;
    const check = () =>
      (turningOn ? postJson<PhoneAccess>("/api/phones/tailscale") : getJson<PhoneAccess>("/api/phones/tailscale", {}, SLOW_MS)).then(
        (now) => {
          if (stop) return;
          setAccess(now);
          setUnread("");
          if (now.step === "ready") pair();
          // Tailscale asks for approval first, so the same press tries again until it is given.
          else if (turningOn && now.step !== "approve") setTurningOn(false);
          else if (now.step !== "turn_on") timer = window.setTimeout(check, POLL_MS);
        },
        (reason) => {
          if (stop) return;
          (turningOn ? setError : setUnread)(problem(reason));
          setTurningOn(false);
          if (!turningOn) timer = window.setTimeout(check, POLL_MS);
        },
      );
    check();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [active, turningOn]);

  const notice = error || unread;
  if (!access || access.step === "ready") return notice ? <Notice>{notice}</Notice> : <Spinner />;
  const { step, link, command, home_wifi } = access;
  const steps = [
    <>Install <a href="https://tailscale.com/download" target="_blank" rel="noopener noreferrer">Tailscale</a> on this computer.</>,
    "Open Tailscale and sign in.",
    step === "approve" ? "Approve phone access in Tailscale."
      : step === "port_taken" ? "Run this in a terminal to use another port."
      : "Turn on phone access.",
  ];
  return (
    <>
      <ol className="welcome-steps-list">
        {steps.map((text, at) => (
          <li key={at} aria-current={at === DONE[step] ? "step" : undefined}>
            {text}{at < DONE[step] && <> <Icon of={Check} label="Done" /></>}
          </li>
        ))}
      </ol>
      {command && (
        <>
          <p className="pair-address">{command}</p>
          <Notice>Another service uses port 443 in Tailscale. TFS did not change it.</Notice>
        </>
      )}
      {notice && <Notice>{notice}</Notice>}
      {step === "turn_on" ? (
        <button type="button" className="button primary welcome-connect-button" disabled={turningOn} aria-busy={turningOn}
          onClick={() => {
            setError("");
            setTurningOn(true);
          }}>
          {turningOn && <Spinner />}
          {turningOn ? "Turning on…" : "Turn on"}
        </button>
      ) : (
        <p className="welcome-sheet-state" role="status"><Spinner />Waiting for {step === "approve" ? "your approval" : "Tailscale"}</p>
      )}
      {link && <a className="button primary welcome-connect-button" href={link} target="_blank" rel="noopener noreferrer">Approve</a>}
      {home_wifi && <button type="button" className="button welcome-connect-button" disabled={pairing} aria-busy={pairing} onClick={pair}>
        {pairing && <Spinner />}Use home Wi-Fi
      </button>}
    </>
  );
}

/** A phone app: TFS shows a code, the phone opens the steps and adds the automations. */
function PhoneSheet({ app, onClose }: { app: App; onClose: () => void }) {
  const sent = useSent(app);
  const [phone, setPhone] = useState<PhoneLink>();
  const [pairing, setPairing] = useState(false);

  return (
    <Sheet open={!!sent} cover={!!app.last_received_at} title={app.label} onClose={onClose}>
      {app.last_received_at ? (
        <Connected label={app.label} app={app} sent={sent} />
      ) : phone ? (
        <div className="welcome-pair">
          <img className="welcome-qr" src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(phone.qr)}`} alt={`Code for ${phone.link}`} />
          <ol className="welcome-steps-list">
            <li>Scan the code with your iPhone camera. {new URL(phone.link).hostname.endsWith(".ts.net") ? "Turn on Tailscale on your iPhone." : "Your iPhone must be on this Wi-Fi."}</li>
            <li>Tap Add automation on your iPhone, once for health metrics and once for workouts.</li>
            <li>Export your history in {app.label}. This sheet shows Connected when it arrives.</li>
          </ol>
          <p className="welcome-sheet-state" role="status">Waiting for {app.label} data</p>
        </div>
      ) : pairing ? (
        <TailscaleSteps onReady={() => postJson<PhoneLink>(`/api/apps/${app.name}/pair`).then(setPhone)} />
      ) : (
        <>
          <p className="welcome-sheet-state">{app.label} sends your Apple Health data from your iPhone to TFS. You need {app.label} Premium on your iPhone.</p>
          <button type="button" className="button primary welcome-connect-button" onClick={() => setPairing(true)}>Pair iPhone</button>
        </>
      )}
    </Sheet>
  );
}

const monthName = (month: string) =>
  new Date(`${month}-01T12:00`).toLocaleDateString(undefined, { month: "long", year: "numeric" });

/** A step such as "Health > Your picture > Export", with an arrow before each tap that stays on its line. */
const taps = (step: string) =>
  step.split(" > ").map((tap, at) => <Fragment key={tap}>{at > 0 && " "}<span>{at > 0 && <Icon of={ArrowRight} label="then" />}{tap}</span></Fragment>);

/** The finished import the person has already read. */
let read = "";

/** An app that comes in as an export file. The server keeps the progress, so closing the sheet loses nothing. */
function FileSheet({ app, onClose }: { app: App; onClose: () => void }) {
  const [sending, setSending] = useState<"yes" | "sent">();
  const [error, setError] = useState("");
  const sent = useSent(app);
  const file = app.file_import;
  const done = file?.state === "done" && read !== JSON.stringify(file);
  const steps = onThisComputer ? app.steps : [`${app.steps[0]} > Save to Files`];
  // Callers read the app again every few seconds. The first read after a send knows how far it got.
  useEffect(() => setSending((now) => (now === "sent" ? undefined : now)), [app]);

  async function send(picked: File) {
    setSending("yes");
    setError("");
    read = "";
    try {
      await postBody(`/api/apps/${app.name}/import?file=${encodeURIComponent(picked.name)}`, picked);
      setSending("sent");
    } catch (reason) {
      setError(problem(reason));
      setSending(undefined);
    }
  }

  const percent = file?.state === "copying" ? file.percent ?? 0 : 0;
  const refused = error || (file?.state === "failed" && file.message);
  const idle = !sending && file?.state !== "reading" && file?.state !== "copying" && (!done || !!refused);
  function close() {
    if (done) read = JSON.stringify(file);
    onClose();
  }

  return (
    <Sheet open={!!sent} cover={app.connected && idle} title={app.label} onClose={close}>
      {file?.state === "reading" ? (
        <>
          <p className="welcome-sheet-state" role="status"><Spinner />{file.month ? `Reading ${monthName(file.month)}` : "Reading the file"}</p>
          <p className="card-note">You can close this. It finishes in the background.</p>
        </>
      ) : sending || file?.state === "copying" ? (
        <>
          <p className="welcome-sheet-state" role="status"><Spinner />Copying {percent}%</p>
          <div className="step-progress welcome-import" role="progressbar" aria-label="Copying" aria-valuenow={percent}>
            <span style={{ width: `${percent}%` }} />
          </div>
          <p className="card-note">You can close this. Keep TFS open until the file is copied.</p>
        </>
      ) : done && !refused ? (
        <>
          <Notice done>{`${file.stored!.toLocaleString()} records stored${file.rejected ? `, ${file.rejected.toLocaleString()} rejected` : ""}`}</Notice>
          <button type="button" className="button primary welcome-connect-button" onClick={close}>Sounds good</button>
        </>
      ) : (
        <>
          {app.connected ? <Connected label={app.label} app={app} sent={sent} /> : (
            <ol className="welcome-steps-list">
              {steps.map((step) => <li key={step}>{taps(step)}</li>)}
            </ol>
          )}
          {refused && <Notice>{refused}</Notice>}
          <UploadButton accept=".zip,.xml" className={`button welcome-connect-button${app.connected ? "" : " primary"}`} onFile={send}>
            {app.connected ? "Add a newer export" : "Choose export file"}
          </UploadButton>
        </>
      )}
    </Sheet>
  );
}

function AppSheet({ app, onClose }: { app: App; onClose: () => void }) {
  const sent = useSent(app);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [leaving, setLeaving] = useState(false);
  const [notice, setNotice] = useState("");

  async function disconnect() {
    setBusy(true);
    setError("");
    try {
      const done = await postJson<{ notice?: string | null }>(`/api/apps/${app.name}/disconnect`);
      setLeaving(false);
      if (done.notice) setNotice(done.notice);
      else onClose();
    } catch (reason) {
      setLeaving(false);
      setError(problem(reason));
    } finally {
      setBusy(false);
    }
  }

  async function connect(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await postJson(`/api/apps/${app.name}/connect`, { answers });
      onClose();
    } catch (reason) {
      setError(problem(reason));
    } finally {
      setBusy(false);
    }
  }

  const canConnect = app.way === "key" || app.way === "sign_in";
  return (
    <Sheet open={!!sent} cover={app.connected && !notice} title={app.label} onClose={onClose}>
      {notice ? (
        <>
          <Notice>{notice}</Notice>
          <div className="food-actions">
            <button type="button" className="button primary" onClick={onClose}>Done</button>
          </div>
        </>
      ) : app.connected ? (
        <>
          <Connected label={app.label} app={app} sent={sent} />
          {error && <Notice>{error}</Notice>}
          {canConnect && (
            <>
              <button type="button" className="connected-leave" onClick={() => setLeaving(true)}>Disconnect</button>
              <Confirm open={leaving} title={`Disconnect ${app.label}?`}
                body="Your data stays in TFS."
                action="Disconnect" busy={busy ? "Disconnecting…" : undefined} onConfirm={disconnect} onCancel={() => setLeaving(false)} />
            </>
          )}
        </>
      ) : (
        <form className="welcome-connect" onSubmit={connect}>
          <ol className="welcome-steps-list">
            {app.steps.map((step) => <li key={step}>{step.split("\n")[0]}</li>)}
          </ol>
          {app.opens && (
            <a className="welcome-link" href={app.opens} target="_blank" rel="noopener noreferrer">
              Open {new URL(app.opens).hostname.replace(/^www\./, "")}
            </a>
          )}
          {app.asks.map((ask) => (
            <label key={ask.key} className="field welcome-ask">
              <span>{ask.label}</span>
              <input type={ask.secret ? "password" : "text"} autoComplete="off" required value={answers[ask.key] ?? ""}
                onChange={(event) => setAnswers({ ...answers, [ask.key]: event.target.value })} />
            </label>
          ))}
          {app.way === "sign_in" && <p className="card-note">Connect opens {app.label} in your browser to sign in.</p>}
          {error && <Notice>{error}</Notice>}
          {canConnect && (
            <button className="button primary welcome-connect-button" disabled={busy} aria-busy={busy}>
              {busy && <Spinner />}
              {busy ? (app.way === "sign_in" ? "Waiting for sign-in…" : "Connecting…") : "Connect"}
            </button>
          )}
        </form>
      )}
    </Sheet>
  );
}

function ToolSheet({ tool, onClose, onConnected }: { tool: Tool; onClose: () => void; onConnected: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function connect() {
    setBusy(true);
    setError("");
    try {
      await postJson(`/api/tools/${encodeURIComponent(tool.label)}/connect`);
      onConnected();
      onClose();
    } catch (reason) {
      setError(problem(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open cover={tool.status === "Connected"} title={tool.label} onClose={onClose}>
      {tool.status === "Connected" ? (
        <Connected label={tool.label} />
      ) : tool.status === "Not installed" ? (
        <p className="welcome-sheet-state">Install {tool.label} on this computer first, then come back here.</p>
      ) : (
        <>
          <p className="welcome-sheet-state">TFS connects to {tool.label} and checks the connection. Planning starts when you choose Build my week.</p>
          {error && <Notice>{error}</Notice>}
          <button type="button" className="button primary welcome-connect-button" disabled={busy} aria-busy={busy} onClick={connect}>
            {busy && <Spinner />}
            {busy ? `Connecting to ${tool.label}…` : "Connect"}
          </button>
        </>
      )}
    </Sheet>
  );
}
