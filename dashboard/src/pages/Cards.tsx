import type { ReactNode } from "react";
import { catalogue } from "../catalogue";
import { pagesOf, type PageName } from "./pages";
import type { Overview } from "./useOverview";

/** One page's cards in the person's layout order, under anything the page puts first. */
export function Cards({ page, overview, reason, children }: { page: PageName; overview?: Overview; reason?: string; children?: ReactNode }) {
  if (reason) return <p className="error">The page cannot reach TFS: {reason}</p>;

  if (!overview)
    return (
      <div className="cards">
        <div className="card full" />
        <div className="card" />
        <div className="card" />
      </div>
    );

  const shown = overview.cards.filter((card) => pagesOf(card).includes(page)).flatMap((card) => {
    const entry = catalogue[card.type];
    if (entry) return [{ card, entry, full: entry.full }];
    console.warn(`TFS skips the unknown card type "${card.type}"`);
    return [];
  });
  // Half cards pair up. One left without a partner fills its row.
  let run = 0;
  shown.forEach((item, index) => {
    run = item.full ? 0 : run + 1;
    if (run % 2 === 1 && (shown[index + 1]?.full ?? true)) item.full = true;
  });

  return (
    <>
      {children}
      <div className="cards" data-page={page}>
        {shown.map(({ card, entry, full }, index) => (
          <div key={index} className={`card card-${card.type}${full ? " full" : ""}`}>
            {entry.draw(card)}
          </div>
        ))}
      </div>
    </>
  );
}
