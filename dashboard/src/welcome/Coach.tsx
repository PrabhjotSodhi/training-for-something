import { useEffect, useState } from "react";
import type { components } from "../api";
import { getJson, postJson } from "../http";
import { SuggestionCard } from "../suggestions/SuggestionCard";
import type { Suggestion } from "../suggestions/types";
import type { PlanRun, WelcomeInfo } from "./types";

type Connections = components["schemas"]["Settings"];

const POLL_MS = 3000;

/** A command or message with a Copy button. If the copy fails, the text stays on screen to copy by hand. */
function CopyLine({ label, text, shown, after }: { label: string; text: string; shown?: string; after: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  function copy() {
    const write = navigator.clipboard?.writeText(text) ?? Promise.reject();
    write.then(
      () => {
        setState("copied");
        setTimeout(() => setState("idle"), 2000);
      },
      () => setState("failed"),
    );
  }
  return (
    <div className="welcome-copy">
      <div className="welcome-copy-row">
        <code>{shown ?? text}</code>
        <button type="button" onClick={copy}>{state === "copied" ? "Copied" : label}</button>
      </div>
      <p className="welcome-caption" role="status">
        {state === "copied" ? after : state === "failed" ? `Copy this by hand: ${text}` : ""}
      </p>
    </div>
  );
}

function Dot({ on }: { on: boolean }) {
  return <span className={on ? "welcome-dot on" : "welcome-dot"} aria-hidden="true" />;
}

function since(timestamp: string) {
  const hours = Math.floor((Date.now() - Date.parse(timestamp)) / 3600000);
  return hours < 1 ? "Data in the last hour" : hours < 24 ? `Data ${hours} h ago` : `Data ${Math.floor(hours / 24)} d ago`;
}

/** Step 4: the apps TFS reads, with the setup command to connect more. */
export function Apps({ info }: { info?: WelcomeInfo }) {
  const [data, setData] = useState<Connections>();
  useEffect(() => {
    getJson<Connections>("/api/settings?check_tools=false").then(setData, () => undefined);
  }, []);
  const apps = data?.apps.filter((app) => app.connected) ?? [];
  return (
    <>
      {data && (
        <ul className="welcome-list">
          {apps.length ? apps.map((app) => (
            <li key={app.label}>
              <span>{app.label}</span>
              <span><Dot on={!!app.last_received_at} />{app.last_received_at ? since(app.last_received_at) : "Waiting for first data"}</span>
            </li>
          )) : <li><span>No apps connected yet</span></li>}
        </ul>
      )}
      <h3 className="welcome-subtitle">Connect more apps</h3>
      {info && (
        <CopyLine label="Copy" text={info.setup_command} shown="python -m tfs setup"
          after="Copied. Paste it into PowerShell or Terminal on this computer." />
      )}
    </>
  );
}

/** Step 5: the AI tools, then a first week planned in the background or a message to paste. */
export function Coach({ info, onDone }: { info?: WelcomeInfo; onDone: () => void }) {
  const [tools, setTools] = useState<Connections["tools"]>();
  const [run, setRun] = useState<number>();
  const [status, setStatus] = useState<PlanRun>();
  const [misses, setMisses] = useState(0);
  const [suggestion, setSuggestion] = useState<Suggestion>();
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    getJson<Connections>("/api/settings").then((data) => setTools(data.tools), () => undefined);
  }, []);

  useEffect(() => {
    if (run === undefined || status?.status === "ready" || status?.status === "failed") return;
    const timer = setTimeout(() => {
      // A failed check asks again on the next tick.
      getJson<PlanRun>(`/api/welcome/plan/${run}`).then(setStatus, () => setMisses((n) => n + 1));
    }, status || misses ? POLL_MS : 0);
    return () => clearTimeout(timer);
  }, [run, status, misses]);

  useEffect(() => {
    if (status?.status !== "ready") return;
    getJson<Suggestion[]>("/api/proposals").then(
      (open) => setSuggestion(open.find((item) => item.id === run)),
      () => undefined,
    );
  }, [status, run]);

  async function build() {
    setStarting(true);
    try {
      const started = await postJson<{ run: number }>("/api/welcome/plan");
      setStatus(undefined);
      setRun(started.run);
    } catch (reason) {
      setStatus({ status: "failed", message: (reason as Error).message });
    } finally {
      setStarting(false);
    }
  }

  const connected = tools?.filter((tool) => tool.status === "Connected") ?? [];
  const pasteInto = connected[0]?.label ?? "your AI tool";
  const fallback = info && (
    <>
      <CopyLine label="Copy first plan message" text={info.plan_message}
        after={`Copied. Paste it into ${pasteInto}.`} />
      {!connected.length && (
        <>
          <h3 className="welcome-subtitle">Connect an AI tool</h3>
          <CopyLine label="Copy" text={info.setup_command} shown="python -m tfs setup"
            after="Copied. Paste it into PowerShell or Terminal on this computer." />
        </>
      )}
    </>
  );

  return (
    <>
      {tools && (
        <ul className="welcome-list">
          {connected.length ? connected.map((tool) => (
            <li key={tool.label}><span>{tool.label}</span><span><Dot on />Connected</span></li>
          )) : <li><span>No AI tool connected yet</span></li>}
        </ul>
      )}
      {info?.planner && run === undefined && status?.status !== "failed" && (
        <div className="welcome-actions">
          <button type="button" className="welcome-primary" disabled={starting} onClick={build}>
            Build your first plan
          </button>
        </div>
      )}
      {run !== undefined && (!status || status.status === "running") && (
        <div className="welcome-progress" role="status">
          <div className="welcome-progress-bar"><span /></div>
          <p>{info?.planner} is planning your first week. This can take up to ten minutes.</p>
          <p className="welcome-caption">You can open your Overview now. The plan waits there for your Save.</p>
        </div>
      )}
      {status?.status === "failed" && (
        <p className="welcome-error" role="alert">{status.message} You can ask for the plan in your AI tool instead.</p>
      )}
      {suggestion && (
        <div className="welcome-suggestion">
          <SuggestionCard suggestion={suggestion} onSaved={onDone} onGone={() => setSuggestion(undefined)} />
        </div>
      )}
      {info && (!info.planner || status?.status === "failed") && fallback}
      <div className="welcome-actions">
        <button type="button" className="welcome-secondary" onClick={onDone}>Open Overview</button>
      </div>
    </>
  );
}
