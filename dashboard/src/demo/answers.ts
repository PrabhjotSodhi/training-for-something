import type { components } from "../api";
import type { FoodDay } from "../food/types";
import { changeMeal, days, remember } from "./meals";

type Overview = components["schemas"]["Overview"];
type PlateColour = components["schemas"]["PlateColour"];
type SessionSend = components["schemas"]["SessionSend"];
type Target = components["schemas"]["Target"];

const NEEDS_TFS = "Install TFS to use this.";

const base = import.meta.env.BASE_URL;
const load = window.fetch.bind(window);

const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const refuse = (error: string) => answer({ error }, 400);

/** Answers that replace the recorded ones after the visitor changed something. A reload forgets them. */
let changed: Record<string, unknown> = {};
let picked: PlateColour | undefined;
/** The routine each planned session was sent into. */
const sent: Record<string, string> = {};
const switches: Record<string, boolean> = {};

/** An answer demo/record.py wrote, such as api/body/steps/start=2026-12-01&end=2026-12-07.json. */
const recorded = (url: string, signal?: AbortSignal | null) => {
  const [path, query] = url.slice(1).split("?");
  return load(`${base}${path}/${query || "index"}.json`, { signal });
};

/** A planned session is unsent until the visitor sends it, then shows the routine it went into. */
const withSends = (_: string, value: { item?: string; sends?: SessionSend[] } | null) => {
  if (!value?.sends || !value.item) return value;
  const routine = sent[value.item] ?? null;
  return { ...value, sends: value.sends.map((send) => ({ ...send, state: routine && "sent", routine })) };
};

async function read(url: string, signal?: AbortSignal | null) {
  if (/whats-new|phones/.test(url)) return refuse(NEEDS_TFS);
  if (picked && url === "/api/profile/plate-colour") return answer(picked);
  const response = url in changed ? answer(changed[url]) : await recorded(url, signal);
  if (response.status === 404) return refuse("No data for these dates.");
  if (!response.ok) return refuse("This did not load. Try again.");
  const body = JSON.parse(await response.text(), withSends);
  if (url === "/api/food/recent") remember(body);
  if (/^\/api\/food(\?date=|$)/.test(url)) {
    remember(body.meals);
    return answer(days[body.date] ?? body);
  }
  if (url.startsWith("/api/settings")) return answer({ ...body, ...switches });
  if (url === "/api/overview") return answer(overview(body));
  return answer(body);
}

const overview = ({ plate, cards, ...rest }: Overview) => ({
  ...rest,
  plate: plate && { ...plate, ...picked },
  cards: cards.map((card) => (card.type === "food" && card.data && days[card.data.date] ? { ...card, data: days[card.data.date] } : card)),
});

const day = async (date: string): Promise<FoodDay> => (await recorded(`/api/food?date=${date}`)).json();

async function change(url: string, init: RequestInit) {
  const [, item, app] = url.match(/^\/api\/plan\/(.+)\/send\/(.+)$/) ?? [];
  const [, meal, action] = url.match(/^\/api\/food\/meals\/([^/]+)(?:\/(.+))?$/) ?? [];
  if (url.startsWith("/api/uploads")) return refuse(NEEDS_TFS);
  const body = JSON.parse(String(init.body));
  if (url === "/api/profile/plate-colour") {
    picked = body;
    return answer(picked);
  }
  if (url === "/api/profile") {
    changed[url] = body;
    return answer(body);
  }
  if (url === "/api/settings/auto-update" || url === "/api/settings/start-at-sign-in") {
    switches[url.split("/")[3].replaceAll("-", "_")] = body.on;
    return answer(body);
  }
  if (item) {
    const targets: Target[] = await (await recorded(`/api/apps/${app}/targets`)).json();
    // The app takes a moment to answer, so the button shows that it is sending.
    await new Promise((done) => setTimeout(done, 900));
    sent[decodeURIComponent(item)] = targets.find((target) => target.id === body.target)!.title;
    return answer({ ok: true });
  }
  if (meal) return answer(await changeMeal(meal, action, body, day));
  if (!url.startsWith("/api/proposals/")) return refuse(NEEDS_TFS);
  const { drop = [] }: { drop?: number[] } = body;
  const response = await recorded(`${url}?${drop.sort().join("-")}`);
  changed = { ...changed, ...(await response.json()) };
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
    (init?.method ? change(String(url), init) : read(String(url), init?.signal)).catch(() => refuse("This did not load. Try again."));
  // Lab reports open as files, not through fetch.
  addEventListener("click", ({ target }) => {
    const link = (target as Element).closest<HTMLAnchorElement>('a[href^="/api/uploads/"]');
    link?.setAttribute("href", link.getAttribute("href")!.replace(/^\/(.*\/file)/, `${base}$1.pdf`));
  }, true);
}
