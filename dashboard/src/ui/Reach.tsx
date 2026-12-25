import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CircleAlert } from "lucide-react";
import offlinePage from "../../offline.html?raw";
import { clock } from "../greeting/Greeting";
import { getJson, onCopy, Unreachable, WAIT_MS } from "../http";
import { Empty } from "./Empty";
import { dayLabel } from "./MonthGrid";
import "./offline.css";

// The service worker's page and this screen share one file, so their words and icon always match.
const screen = new DOMParser().parseFromString(offlinePage, "text/html").querySelector(".offline")!.innerHTML;

type Report = (error: Unreachable, covers: boolean) => () => void;
const ReachContext = createContext<{ back: number; report: Report; synced?: number }>({ back: 0, report: () => () => undefined });

/** Goes up each time TFS answers again. Loads that depend on it read again in place, so nothing typed is lost. */
export const useBack = () => useContext(ReachContext).back;

/** Watches failed loads. Covers the whole app while a page has nothing to show, and keeps checking for TFS. */
export function Reach({ children }: { children: ReactNode }) {
  const [lost, setLost] = useState<{ covers: boolean }[]>([]);
  const [stopped, setStopped] = useState(false);
  const [back, setBack] = useState(0);
  // The oldest saved answer on the open page.
  const [copy, setCopy] = useState<{ page: string; at: number }>();
  const trying = useRef(false);
  const checked = useRef(-Infinity);

  const report = useCallback<Report>((error, covers) => {
    const entry = { covers };
    setStopped(error.stopped);
    setLost((entries) => [...entries, entry]);
    return () => setLost((entries) => entries.filter((each) => each !== entry));
  }, []);

  const retry = useCallback(async () => {
    if (trying.current) return;
    trying.current = true;
    const error = await getJson("/ping").catch((reason) => reason);
    trying.current = false;
    // Any answer from TFS itself counts, even a refusal.
    if (error instanceof Unreachable) setStopped(error.stopped);
    else setBack((count) => count + 1);
  }, []);

  const check = useCallback(() => {
    // iOS drops open requests when it suspends the app, so a first failure gets one check straight away.
    if (performance.now() - checked.current <= WAIT_MS) return;
    checked.current = performance.now();
    void retry();
  }, [retry]);

  useEffect(() => onCopy((at) => {
    if (at === undefined) {
      setCopy(undefined);
      return void retry();
    }
    setCopy((shown) => (shown?.page === location.hash && shown.at <= at ? shown : { page: location.hash, at }));
    check();
  }), [check, retry]);

  const waiting = lost.length > 0 || !!copy;
  useEffect(() => {
    if (!waiting) return;
    check();
    const visible = () => { if (document.visibilityState === "visible") void retry(); };
    const timer = setInterval(visible, WAIT_MS);
    document.addEventListener("visibilitychange", visible);
    window.addEventListener("online", retry);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visible);
      window.removeEventListener("online", retry);
    };
  }, [waiting, check, retry]);

  const value = useMemo(() => ({ back, report, synced: copy?.at }), [back, report, copy]);
  return (
    <ReachContext.Provider value={value}>
      {children}
      {lost.some((entry) => entry.covers) && <Offline stopped={stopped} onRetry={retry} />}
    </ReachContext.Provider>
  );
}

function Offline({ stopped, onRetry }: { stopped: boolean; onRetry: () => Promise<void> }) {
  return createPortal(
    <div className="offline-cover" role="alert" data-stopped={stopped ? "" : undefined}
      onClick={(event) => {
        const button = (event.target as Element).closest("button");
        if (!button) return;
        button.disabled = true;
        void onRetry().finally(() => { button.disabled = false; });
      }}>
      <main className="offline" dangerouslySetInnerHTML={{ __html: screen }} />
    </div>,
    document.body,
  );
}

/** Whether a page may still draw: TFS out of reach leaves the last data up, and a refused load does not. */
export const keepsData = (error?: Error) => !error || error instanceof Unreachable;

/** Has Reach keep checking for TFS while a load is out of reach, so `useBack` goes up once it answers. */
export function useLost(error?: Error, covers = false) {
  const { report } = useContext(ReachContext);
  useEffect(() => (error instanceof Unreachable ? report(error, covers) : undefined), [error, covers, report]);
}

/** A failed load. Out of reach covers the app when the page has no data. Anything else is the server's own words. */
export function LoadError({ error, data }: { error?: Error; data: boolean }) {
  const { synced } = useContext(ReachContext);
  // While other pages open from the saved copy, one without a copy must not cover the way back to them.
  useLost(error, !data && !synced);
  if (!error) return null;
  if (!(error instanceof Unreachable)) {
    return <div className="card" role="alert"><Empty icon={CircleAlert} title={error.message.replace(/\.$/, "")} /></div>;
  }
  if (synced) return data ? null : <p className="error kept" role="alert">{error.message}</p>;
  return data ? <p className="error kept" role="alert">{error.message} This is the last data it sent.</p> : null;
}

/** When TFS last answered, while a page shows the saved copy. */
export function Synced() {
  const { synced } = useContext(ReachContext);
  if (!synced) return null;
  const at = new Date(synced);
  const today = at.toDateString() === new Date().toDateString();
  return <p className="error kept synced" role="status">Last synced {today ? clock(at.toISOString()) : dayLabel(at.toLocaleDateString("en-CA"))}</p>;
}
