import { useEffect, useRef, useState } from "react";

const DURATION_MS = 800;

/** Show a number. When `animate` is on and the value changes, count from the old value over 800 ms. */
export function useCountUp(value: number | null, animate: boolean): number | null {
  const [shown, setShown] = useState(value);
  const last = useRef(value);

  useEffect(() => {
    const from = last.current;
    last.current = value;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!animate || still || from === null || value === null || from === value) {
      setShown(value);
      return;
    }
    const start = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const progress = Math.min(1, (now - start) / DURATION_MS);
      setShown(from + (value - from) * (1 - (1 - progress) ** 3));
      if (progress < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [value, animate]);

  return shown;
}
