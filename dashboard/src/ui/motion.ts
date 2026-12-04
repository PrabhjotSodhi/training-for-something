/** Shared easing for overlays: a slow start and long settle to open, a firm ease to leave. */
export const ease = {
  open: "cubic-bezier(0.625, 0.05, 0, 1)",
  exit: "cubic-bezier(0.7, 0, 0.3, 1)",
  punch: "cubic-bezier(0.19, 1, 0.22, 1)",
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
