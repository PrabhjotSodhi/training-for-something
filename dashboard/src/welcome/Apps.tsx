import { useEffect, useState, type FormEvent } from "react";
import type { components } from "../api";
import { getJson, HttpError, postJson, SLOW_MS } from "../http";
import { AppLogo, connectedFirst } from "../ui/AppLogo";
import { Notice } from "../ui/Notice";
import { Sheet } from "../ui/Sheet";
import { Confirm } from "../ui/Confirm";
import { Spinner } from "../ui/Spinner";

type Connections = components["schemas"]["Settings"];
type App = components["schemas"]["AppStatus"];
type Tool = components["schemas"]["ToolStatus"];

const POLL_MS = 3000;
const away = "Connect apps on this computer's TFS page. Your phone cannot start a connection.";

const appState = (app: App) =>
  app.connected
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
  if (app) return app.way === "phone" ? <PhoneSheet app={app} onClose={onClose} /> : <AppSheet app={app} onClose={onClose} />;
  if (tool) return <ToolSheet tool={tool} onClose={onClose} onConnected={() => onToolConnected(tool)} />;
  return null;
}

function problem(reason: unknown) {
  if (reason instanceof HttpError && reason.status === 404) return away;
  return reason instanceof Error ? reason.message : String(reason);
}

export type PhoneLink = { link: string; qr: string };

/** A phone app: TFS shows a code, the phone opens the steps and adds the automations. */
function PhoneSheet({ app, onClose }: { app: App; onClose: () => void }) {
  const [phone, setPhone] = useState<PhoneLink>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function pair() {
    setBusy(true);
    setError("");
    try {
      setPhone(await postJson<PhoneLink>(`/api/apps/${app.name}/pair`));
    } catch (reason) {
      setError(problem(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open title={app.label} onClose={onClose}>
      {app.last_received_at ? (
        <p className="welcome-sheet-state">Connected. {app.label} sends new data as it arrives.</p>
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
      ) : (
        <>
          <p className="welcome-sheet-state">{app.label} sends your Apple Health data from your iPhone to TFS. You need {app.label} Premium on your iPhone.</p>
          {error && <Notice>{error}</Notice>}
          <button type="button" className="button primary welcome-connect-button" disabled={busy} aria-busy={busy} onClick={pair}>
            {busy && <Spinner />}
            {busy ? "Making your code…" : "Pair iPhone"}
          </button>
        </>
      )}
    </Sheet>
  );
}

function AppSheet({ app, onClose }: { app: App; onClose: () => void }) {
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
    <Sheet open title={app.label} onClose={onClose}>
      {notice ? (
        <>
          <Notice>{notice}</Notice>
          <div className="food-actions">
            <button type="button" className="button primary" onClick={onClose}>Done</button>
          </div>
        </>
      ) : app.connected ? (
        <>
          <p className="welcome-sheet-state">{appState(app)}</p>
          {error && <Notice>{error}</Notice>}
          {canConnect && (
            <div className="food-actions">
              <button type="button" className="button" onClick={() => setLeaving(true)}>Disconnect</button>
              <Confirm open={leaving} title={`Disconnect ${app.label}?`}
                body="Your data stays in TFS."
                action="Disconnect" busy={busy ? "Disconnecting…" : undefined} onConfirm={disconnect} onCancel={() => setLeaving(false)} />
            </div>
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
          {app.way === "file" && <p className="card-note">Then import it in a terminal: python -m tfs import, then the file's path.</p>}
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
    <Sheet open title={tool.label} onClose={onClose}>
      {tool.status === "Connected" ? (
        <p className="welcome-sheet-state">Connected. {tool.label} can read your TFS data and suggest changes.</p>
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
