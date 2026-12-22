import { calm, clamp, fade, Mover, spring, throwBy, tracker, type Feel } from "../ui/spring";

const SLIDE: Feel = { duration: 0.45, bounce: 0 };
/** A finger moves this far before it is a swipe. */
const SLOP = 8;
/** How long after a swipe back the phone's own edge swipe may still answer the same finger, in ms. */
const ECHO = 1000;

/** Two pages on screen: `over` slides across `under`. Named by page. */
export type Pair = { over: string; under: string };

/** What the shell does for the stack. */
type Shell = {
  shade: () => HTMLElement;
  /** The page a swipe on the open page goes back to, or undefined when it has none. */
  parent: () => string | undefined;
  /** Draw this page under the open one, before the next frame. */
  peek: (under: string) => void;
  /** The move is over: only the open page stays, before the next frame. */
  rest: () => void;
};

const find = (page: string) => document.querySelector<HTMLElement>(`main[data-page="${CSS.escape(page)}"]`);

/** Phone pages push in from the right over the page they came from, and slide back out by a button or a swipe.
    One spring moves both pages, so a push that turns into a back keeps its place and speed. */
export function pageStack(shell: Shell) {
  let pair: (Pair & { top: HTMLElement; below: HTMLElement }) | undefined;
  let aim: number | undefined;
  let swipe: { id: number; x: number; y: number; from: number; back: string; claimed: boolean; trail: ReturnType<typeof tracker> } | undefined;
  /** When a swipe last went back, and where to. A new touch clears it. */
  let swiped = { at: -ECHO, to: "" };

  // 0 covers the page below. 1 is off the right edge.
  const mover = new Mover({ out: 1 }, { out: 0.001 }, ({ out: [out] }) => {
    const { top, below } = pair!;
    const covers = clamp(1 - out, 0, 1);
    if (calm() && !swipe) return [[top, { transform: "none", opacity: covers.toFixed(3) }], [below, { transform: "none" }], [shell.shade(), { opacity: "0" }]];
    return [
      [top, { transform: `translateX(${(clamp(out, 0, 1) * 100).toFixed(3)}%)`, opacity: "1" }],
      [below, { transform: `translateX(${(-30 * covers).toFixed(3)}%)` }],
      [shell.shade(), { opacity: (0.4 * covers).toFixed(3) }],
    ];
  });

  const clear = () => {
    if (!pair) return;
    mover.hold();
    for (const page of [pair.top, pair.below]) {
      page.inert = false;
      page.style.transform = page.style.opacity = page.style.top = "";
      delete page.dataset.layer;
    }
    shell.shade().hidden = true;
    pair = aim = undefined;
  };
  const go = (to: number) => {
    aim = to;
    const now = mover.read().out;
    mover.go({ out: calm() ? fade(now, to) : spring(now, to, SLIDE) }).then((rested) => {
      if (!rested) return;
      shell.rest();
      clear();
    });
  };

  /** Lay out two pages. The open one is in the page's flow, and the other one waits at its own scroll place. */
  const show = (next: Pair | undefined, open: string, scroll: (page: string) => number, to?: number) => {
    const [top, below] = next ? [find(next.over), find(next.under)] : [];
    if (!top || !below) return clear();
    if (pair?.top !== top || pair.below !== below) {
      clear();
      pair = { ...next!, top, below };
      mover.state.out = [to === 0 ? 1 : 0, 0];
    }
    shell.shade().hidden = false;
    for (const [page, name, layer] of [[top, next!.over, "over"], [below, next!.under, "under"]] as const) {
      page.dataset.layer = layer;
      page.inert = name !== open;
      page.style.top = name === open ? "" : `${-scroll(name)}px`;
    }
    if (to === undefined) mover.set({});
    else if (to !== aim) go(to);
  };

  const start = (event: TouchEvent) => {
    swiped.at = -ECHO;
    if (event.touches.length > 1) return;
    swipe = undefined;
    const back = shell.parent();
    const target = event.target as Element;
    if (!back || !target.closest("main") || target.closest("input, textarea, select, dialog, [popover]") || document.querySelector("dialog[open]")) return;
    const { identifier: id, clientX: x, clientY: y } = event.changedTouches[0];
    // A chart, a row or a button that reads a sideways finger keeps it, except at the screen's edge.
    for (let each = target; x > 24 && each.tagName !== "MAIN"; each = each.parentElement!) {
      const { touchAction, overflowX } = getComputedStyle(each);
      if (touchAction !== "auto" || (each.scrollWidth > each.clientWidth && /auto|scroll/.test(overflowX))) return;
    }
    swipe = { id, x, y, from: 0, back, claimed: false, trail: tracker() };
    swipe.trail.add(x, event.timeStamp);
  };
  const move = (event: TouchEvent) => {
    const finger = [...event.changedTouches].find((each) => each.identifier === swipe?.id);
    if (!finger) return;
    const { clientX: x, clientY: y } = finger;
    if (!swipe!.claimed) {
      const [dx, dy] = [x - swipe!.x, y - swipe!.y];
      if (Math.hypot(dx, dy) < SLOP) return;
      if (dx < Math.abs(dy) || !event.cancelable) return void (swipe = undefined);
      // Out of the flow before it shows, or its height would push the open page down.
      const waiting = find(swipe!.back);
      if (waiting) {
        waiting.dataset.layer = "under";
        waiting.inert = true;
      }
      shell.peek(swipe!.back);
      if (!pair) return void (swipe = undefined);
      mover.hold();
      aim = undefined;
      Object.assign(swipe!, { claimed: true, x: swipe!.x + SLOP, from: mover.state.out[0] });
    }
    event.preventDefault();
    swipe!.trail.add(x, event.timeStamp);
    mover.set({ out: [clamp(swipe!.from + (x - swipe!.x) / innerWidth, 0, 1), 0] });
  };
  const end = (event: TouchEvent) => {
    if (!swipe || ![...event.changedTouches].some((each) => each.identifier === swipe!.id)) return;
    const { claimed, trail, back } = swipe;
    swipe = undefined;
    if (!claimed || !pair) return;
    if (event.cancelable) event.preventDefault();
    // The phone took this finger for its own swipe, so the page waits for that one.
    const speed = event.type === "touchend" ? trail.speed(event.timeStamp) : 0;
    const leaves = event.type === "touchend" && speed > -50 && mover.state.out[0] * innerWidth + throwBy(speed) > innerWidth / 2;
    mover.state.out[1] = speed / innerWidth;
    go(leaves ? 1 : 0);
    if (!leaves) return;
    swiped = { at: performance.now(), to: back };
    location.hash = back;
  };

  document.addEventListener("touchstart", start, { passive: true });
  document.addEventListener("touchmove", move, { passive: false });
  document.addEventListener("touchend", end, { passive: false });
  document.addEventListener("touchcancel", end);

  return {
    show,
    /** The phone's own edge swipe answered a finger that has already gone back here. */
    echo: (hash: string) => performance.now() - swiped.at < ECHO && hash !== swiped.to,
    /** The open page changed some other way, so the finger lets go. */
    release: () => { swipe = undefined; },
    stop() {
      clear();
      document.removeEventListener("touchstart", start);
      document.removeEventListener("touchmove", move);
      document.removeEventListener("touchend", end);
      document.removeEventListener("touchcancel", end);
    },
  };
}
