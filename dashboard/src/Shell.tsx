import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { getJson } from "./http";
import { AddMenu } from "./nav/Add";
import { CoachPopover, useSuggestions } from "./nav/Coach";
import { PageHead, PushedHead, Sidebar, TabBar } from "./nav/Nav";
import { backOf, resolveRoute } from "./routes";
import { ease, play } from "./ui/motion";
import { Reach } from "./ui/Reach";
import { Toast } from "./ui/Toast";
import { onAnnounce } from "./ui/celebrate";
import "./ui/ui.css";

export function Shell() {
  const [hash, setHash] = useState(location.hash);
  const route = resolveRoute(hash);
  // Each tab's scroll spot, so coming back from a pushed page lands where the person left.
  const scrolls = useRef(new Map<string, number>());
  // A save from "+" or the coach redraws the open page with fresh numbers.
  const [saves, setSaves] = useState(0);
  const [toast, setToast] = useState<string>();
  const coach = useSuggestions();
  const suggestion = coach.first;
  // Settings opens from any page, so its back button returns to the page the person came from.
  const lastPage = useRef("#today");
  if (!route.pushed && !route.bare) lastPage.current = hash || "#today";
  const back = route.tab === "Settings" ? { hash: lastPage.current, label: resolveRoute(lastPage.current).tab! } : backOf(hash);
  const main = useRef<HTMLElement>(null);
  const skipEntrance = useRef(true);

  const saved = (message: string) => {
    setToast(message);
    setSaves((count) => count + 1);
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

  // Every page wears the plate colour, even one opened first that never reads the overview.
  useEffect(() => {
    getJson<{ colour: string }>("/api/profile/plate-colour").then(
      (saved) => { document.documentElement.dataset.goal = saved.colour; },
      () => undefined,
    );
  }, []);

  useEffect(() => {
    let current = location.hash;
    const navigate = () => {
      scrolls.current.set(current, window.scrollY);
      const opening = current === "#welcome" && (!location.hash || location.hash === "#today");
      current = location.hash;
      if (opening && document.startViewTransition && CSS.supports("selector(:active-view-transition-type(open-overview))")
          && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
        document.startViewTransition({
          types: ["open-overview"],
          update: () => {
            skipEntrance.current = true;
            flushSync(() => setHash(current));
          },
        });
      } else {
        setHash(current);
      }
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || document.querySelector(":popover-open")) return;
      const to = backOf(location.hash);
      if (to) location.hash = to.hash;
    };
    window.addEventListener("hashchange", navigate);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("hashchange", navigate);
      window.removeEventListener("keydown", escape);
    };
  }, []);

  useLayoutEffect(() => {
    window.scrollTo(0, route.pushed ? 0 : (scrolls.current.get(hash) ?? 0));
    // First load needs no entrance. Setup already transitions the entire view.
    if (skipEntrance.current) {
      skipEntrance.current = false;
      return;
    }
    // A pushed page slides in from the side. A tab swaps in place, so it only fades, like a native tab bar.
    const enter = route.pushed
      ? [{ opacity: 0, transform: "translateX(24px)" }, { opacity: 1, transform: "none" }]
      : [{ opacity: 0 }, { opacity: 1 }];
    play(main.current!, enter, route.pushed ? { duration: 220, easing: ease.punch } : { duration: 150, easing: ease.standard, fill: "none" });
  }, [hash, route.pushed]);

  return (
    <div className={route.bare ? "shell bare" : "shell"}>
      {!route.bare && <Sidebar active={route.tab} coach={!!coach.first} />}
      <main ref={main} className="page">
        {!route.pushed && route.tab && <PageHead title={route.tab} coach={!!coach.first} />}
        {route.pushed && back && <PushedHead back={back} coach={!!coach.first} settings={route.tab !== "Settings"} />}
        <Reach>
          <route.page key={`${hash} ${saves}`} />
        </Reach>
      </main>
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
