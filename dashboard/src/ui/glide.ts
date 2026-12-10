import { useLayoutEffect, useRef } from "react";

/** Places a group's `.glider` under its active item, so the highlight slides between choices.
    Items are the group's children with `data-glide`. An index of -1 hides the highlight. */
export function useGlide<T extends HTMLElement>(index: number) {
  const group = useRef<T>(null);
  useLayoutEffect(() => {
    const box = group.current;
    if (!box) return;
    let ready = 0;
    const place = () => {
      // A hidden group (the sidebar on a phone) has no size. It waits, and lands without moving once shown.
      if (!box.offsetWidth) {
        box.removeAttribute("data-glide-ready");
        return;
      }
      if (!box.hasAttribute("data-glide-ready")) {
        cancelAnimationFrame(ready);
        ready = requestAnimationFrame(() => box.setAttribute("data-glide-ready", ""));
      }
      const item = box.querySelectorAll<HTMLElement>(":scope > [data-glide]")[index];
      box.toggleAttribute("data-glide-on", !!item);
      if (!item) return;
      box.style.setProperty("--glide-x", `${item.offsetLeft}px`);
      box.style.setProperty("--glide-y", `${item.offsetTop}px`);
      box.style.setProperty("--glide-w", `${item.offsetWidth}px`);
      box.style.setProperty("--glide-h", `${item.offsetHeight}px`);
    };
    // The first placement lands without moving. Only later changes slide.
    place();
    const watch = new ResizeObserver(place);
    watch.observe(box);
    return () => {
      cancelAnimationFrame(ready);
      watch.disconnect();
    };
  }, [index]);
  return group;
}
