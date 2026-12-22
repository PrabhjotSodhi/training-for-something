import { useLayoutEffect } from "react";

/** Shared easing for overlays: a slow start and long settle to open, a firm ease to leave. */
export const ease = {
  open: "cubic-bezier(0.625, 0.05, 0, 1)",
  exit: "cubic-bezier(0.7, 0, 0.3, 1)",
  punch: "cubic-bezier(0.19, 1, 0.22, 1)",
  standard: "cubic-bezier(0.2, 0, 0, 1)",
  /** A settle with one soft overshoot. */
  elastic:
    "linear(0, 0.1529 2%, 0.3059 4%, 0.4568 6%, 0.6016 8%, 0.7311 10%, 0.8455 12%, 0.9386 14%, 1.0125 16%, 1.0679 18%, 1.1058 20%, 1.1309 22%, 1.1413 24%, 1.1425 26%, 1.1359 28%, 1.1242 30%, 1.1083 32%, 1.0909 34%, 1.0732 36%, 1.0559 38%, 1.0396 40%, 1.0254 42%, 1.0136 44%, 1.0036 46%, 0.9958 48%, 0.99 50%, 0.9867 52%, 0.9839 54%, 0.9833 56%, 0.9839 58%, 0.9849 60%, 0.9863 62%, 0.9879 64%, 0.9897 66%, 0.9914 68%, 0.9932 70%, 0.9949 72%, 0.9965 74%, 0.998 76%, 0.9994 78%, 1.0005 80%, 1.0014 82%, 1.0018 84%, 1.002 86%, 1.002 88%, 1.0019 90%, 1.0016 92%, 1.0012 94%, 1.0008 96%, 1.0003 98%, 1)",
};

/** Run one animation, or finish at once when the person asked for reduced motion. */
export function play(
  element: Element,
  keyframes: Keyframe[],
  options: KeyframeAnimationOptions,
): Promise<unknown> {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return Promise.resolve();
  return element.animate(keyframes, { fill: "both", ...options }).finished.catch(() => undefined);
}

let entered = false;

/** The first page of a visit rises in card by card once its data is drawn. Later pages only fade in (Shell). */
export function useEntrance(ready: boolean) {
  useLayoutEffect(() => {
    if (!ready || entered) return;
    entered = true;
    // A page that loads under a swipe has no entrance of its own.
    const main = document.querySelector("main.page:not([data-layer])");
    if (!main) return;
    const all = [...main.querySelectorAll(".plate, .card, .tile, .body-group-name")];
    const items = all.filter((item) => !all.some((other) => other !== item && other.contains(item)));
    items.forEach((item, index) =>
      play(item, [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], {
        duration: 240,
        delay: Math.min(index, 5) * 16,
        easing: ease.punch,
        fill: "backwards",
      }),
    );
  }, [ready]);
}
