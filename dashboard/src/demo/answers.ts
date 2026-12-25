import type { components } from "../api";

type Overview = components["schemas"]["Overview"];
type PlateColour = components["schemas"]["PlateColour"];

const base = import.meta.env.BASE_URL;
const load = window.fetch.bind(window);

const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const refuse = (error: string) => answer({ error }, 400);

/** Answers that replace the recorded ones after the visitor changed something. A reload forgets them. */
let changed: Record<string, unknown> = {};
let picked: PlateColour | undefined;

/** An answer demo/record.py wrote, such as api/body/steps/start=2026-12-01&end=2026-12-07.json. */
const recorded = (url: string, signal?: AbortSignal | null) => {
  const [path, query] = url.slice(1).split("?");
  return load(`${base}${path}/${query || "index"}.json`, { signal });
};

async function read(url: string, signal?: AbortSignal | null) {
  if (/whats-new|phones/.test(url)) return refuse("This does not work in the demo.");
  if (picked && url === "/api/profile/plate-colour") return answer(picked);
  const response = url in changed ? answer(changed[url]) : await recorded(url, signal);
  if (response.status === 404) return refuse("The demo has no data for these dates.");
  if (!response.ok) return refuse("This did not load. Try again.");
  if (!picked || url !== "/api/overview") return response;
  const overview: Overview = await response.json();
  return answer({ ...overview, plate: overview.plate && { ...overview.plate, ...picked } });
}

async function change(url: string, body: BodyInit | null | undefined) {
  if (url === "/api/profile/plate-colour") {
    picked = JSON.parse(String(body));
    return answer(picked);
  }
  if (!url.startsWith("/api/proposals/")) return refuse("This is a demo, so it does not save this.");
  const { drop = [] }: { drop?: number[] } = JSON.parse(String(body));
  const response = await recorded(`${url}?${drop.sort().join("-")}`);
  changed = await response.json();
  return answer({});
}

/** Answer every request to TFS from this site's own files, and set the clock to the athlete's morning. */
export async function start() {
  const now: string = await (await recorded("/api/now")).json();
  const clock = Date.now;
  const shift = Date.parse(now) - clock();
  Date.now = () => clock() + shift;
  window.Date = new Proxy(Date, {
    construct: (date, args, target) => Reflect.construct(date, args.length ? args : [date.now()], target),
  });
  window.fetch = (url, init) =>
    (init?.method ? change(String(url), init.body) : read(String(url), init?.signal)).catch(() => refuse("This did not load. Try again."));
  // Lab reports open as files, not through fetch.
  addEventListener("click", ({ target }) => {
    const link = (target as Element).closest<HTMLAnchorElement>('a[href^="/api/uploads/"]');
    link?.setAttribute("href", link.getAttribute("href")!.replace(/^\/(.*\/file)/, `${base}$1.pdf`));
  }, true);
}
