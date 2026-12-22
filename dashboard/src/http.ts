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

async function ask<T>(url: string, init: RequestInit = {}): Promise<T> {
  try {
    const response = await fetch(url, init);
    if (response.ok) return await response.json();
    const body = await response.json().catch(() => ({}));
    const words = body.error ?? body.detail;
    // TFS always sends its own words. A bare 502 to 504 comes from Tailscale Serve, which found TFS stopped.
    if (!words && response.status >= 502 && response.status <= 504) throw new Unreachable(true);
    throw new HttpError(response.status, words ?? `TFS answered ${response.status}`);
  } catch (error) {
    // fetch reports a dropped connection as a TypeError and a cut off wait as a DOMException.
    if (error instanceof TypeError || error instanceof DOMException) throw new Unreachable(onThisComputer);
    throw error;
  }
}

/** Read JSON from TFS. */
export async function getJson<T>(url: string, { signal, ...init }: RequestInit = {}, wait = WAIT_MS): Promise<T> {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), wait);
  signal?.addEventListener("abort", () => stop.abort());
  return ask<T>(url, { ...init, signal: stop.signal }).finally(() => clearTimeout(timer));
}

/** Send a change to TFS. The server refuses changes without the write header. */
export async function postJson<T>(url: string, body?: unknown): Promise<T> {
  return ask(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-TFS-Write": "1" },
    body: JSON.stringify(body ?? {}),
  });
}

/** Send a file or typed text as the raw body, with its own content type. */
export async function postBody<T>(url: string, body: Blob): Promise<T> {
  return ask(url, {
    method: "POST",
    headers: { "Content-Type": body.type, "X-TFS-Write": "1" },
    body,
  });
}
