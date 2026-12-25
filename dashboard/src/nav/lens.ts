import { useLayoutEffect, useRef } from "react";
import { calm, clamp, Mover, pulse, rubber, spring, tracker, type Feel } from "../ui/spring";

const LIFT: Feel = { duration: 0.3, bounce: 0.25 };
const SETTLE: Feel = { duration: 0.45, bounce: 0.32 };
/** A finger this far above or below the middle of the bar has left it. */
const AWAY = 84;

/** The tab bar's highlight. A touch lifts it, it follows the finger and lands on the tab under it.
    A mouse, a key or a screen reader uses the links as they are, and the highlight slides over. */
function createLens(bar: HTMLElement) {
  const slide = bar.querySelector<HTMLElement>(".lens")!;
  const [rest, lift] = slide.querySelectorAll<HTMLElement>("i");
  const glow = bar.querySelector<HTMLElement>(".lens-glow")!;
  const links = [...bar.querySelectorAll("a")];
  const icons = links.map((link) => link.querySelector("svg")!);
  const last = links.length - 1;
  let width = 0;
  let page = -1;
  /** The tab the highlight sits on or heads for. */
  let aimed = -1;
  const lens = new Mover({ x: 0, up: 0 }, { x: 0.05, up: 0.004 }, ({ x: [x, speed], up: [up] }) => {
    const still = calm();
    const raised = still ? 0 : up;
    const stretch = still ? 0 : 0.22 * (1 - Math.exp(-Math.abs(speed) / 1800));
    const seen = clamp(up, 0, 1);
    return [
      [slide, { transform: `translateX(${x.toFixed(2)}px) scale(${((1 + 0.2 * raised) * (1 + stretch)).toFixed(4)}, ${((1 + 0.36 * raised) * (1 - stretch / 2)).toFixed(4)})` }],
      [rest, { opacity: (1 - 0.55 * seen).toFixed(3) }],
      [lift, { opacity: seen.toFixed(3) }],
      [glow, { opacity: (0.6 * seen).toFixed(3) }],
      [bar, { transform: `scale(${(1 + 0.025 * raised).toFixed(4)})` }],
      ...icons.map((icon, index): [SVGElement, Record<string, string>] => [icon, {
        transform: `scale(${(1 + 0.18 * raised * clamp(1 - Math.abs(index * width - x) / (width || 1), 0, 1)).toFixed(4)})`,
      }]),
    ];
  });

  const light = (index: number) => {
    aimed = index;
    links.forEach((link, each) => link.toggleAttribute("data-lit", each === index));
    // Settings is on no tab.
    slide.toggleAttribute("data-off", index < 0);
  };
  /** Head for a tab. A hidden highlight appears there without a slide. */
  const land = (index: number, speed = 0, tapped = false) => {
    const hidden = aimed < 0;
    const { x, up } = lens.read();
    light(index);
    const from: [number, number] = hidden || calm() ? [Math.max(index, 0) * width, 0] : [x[0], clamp(speed, -2500, 2500)];
    lens.go({
      x: spring(from, Math.max(index, 0) * width, { duration: tapped ? 0.38 : 0.42, bounce: 0.22 }),
      up: tapped ? pulse(up, { duration: 0.22, bounce: 0 }, SETTLE, 0.2) : spring(up, 0, SETTLE),
    });
  };

  let finger: { id: number; x: number; y: number; born: number; left: boolean; trail: ReturnType<typeof tracker> } | undefined;
  /** True while a picked tab's page has yet to open. */
  let opening = false;
  let loop = 0;
  const aim = () => {
    const box = bar.getBoundingClientRect();
    const place = finger!.x - box.left - slide.offsetLeft - width / 2;
    const end = last * width;
    return {
      place: place < 0 ? rubber(place, 40) : place > end ? end + rubber(place - end, 40) : place,
      away: Math.abs(finger!.y - box.top - box.height / 2) > AWAY,
      box,
    };
  };
  const follow = () => {
    const { place, away } = aim();
    light(away && page >= 0 ? page : clamp(Math.round(place / width), 0, last));
  };
  const touchOf = (event: TouchEvent) => [...event.changedTouches].find((touch) => touch.identifier === finger?.id);

  const start = (event: TouchEvent) => {
    if (finger) return;
    const { identifier: id, clientX: x, clientY: y } = event.changedTouches[0];
    finger = { id, x, y, born: event.timeStamp, left: false, trail: tracker() };
    finger.trail.add(x, event.timeStamp);
    lens.hold();
    if (aimed < 0) lens.set({ x: [clamp(Math.round(aim().place / width), 0, last) * width, 0] });
    follow();
    let before = performance.now();
    const tick = (now: number) => {
      const seconds = clamp((now - before) / 1000, 0, 0.05);
      before = now;
      const { place, away, box } = aim();
      glow.style.setProperty("--px", `${finger!.x - box.left}px`);
      glow.style.setProperty("--py", `${finger!.y - box.top}px`);
      const goal = away || calm() ? aimed * width : place;
      const far = Math.abs(goal - lens.state.x[0]) > width / 2;
      if (calm()) lens.set({ x: [goal, 0] });
      if (seconds) {
        lens.step({
          x: [goal, away ? { duration: 0.4, bounce: 0.1 } : { duration: far ? 0.24 : 0.18, bounce: 0.14 }],
          up: [away ? 0 : 1, LIFT],
        }, seconds);
      }
      loop = requestAnimationFrame(tick);
    };
    loop = requestAnimationFrame(tick);
  };
  const move = (event: TouchEvent) => {
    const touch = touchOf(event);
    if (!touch) return;
    Object.assign(finger!, { x: touch.clientX, y: touch.clientY });
    finger!.trail.add(touch.clientX, event.timeStamp);
    const over = aimed;
    follow();
    finger!.left ||= aimed !== over;
  };
  const drop = (event: TouchEvent) => {
    if (!touchOf(event)) return;
    cancelAnimationFrame(loop);
    const { born, left, trail } = finger!;
    const tapped = event.timeStamp - born < 160;
    const ok = event.type === "touchend" && !aim().away;
    // The touch has picked the tab, so the browser's own click must not follow.
    if (event.cancelable) event.preventDefault();
    finger = undefined;
    land(ok ? aimed : page, tapped ? lens.state.x[1] : trail.speed(event.timeStamp), tapped);
    // The highlight starts to land before the page changes, so drawing a page never holds it up.
    // Dragged away and back to the open page's tab, it is a change of mind and not a tap.
    if (ok && !(left && aimed === page)) {
      const picked = links[aimed];
      opening = true;
      requestAnimationFrame(() => setTimeout(() => {
        opening = false;
        picked.click();
      }));
    }
  };
  bar.addEventListener("touchstart", start, { passive: true });
  bar.addEventListener("touchmove", move, { passive: true });
  bar.addEventListener("touchend", drop);
  bar.addEventListener("touchcancel", drop);

  const resize = new ResizeObserver(() => {
    if (width === slide.offsetWidth) return;
    width = slide.offsetWidth;
    lens.hold();
    lens.set({ x: [Math.max(aimed, 0) * width, 0] });
  });
  resize.observe(bar);

  return {
    show(index: number) {
      const first = page < 0 && aimed < 0 && !width;
      page = index;
      if (first) light(index);
      // A tap made while this page was opening already heads elsewhere.
      else if (!finger && !opening && index !== aimed) land(index);
    },
    stop() {
      cancelAnimationFrame(loop);
      resize.disconnect();
      bar.removeEventListener("touchstart", start);
      bar.removeEventListener("touchmove", move);
      bar.removeEventListener("touchend", drop);
      bar.removeEventListener("touchcancel", drop);
    },
  };
}

/** Moves a tab bar's highlight to the tab at `index`. -1 hides it. */
export function useLens(index: number) {
  const bar = useRef<HTMLElement>(null);
  const lens = useRef<ReturnType<typeof createLens>>(null);
  useLayoutEffect(() => {
    lens.current = createLens(bar.current!);
    return lens.current.stop;
  }, []);
  useLayoutEffect(() => lens.current!.show(index), [index]);
  return bar;
}
