import { Activity, memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { getJson } from "./http";
import { AddMenu } from "./nav/Add";
import { CoachPopover, useSuggestions } from "./nav/Coach";
import { PageHead, PushedHead, Sidebar, TabBar } from "./nav/Nav";
import { tabs } from "./nav/tabs";
import { backOf, pageOf, resolveRoute } from "./routes";
import { watchPresses } from "./ui/press";
import { ease, play } from "./ui/motion";
import { Toast } from "./ui/Toast";
import { onAnnounce } from "./ui/celebrate";
import "./ui/ui.css";

/** One page with its top row. It draws again only for its own changes, not when another page opens. */
const Page = memo(function Page({ page, coach, from }: { page: string; coach: boolean; from: string }) {
  const route = resolveRoute(page);
  // Settings opens from any page, so its back button returns to the page the person came from.
  const back = route.tab === "Settings" ? { hash: from, label: resolveRoute(from).tab! } : backOf(page);
  return (
    <main className="page">
      {!route.pushed && route.tab && <PageHead title={route.tab} coach={coach} />}
      {route.pushed && back && <PushedHead back={back} coach={coach} settings={route.tab !== "Settings"} />}
      <route.page hash={page} />
    </main>
  );
});

/** A phone keeps the tabs it has opened, so switching between them only shows what is already drawn. */
const keepsTabs = () => matchMedia("(max-width: 899px) and (pointer: coarse)").matches;

const isTab = (page: string) => tabs.some((tab) => tab.hash === page);

const today = () => new Date().toDateString();

export function Shell() {
  const [{ page, kept }, setView] = useState(() => ({ page: pageOf(location.hash), kept: [pageOf(location.hash)] }));
  const route = resolveRoute(page);
  // Each tab's scroll spot, so coming back from a pushed page lands where the person left.
  const scrolls = useRef(new Map<string, number>());
  // A save from "+" or the coach redraws the open page with fresh numbers.
  const [saves, setSaves] = useState(0);
  const [toast, setToast] = useState<string>();
  const coach = useSuggestions();
  const suggestion = coach.first;
  const lastTab = useRef("#today");
  if (!route.pushed && !route.bare) lastTab.current = page;
  const skipEntrance = useRef(true);

  const redraw = () => {
    setSaves((count) => count + 1);
    setView((view) => ({ ...view, kept: [view.page] }));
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
    const open = () => {
      const next = pageOf(location.hash);
      setView((view) => {
        const kept = view.kept.filter((each) => each === next || (keepsTabs() && isTab(each)));
        return { page: next, kept: kept.includes(next) ? kept : [...kept, next] };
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
    const navigate = () => {
      newDay();
      scrolls.current.set(pageOf(current), window.scrollY);
      const opening = current === "#welcome" && (!location.hash || location.hash === "#today");
      current = location.hash;
      if (opening && document.startViewTransition && CSS.supports("selector(:active-view-transition-type(open-overview))")
          && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
        document.startViewTransition({
          types: ["open-overview"],
          update: () => {
            skipEntrance.current = true;
            flushSync(open);
          },
        });
      } else {
        open();
      }
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || document.querySelector(":popover-open")) return;
      const to = backOf(location.hash);
      if (to) location.hash = to.hash;
    };
    window.addEventListener("hashchange", navigate);
    window.addEventListener("keydown", escape);
    document.addEventListener("visibilitychange", wake);
    return () => {
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("hashchange", navigate);
      window.removeEventListener("keydown", escape);
    };
  }, []);

  useLayoutEffect(() => {
    window.scrollTo(0, route.pushed ? 0 : (scrolls.current.get(page) ?? 0));
    // First load needs no entrance. Setup already transitions the entire view.
    if (skipEntrance.current) {
      skipEntrance.current = false;
      return;
    }
    // A phone's tab bar swaps pages at once, like a native one.
    if (!route.pushed && keepsTabs()) return;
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
      {/* A page that is not shown keeps its drawing with its effects off, and reads again when it comes back. */}
      {kept.map((each) => (
        <Activity key={`${each} ${saves}`} mode={each === page ? "visible" : "hidden"}>
          <Page page={each} coach={!!coach.first} from={each === "#settings" ? lastTab.current : ""} />
        </Activity>
      ))}
      {!route.bare && <TabBar active={route.tab} />}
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
