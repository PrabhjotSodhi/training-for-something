import { LEANS } from "./press";
import { calm, clamp, fade, Mover, rubber, spring, throwBy, tracker, type Feel } from "./spring";

const OPEN: Feel = { duration: 0.4, bounce: 0 };
const BACK: Feel = { duration: 0.4, bounce: 0.2 };
const CLOSE: Feel = { duration: 0.35, bounce: 0 };
/** The furthest a sheet gives when pulled up. */
const GIVE = 48;
/** A finger moves this far before it is a pull and not a tap. */
const SLOP = 6;

type Pull = { id: number; x: number; y: number; from: number; claimed: boolean; trail: ReturnType<typeof tracker> };

/** A phone sheet on a touch screen rides one spring: it rises, follows a pull, can be thrown shut, and can be caught while it moves. */
export function phoneSheet(dialog: HTMLDialogElement, close: () => void) {
  let tall = 1;
  let pull: Pull | undefined;
  /** Thrown, but still open until it has left the screen. */
  let thrown = false;
  let closing = false;
  /** Something is typed or picked, so a throw springs back. Only Close may drop it. */
  let unsaved = false;
  /** With Reduce Motion the sheet fades where it is. */
  let still: number | undefined;

  const mover = new Mover({ y: 0 }, { y: 0.5 }, ({ y: [y] }) => {
    const shown = clamp(1 - y / tall, 0, 1).toFixed(3);
    const place = still ?? y;
    return [
      [dialog, { transform: place ? `translateY(${place.toFixed(2)}px)` : "none", opacity: still === undefined ? "1" : shown }],
      [dialog, { opacity: shown }, "::backdrop"],
    ];
  });
  const measure = () => { tall = dialog.offsetHeight + (parseFloat(dialog.style.getPropertyValue("--below")) || 0); };
  const travel = (to: number, feel: Feel) => {
    const now = mover.read().y;
    if (!calm()) return mover.go({ y: spring(now, to, feel) });
    if (to) still = now[0];
    return mover.go({ y: fade(now, to) });
  };

  const settle = () => {
    thrown = false;
    if (still) still = 0;
    mover.state.y[1] = clamp(mover.read().y[1], -1500, 1500);
    travel(0, BACK);
  };
  const leave = () => {
    thrown = true;
    travel(tall, CLOSE).then((left) => {
      if (!left || !thrown) return;
      close();
      // Whoever opened the sheet may keep it open.
      requestAnimationFrame(() => { if (thrown && dialog.open) settle(); });
    });
  };

  const start = (event: TouchEvent) => {
    const target = event.target as Element;
    if (event.touches.length === 1) pull = undefined;
    const { identifier: id, clientX: x, clientY: y } = event.changedTouches[0];
    if (pull || closing || target.closest("dialog") !== dialog || y < dialog.getBoundingClientRect().top) return;
    const caught = mover.moving;
    if (!caught && target.closest(`input, textarea, select, ${LEANS}`)) return;
    if (caught) {
      mover.hold();
      thrown = false;
      still = undefined;
    }
    pull = { id, x, y, from: mover.state.y[0], claimed: false, trail: tracker() };
    pull.trail.add(y, event.timeStamp);
  };
  const move = (event: TouchEvent) => {
    const finger = [...event.changedTouches].find((each) => each.identifier === pull?.id);
    if (!finger) return;
    const { clientX: x, clientY: y } = finger;
    if (!pull!.claimed) {
      const [dx, dy] = [x - pull!.x, y - pull!.y];
      if (Math.hypot(dx, dy) < SLOP) return;
      if (!pull!.from && !mine(event.target as Element, dx, dy, event.cancelable)) return void (pull = undefined);
      Object.assign(pull!, { claimed: true, y: pull!.y + Math.sign(dy) * SLOP });
      measure();
    }
    if (event.cancelable) event.preventDefault();
    pull!.trail.add(y, event.timeStamp);
    const place = pull!.from + y - pull!.y;
    mover.set({ y: [place < 0 ? rubber(place, GIVE) : place, 0] });
  };
  /** The sheet moves only for a pull down that nothing inside it can scroll for. */
  const mine = (target: Element, dx: number, dy: number, free: boolean) => {
    if (!free || Math.abs(dy) < Math.abs(dx)) return false;
    if (target.closest(".sheet-header")) return true;
    for (let each: Element | null = target; each; each = each === dialog ? null : each.parentElement) if (each.scrollTop > 0) return false;
    return dy > 0;
  };
  const end = (event: TouchEvent) => {
    if (!pull || ![...event.changedTouches].some((each) => each.identifier === pull!.id)) return;
    const { claimed, trail } = pull;
    pull = undefined;
    if (!claimed && !mover.state.y[0]) return;
    // The pull was not a tap on whatever sits under the finger.
    if (claimed && event.cancelable) event.preventDefault();
    const speed = event.type === "touchend" && claimed ? trail.speed(event.timeStamp) : 0;
    mover.state.y[1] = speed;
    if (!unsaved && speed > -50 && mover.state.y[0] + throwBy(speed) > tall / 2) leave();
    else settle();
  };
  const changed = (event: Event) => {
    const target = event.target as Element;
    if (event.type === "input" ? !target.matches("[inputmode=search]") : target.closest(".saves > .sheet-body button:not([aria-expanded])")) unsaved = true;
  };

  dialog.addEventListener("touchstart", start, { passive: true });
  dialog.addEventListener("touchmove", move, { passive: false });
  dialog.addEventListener("touchend", end, { passive: false });
  dialog.addEventListener("touchcancel", end);
  dialog.addEventListener("input", changed);
  dialog.addEventListener("click", changed);

  return {
    rise() {
      if (!dialog.open) {
        dialog.showModal();
        measure();
        unsaved = false;
        mover.hold();
        mover.set({ y: [tall, 0] });
      }
      closing = thrown = false;
      still = calm() ? 0 : undefined;
      travel(0, OPEN).then((up) => { if (up) still = undefined; });
    },
    /** Resolves true once it is off the screen. */
    fall() {
      closing = true;
      pull = undefined;
      if (thrown) {
        mover.hold();
        thrown = false;
        return Promise.resolve(true);
      }
      measure();
      return travel(tall, CLOSE);
    },
    /** A tap while the sheet leaves is for the page behind. Not a second tap on the button that closed it. */
    passes: (target: Element) => (target === dialog ? thrown || closing : closing && !target.closest("button, a, label, input")),
    stop() {
      mover.hold();
      dialog.removeEventListener("touchstart", start);
      dialog.removeEventListener("touchmove", move);
      dialog.removeEventListener("touchend", end);
      dialog.removeEventListener("touchcancel", end);
      dialog.removeEventListener("input", changed);
      dialog.removeEventListener("click", changed);
    },
  };
}
