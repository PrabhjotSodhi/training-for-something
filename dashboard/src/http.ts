/** A refused request. The message is the server's own words when it sent any. */
export class HttpError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

async function read<T>(response: Response): Promise<T> {
  if (response.ok) return response.json();
  const body = await response.json().catch(() => ({}));
  throw new HttpError(response.status, body.error ?? body.detail ?? `TFS answered ${response.status}`);
}

/** Read JSON from TFS. */
export async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  return read(await fetch(url, init));
}

/** Send a change to TFS. The server refuses changes without the write header. */
export async function postJson<T>(url: string, body?: unknown): Promise<T> {
  return read(
    await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-TFS-Write": "1" },
      body: JSON.stringify(body ?? {}),
    }),
  );
}
