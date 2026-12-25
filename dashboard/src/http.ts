import { erase, keep, kept } from "./copy";

/** A refused request. The message is the server's own words when it sent any. */
export class HttpError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

/** The computer's own screen. Tailscale and home Wi-Fi reach TFS by other names. */
export const onThisComputer = ["localhost", "127.0.0.1"].includes(location.hostname);

/** TFS did not answer. `stopped` means the way to the computer works, but TFS on it does not run. */
export class Unreachable extends Error {
  constructor(readonly stopped: boolean) {
    super(stopped ? "TFS isn’t running on your computer." : "Can’t reach your TFS.");
  }
}

/** A sleeping computer never answers, so a read gives up after this wait. */
export const WAIT_MS = 10_000;
/** For reads that ask another app or check the AI tools first. */
export const SLOW_MS = 60_000;
/** The wait when the phone has a saved copy to show instead. sw.js waits as long for the page itself. */
const COPY_WAIT_MS = 4000;

/** The saved copy shows because TFS did not answer. sw.js marks a page it opened from the copy. */
let away = "copy" in document.documentElement.dataset;
let answered = -Infinity;
let tell: (at?: number) => void = () => undefined;

/** Hear when a saved answer shows, with the time TFS sent it, and with no time once TFS answers again. */
export function onCopy(listener: typeof tell) {
  tell = listener;
}

function heard() {
  answered = performance.now();
  if (!away) return;
  away = false;
  tell();
}

async function ask<T>(url: string, init: RequestInit = {}): Promise<T> {
  try {
    const response = await fetch(url, init);
    if (response.ok) {
      heard();
      if (!init.method) void keep(url, response.clone());
      return await response.json();
    }
    const body = await response.json().catch(() => ({}));
    const words = body.error ?? body.detail;
    // TFS always sends its own words. A bare 502 to 504 comes from Tailscale Serve, which found TFS stopped.
    if (!words && response.status >= 502 && response.status <= 504) throw new Unreachable(true);
    heard();
    // The computer removed this phone.
    if (response.status === 401 || response.status === 403) erase();
    throw new HttpError(response.status, words ?? `TFS answered ${response.status}`);
  } catch (error) {
    // fetch reports a dropped connection as a TypeError and a cut off wait as a DOMException.
    if (error instanceof TypeError || error instanceof DOMException) throw new Unreachable(onThisComputer);
    throw error;
  }
}

/** Read JSON from TFS, or from the phone's saved copy when TFS does not answer. */
export async function getJson<T>(url: string, { signal, ...init }: RequestInit = {}, wait = WAIT_MS): Promise<T> {
  const copy = async () => {
    const answer = await kept(url);
    if (!answer || signal?.aborted) return;
    away = true;
    tell(answer.at);
    return answer.data as T;
  };
  // Reach checks for TFS in the background, so a page opened from the copy never waits.
  const saved = away && (await copy());
  if (saved) return saved;
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), away ? COPY_WAIT_MS : wait);
  // A computer that answered anything lately is only slow, so it gets the full wait.
  const early = setTimeout(async () => {
    if (performance.now() - answered > WAIT_MS && (await kept(url))) stop.abort();
  }, COPY_WAIT_MS);
  signal?.addEventListener("abort", () => stop.abort());
  try {
    return await ask<T>(url, { ...init, signal: stop.signal });
  } catch (error) {
    const saved = error instanceof Unreachable && (await copy());
    if (saved) return saved;
    throw error;
  } finally {
    clearTimeout(timer);
    clearTimeout(early);
  }
}

/** While the copy shows, a change is refused at once instead of hanging on a computer that is off. */
async function checkReach() {
  if (away) await getJson("/ping").catch(() => undefined);
  if (away) throw new Unreachable(false);
}

/** Send a change to TFS. The server refuses changes without the write header. */
export async function postJson<T>(url: string, body?: unknown): Promise<T> {
  await checkReach();
  return ask(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-TFS-Write": "1" },
    body: JSON.stringify(body ?? {}),
  });
}

/** Send a file or typed text as the raw body, with its own content type. */
export async function postBody<T>(url: string, body: Blob): Promise<T> {
  await checkReach();
  return ask(url, {
    method: "POST",
    headers: { "Content-Type": body.type, "X-TFS-Write": "1" },
    body,
  });
}
