import { calm, Mover, pulse, rubber, spring, touch, type Feel } from "./spring";

/** Buttons that lean after a finger that slides on them. The rest sit in groups or scrolling rows. */
export const LEANS = ".button:not(.text), .round-button, .add-button, .log-round, .sheet-close, .metric-arrow, .stepper button";
const GROWS = `${LEANS}, .metric-ranges button, .week-strip button, .trend-chip, .lift-pick`;
const SHRINKS = "a.tile, button.tile, a.week-tile, button.week-tile, .welcome-tile, .welcome-app";

const DOWN: Feel = { duration: 0.3, bounce: 0.25 };
const UP: Feel = { duration: 0.45, bounce: 0.45 };
/** How far outside a button a finger still holds it, and the most a button leans. */
const REACH = 24;
/** Smooths the lean between two touch events. */
const LEAN: Feel = { duration: 0.1, bounce: 0 };

type Press = Mover<"down" | "x" | "y">;
const presses = new WeakMap<HTMLElement, Press>();

function pressOf(element: HTMLElement): Press {
  let press = presses.get(element);
  if (!press) {
    // Growth and stretch are in pixels, so a wide button does not balloon.
    const size = Math.max(element.offsetWidth, element.offsetHeight);
    const grow = element.matches(GROWS) ? (size > 48 ? 10 : 8) : -6;
    const give = Math.max(160, 3 * size);
    press = new Mover({ down: 0, x: 0, y: 0 }, { down: 0.004, x: 0.1, y: 0.1 }, ({ down: [down], x: [x], y: [y] }) => {
      if (calm()) return [[element, { scale: "none" }]];
      const [wide, high] = [Math.abs(x) / give, Math.abs(y) / give];
      const scale = 1 + (down * grow) / size;
      return [[element, {
        translate: `${x.toFixed(2)}px ${y.toFixed(2)}px`,
        scale: `${(scale * (1 + wide - high / 2)).toFixed(4)} ${(scale * (1 + high - wide / 2)).toFixed(4)}`,
      }]];
    });
    presses.set(element, press);
  }
  return press;
}

/** On a touch screen every button grows and brightens from the moment it is touched, and every card gives a little.
    The browser still makes the click. A mouse keeps the :active and :hover styles in ui.css. */
export function watchPresses() {
  if (!touch()) return;
  let held: { id: number; element: HTMLElement; press: Press; x: number; y: number; inside: boolean; far: boolean; wait: number } | undefined;

  const down = () => {
    const { element, press } = held!;
    held!.wait = 0;
    element.dataset.pressed = "down";
    const now = press.read();
    press.go({ down: spring(now.down, 1, DOWN), x: spring(now.x, 0, DOWN), y: spring(now.y, 0, DOWN) });
  };
  const up = (tapped = false) => {
    const { element, press } = held!;
    const now = press.read();
    element.dataset.pressed = "up";
    press.go({
      down: tapped && now.down[0] < 0.8 ? pulse(now.down, { duration: 0.2, bounce: 0.1 }, UP, 0.09) : spring(now.down, 0, UP),
      x: spring(now.x, 0, UP),
      y: spring(now.y, 0, UP),
    }).then((rested) => {
      if (!rested) return;
      element.style.scale = element.style.translate = "";
      delete element.dataset.pressed;
    });
  };

  /** The finger is scrolling, not pressing. */
  const drop = () => {
    if (!held) return;
    clearTimeout(held.wait);
    if (held.inside && !held.wait) up();
    held = undefined;
  };

  const start = (event: TouchEvent) => {
    const element = (event.target as Element).closest<HTMLElement>(`${GROWS}, ${SHRINKS}`);
    // A button that left the page under the finger never says it was let go.
    if (event.touches.length === 1) held = undefined;
    if (held || !element || element.matches(":disabled")) return;
    const { identifier: id, clientX: x, clientY: y } = event.changedTouches[0];
    const box = element.getBoundingClientRect();
    element.style.setProperty("--px", `${x - box.left}px`);
    element.style.setProperty("--py", `${y - box.top}px`);
    held = { id, element, press: pressOf(element), x, y, inside: true, far: false, wait: 0 };
    // A card waits a moment, so the start of a scroll does not press it.
    if (element.matches(GROWS)) down();
    else held.wait = window.setTimeout(down, 60);
  };
  const touchOf = (event: TouchEvent) => [...event.changedTouches].find((each) => each.identifier === held?.id);
  const move = (event: TouchEvent) => {
    const finger = touchOf(event);
    if (!finger) return;
    const { element, press } = held!;
    const [x, y] = [finger.clientX - held!.x, finger.clientY - held!.y];
    const moved = Math.hypot(x, y);
    if (!element.matches(LEANS)) {
      if (moved > 10) drop();
      return;
    }
    held!.far ||= moved > 8;
    const inside = Math.abs(x) < element.offsetWidth / 2 + REACH && Math.abs(y) < element.offsetHeight / 2 + REACH;
    if (inside !== held!.inside) {
      held!.inside = inside;
      if (inside) down();
      else up();
    }
    if (inside && moved > 4) {
      // A full width button has only the sheet's margin to move in.
      const most = element.offsetWidth > 200 ? 8 : REACH;
      const now = press.read();
      press.go({ down: spring(now.down, 1, DOWN), x: spring(now.x, rubber(x, most), LEAN), y: spring(now.y, rubber(y, most), LEAN) });
    }
  };
  const end = (event: TouchEvent) => {
    if (!touchOf(event)) return;
    const { element, inside, far, wait } = held!;
    clearTimeout(wait);
    if (inside) up(true);
    held = undefined;
    // The browser makes no click after a finger slides, though the button is still held.
    if (!far) return;
    if (event.cancelable) event.preventDefault();
    if (inside) element.click();
  };
  document.addEventListener("touchstart", start, { passive: true });
  document.addEventListener("touchmove", move, { passive: true });
  document.addEventListener("touchend", end, { passive: false });
  document.addEventListener("touchcancel", drop);
  document.addEventListener("scroll", drop, true);
  return () => {
    document.removeEventListener("touchstart", start);
    document.removeEventListener("touchmove", move);
    document.removeEventListener("touchend", end);
    document.removeEventListener("touchcancel", drop);
    document.removeEventListener("scroll", drop, true);
  };
}
