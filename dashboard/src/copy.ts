/** The last answers from TFS, kept on an installed phone app so it still opens when the computer is off.
    index.html makes this cache, and only there. sw.js keeps the app's own files in it too, so one delete erases all of it. */
const COPY = "tfs-copy";
// The four main pages and their details. The Labs page, the profile, uploads and settings never stay on the phone.
const KEEPS = /^\/api\/(overview|training|body|food)([/?]|$)/;
const MAX_AGE_MS = 7 * 86_400_000;
const MAX_ANSWERS = 40;

// An answer still on its way when the copy is erased must not start a new one.
let erased = false;

const open = async () => (!erased && isSecureContext && (await caches.has(COPY)) ? caches.open(COPY) : undefined);

/** When TFS sent this answer. */
const sentAt = (answer?: Response) => Date.parse(answer?.headers.get("date") ?? "");

/** Drop answers past the age limit, then the oldest past the count limit. */
async function tidy(cache: Cache) {
  const kept = (await cache.keys()).filter((request) => new URL(request.url).pathname.startsWith("/api/"));
  const dated = await Promise.all(kept.map(async (request) => ({ request, at: sentAt(await cache.match(request)) })));
  const fresh = dated.filter(({ at }) => Date.now() - at < MAX_AGE_MS).sort((a, b) => b.at - a.at).slice(0, MAX_ANSWERS);
  await Promise.all(dated.filter((each) => !fresh.includes(each)).map(({ request }) => cache.delete(request)));
}

export async function keep(url: string, answer: Response) {
  if (!KEEPS.test(url)) return;
  try {
    const cache = await open();
    await cache?.put(url, answer);
    if (cache) await tidy(cache);
  } catch {
    // The phone can be full, or the page left before the answer was all here. The copy before it stays.
  }
}

/** The kept answer and when TFS sent it. */
export async function kept(url: string) {
  const cache = KEEPS.test(url) ? await open() : undefined;
  if (!cache) return;
  await tidy(cache);
  const answer = await cache.match(url);
  return answer && { at: sentAt(answer), data: await answer.json() };
}

export function erase() {
  erased = true;
  if (isSecureContext) void caches.delete(COPY);
}
