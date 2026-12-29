import { Activity, memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { getJson } from "./http";
import { AddMenu } from "./nav/Add";
import { Morning, useMorning } from "./nav/Morning";
import { CoachPopover, useSuggestions } from "./nav/Coach";
import { PageHead, PushedHead, Sidebar, TabBar, TopBar } from "./nav/Nav";
import { tabs } from "./nav/tabs";
import { backOf, pageOf, resolveRoute } from "./routes";
import { pageStack, type Pair } from "./nav/stack";
import { watchPresses } from "./ui/press";
import { ease, play } from "./ui/motion";
import { Reach, Synced } from "./ui/Reach";
import { Toast } from "./ui/Toast";
import { onAnnounce } from "./ui/celebrate";
import "./ui/ui.css";

/** Settings opens from any page, so its back button returns to the page the person came from. */
const backTo = (page: string, from: string) => (page === "#settings" ? { hash: from, label: resolveRoute(from).tab! } : backOf(page));

/** One page under its heading. It draws again only for its own changes, not when another page opens. */
const Page = memo(function Page({ page, from }: { page: string; from: string }) {
  const route = resolveRoute(page);
  const back = backTo(page, from);
  return (
    <main className="page" data-page={page}>
      {!route.pushed && route.tab && <PageHead title={route.tab} />}
      {route.pushed && back && <PushedHead back={back} />}
      {!route.bare && <Synced />}
      <route.page hash={page} />
    </main>
  );
});

/** A phone keeps the tabs it has opened, and the pages under the open one, so going to them only shows what is already drawn. */
const layered = () => matchMedia("(max-width: 899px) and (pointer: coarse)").matches;

const isTab = (page: string) => tabs.some((tab) => tab.hash === page);

const today = () => new Date().toDateString();

type View = {
  page: string;
  kept: string[];
  /** Two pages on screen while one slides over the other, and where the top one goes: 0 in, 1 out, or with a finger. */
  pair?: Pair;
  to?: number;
};

/** Where the page is scrolled to, even while a sheet pins it. */
const scrolled = () => (document.body.style.position === "fixed" ? -parseFloat(document.body.style.top) : scrollY);

export function Shell() {
  const [{ page, kept, pair, to }, setView] = useState<View>(() => ({ page: pageOf(location.hash), kept: [pageOf(location.hash)] }));
  const route = resolveRoute(page);
  // Each tab's scroll spot, so coming back from a pushed page lands where the person left.
  const scrolls = useRef(new Map<string, number>());
  // A save from "+" or the coach redraws the open page with fresh numbers.
  const [saves, setSaves] = useState(0);
  const [toast, setToast] = useState<string>();
  const coach = useSuggestions();
  const suggestion = coach.first;
  const morning = useMorning(coach.read);
  const lastTab = useRef("#today");
  if (!route.pushed && !route.bare) lastTab.current = page;
  const skipEntrance = useRef(true);
  const shade = useRef<HTMLDivElement>(null);
  const stack = useRef<ReturnType<typeof pageStack>>(undefined);

  /** The pages below this one, nearest first. */
  const below = (each: string): string[] => {
    const parent = each === "#settings" ? lastTab.current : backOf(each)?.hash;
    return parent ? [parent, ...below(parent)] : [];
  };
  const keep = (view: View, ...open: string[]) => {
    const kept = view.kept.filter((each) => open.includes(each) || (layered() && (isTab(each) || below(open[0]).includes(each))));
    return [...kept, ...open.filter((each) => !kept.includes(each))];
  };

  const redraw = () => {
    setSaves((count) => count + 1);
    setView((view) => ({ page: view.page, kept: [view.page] }));
  };
  const saved = (message: string) => {
    setToast(message);
    redraw();
  };
  const hideToast = useCallback(() => setToast(undefined), []);
  // The Drop button that took the suggestion away is gone, so focus goes to the coach button that brings it back.
  const undo = () => {
    coach.undo();
    requestAnimationFrame(() => [...document.querySelectorAll<HTMLElement>(".sidebar-coach, .coach-button")].find((button) => button.offsetParent)?.focus());
  };
  // News waits its turn: it never replaces a toast on screen or the coach's Undo.
  const held = useRef(false);
  held.current = !!coach.held;
  useEffect(() => onAnnounce((news) => !held.current && setToast((shown) => shown ?? news)), []);

  useEffect(watchPresses, []);

  // Every page wears the plate colour, even one opened first that never reads the overview.
  useEffect(() => {
    getJson<{ colour: string }>("/api/profile/plate-colour").then(
      (saved) => { document.documentElement.dataset.goal = saved.colour; },
      () => undefined,
    );
  }, []);

  useEffect(() => {
    let current = location.hash;
    let day = today();
    /** The phone already showed its own swipe back, so ours would play it twice. */
    let shown = false;
    const open = (moves = false) => {
      const next = pageOf(location.hash);
      setView((view) => {
        const from = view.page;
        const back = below(from).includes(next);
        if (!moves || from === next || !(back || resolveRoute(next).pushed)) return { page: next, kept: keep(view, next) };
        return { page: next, kept: keep(view, next, from), pair: back ? { over: from, under: next } : { over: next, under: from }, to: back ? 1 : 0 };
      });
    };
    // A page kept from another day would show that day's numbers as today's.
    const newDay = () => {
      if (day === today()) return;
      day = today();
      redraw();
    };
    // An app opened again the next morning is still on the page it was left on. A sheet may hold typing, so it waits.
    const wake = () => {
      if (!resolveRoute(location.hash).pushed && !document.querySelector("dialog[open]")) newDay();
    };
    const popped = (event: PopStateEvent) => { shown = event.hasUAVisualTransition; };
    const navigate = () => {
      if (stack.current?.echo(location.hash)) return history.forward();
      newDay();
      stack.current?.release();
      const bare = [current, location.hash].some((each) => resolveRoute(each).bare);
      const moves = layered() && !shown && !bare;
      shown = false;
      scrolls.current.set(pageOf(current), scrolled());
      const opening = current === "#welcome" && (!location.hash || location.hash === "#today");
      current = location.hash;
      if (opening && document.startViewTransition && CSS.supports("selector(:active-view-transition-type(open-overview))")
          && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
        document.startViewTransition({
          types: ["open-overview"],
          update: () => {
            skipEntrance.current = true;
            flushSync(() => open());
          },
        });
      } else {
        open(moves);
      }
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || document.querySelector(":popover-open")) return;
      const to = backOf(location.hash);
      if (to) location.hash = to.hash;
    };
    window.addEventListener("popstate", popped);
    window.addEventListener("hashchange", navigate);
    window.addEventListener("keydown", escape);
    document.addEventListener("visibilitychange", wake);
    return () => {
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("popstate", popped);
      window.removeEventListener("hashchange", navigate);
      window.removeEventListener("keydown", escape);
    };
  }, []);

  const open = useRef(page);
  open.current = page;
  useLayoutEffect(() => {
    if (!layered()) return;
    // The browser would move the scroll again after the page has placed it.
    history.scrollRestoration = "manual";
    const pages = pageStack({
      shade: () => shade.current!,
      parent: () => (resolveRoute(open.current).bare ? undefined : below(open.current)[0]),
      peek: (under) => flushSync(() => setView((view) => ({ page: view.page, kept: keep(view, view.page, under), pair: { over: view.page, under } }))),
      rest: () => flushSync(() => setView((view) => ({ page: view.page, kept: keep(view, view.page) }))),
    });
    stack.current = pages;
    return pages.stop;
  }, []);

  useLayoutEffect(() => {
    stack.current?.show(pair, page, (each) => (each === page ? scrolled() : scrolls.current.get(each) ?? 0), to);
  }, [pair, to, page, saves]);

  useLayoutEffect(() => {
    // A phone keeps the pages under the open one, so going back lands where the person left.
    const place = scrolls.current.get(page) ?? 0;
    window.scrollTo(0, route.pushed && !(layered() && to === 1) ? 0 : place);
    // First load needs no entrance. Setup already transitions the entire view.
    if (skipEntrance.current) {
      skipEntrance.current = false;
      return;
    }
    // A phone's tab bar swaps pages at once, like a native one, and its pages slide in the stack.
    if (layered()) return;
    // A pushed page slides in from the side. Elsewhere a tab only fades.
    const enter = route.pushed
      ? [{ opacity: 0, transform: "translateX(24px)" }, { opacity: 1, transform: "none" }]
      : [{ opacity: 0 }, { opacity: 1 }];
    const main = [...document.querySelectorAll("main")].find((each) => each.offsetParent)!;
    play(main, enter, route.pushed ? { duration: 220, easing: ease.punch } : { duration: 150, easing: ease.standard, fill: "none" });
  }, [page, route.pushed]);

  return (
    <div className={route.bare ? "shell bare" : "shell"}>
      {!route.bare && <Sidebar active={route.tab} coach={!!coach.first} />}
      {!route.bare && <TopBar page={page} back={backTo(page, lastTab.current)} coach={!!coach.first} onCoach={morning.isFor(coach.first) ? morning.show : undefined} settings={page !== "#settings"} />}
      <Reach>
        {/* A page that is not shown keeps its drawing with its effects off, and reads again when it comes back. */}
        {kept.map((each) => (
          <Activity key={`${each} ${saves}`} mode={each === page || each === pair?.over || each === pair?.under ? "visible" : "hidden"}>
            <Page page={each} from={each === "#settings" ? lastTab.current : ""} />
          </Activity>
        ))}
      </Reach>
      <div ref={shade} className="page-shade" hidden />
      {!route.bare && <TabBar active={route.tab} />}
      {morning.check && (
        <Morning
          key={morning.check.date}
          check={morning.check}
          open={morning.open}
          onClose={morning.close}
          onSaved={() => saved("Saved")}
          onGone={() => {
            coach.gone(morning.check!.suggestion!.id);
            morning.read();
          }}
          onDropAll={() => {
            setToast(undefined);
            coach.hold(morning.check!.suggestion!);
          }}
        />
      )}
      <AddMenu onSaved={saved} />
      {suggestion && (
        <CoachPopover
          key={suggestion.id}
          suggestion={suggestion}
          onSaved={() => saved("Saved")}
          onGone={() => coach.gone(suggestion.id)}
          onDropAll={() => {
            setToast(undefined);
            coach.hold(suggestion);
          }}
        />
      )}
      {/* Keys keep the Undo toast's timer apart from the other notes. */}
      {coach.held ? (
        <Toast key="undo" message="Suggestion dismissed" action={{ label: "Undo", run: undo }} onDone={coach.dismiss} />
      ) : (
        <Toast key="note" message={toast} onDone={hideToast} />
      )}
    </div>
  );
}
