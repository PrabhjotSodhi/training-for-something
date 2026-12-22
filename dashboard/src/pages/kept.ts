const today = () => new Date().toDateString();

/** A page's last answer, so the page opened again draws at once and its scroll spot can be restored.
    It lives in memory only. An answer from another day is dropped, since its today is not this one. */
export function keptAnswer<T>() {
  let kept: { day: string; answer: T } | undefined;
  return {
    get: () => (kept?.day === today() ? kept.answer : undefined),
    /** Returns the answer to show. One with nothing new is the kept one, so the page has nothing to draw again. */
    set(answer: T) {
      const same = kept && JSON.stringify(kept.answer) === JSON.stringify(answer);
      kept = { day: today(), answer: same ? kept!.answer : answer };
      return kept.answer;
    },
  };
}
