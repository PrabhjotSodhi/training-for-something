import { useLayoutEffect, useRef, useState } from "react";

/** Reads the open page's own large title for the bar above it. `gone` is true once that title has scrolled past the
    middle of the bar, so the bar shows the name instead. It watches the title itself, so a pinned page behind a sheet keeps it right. */
export function useLargeTitle(page: string) {
  const bar = useRef<HTMLElement>(null);
  const [title, setTitle] = useState({ name: "", gone: false });
  useLayoutEffect(() => {
    const main = document.querySelector(`main[data-page="${CSS.escape(page)}"]`)!;
    const row = bar.current!.lastElementChild!.getBoundingClientRect();
    const line = row.top + row.height / 2;
    let large: HTMLElement | undefined;
    const sight = new IntersectionObserver((entries) => {
      const { isIntersecting, boundingClientRect } = entries.at(-1)!;
      setTitle({ name: large!.textContent!, gone: !isIntersecting && boundingClientRect.bottom <= line });
    }, { rootMargin: `${-line}px 0px 0px` });
    // A page draws its title again when its data arrives.
    const find = () => {
      const next = [...main.querySelectorAll("h1")].find((each) => each.checkVisibility());
      if (next === large) return;
      if (large) sight.unobserve(large);
      large = next;
      if (large) sight.observe(large);
      setTitle({ name: large?.textContent ?? "", gone: false });
    };
    find();
    const drawn = new MutationObserver(find);
    drawn.observe(main, { childList: true, subtree: true });
    return () => {
      drawn.disconnect();
      sight.disconnect();
    };
  }, [page]);
  return { bar, ...title };
}
