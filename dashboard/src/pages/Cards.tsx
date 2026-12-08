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

  return (
    <>
      {children}
      <div className="cards" data-page={page}>
        {overview.cards.filter((card) => pagesOf(card).includes(page)).map((card, index) => {
          const entry = catalogue[card.type];
          if (!entry) {
            console.warn(`TFS skips the unknown card type "${card.type}"`);
            return null;
          }
          return (
            <div key={index} className={`card card-${card.type}${entry.full ? " full" : ""}`}>
              {entry.draw(card)}
            </div>
          );
        })}
      </div>
    </>
  );
}
