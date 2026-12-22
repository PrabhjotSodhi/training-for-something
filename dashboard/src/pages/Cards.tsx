import type { ReactNode } from "react";
import { catalogue } from "../catalogue";
import { pagesOf, type PageName } from "./pages";
import type { Overview } from "./useOverview";
import { useEntrance } from "../ui/motion";
import { keepsData, LoadError } from "../ui/Reach";

/** One page's cards in the person's layout order, under anything the page puts first, after the page's own full card (lead) and before its half cards (more). */
export function Cards({ page, overview, reason, children, lead, busy, more = [] }: { page: PageName; overview?: Overview; reason?: Error; children?: ReactNode; lead?: ReactNode; busy?: boolean; more?: { type: string; node: ReactNode }[] }) {
  useEntrance(!!overview && !reason);
  const failed = <LoadError error={reason} data={!!overview} />;
  if (!keepsData(reason)) return failed;

  if (!overview)
    return (
      <>
        {failed}
        <div className="grid cards">
          <div className="card full" />
          <div className="card" />
          <div className="card" />
        </div>
      </>
    );

  const shown: { type: string; node: ReactNode; full: boolean }[] = overview.cards.filter((card) => pagesOf(card).includes(page)).flatMap((card) => {
    const entry = catalogue[card.type];
    if (entry) return [{ type: card.type, node: entry.draw(card), full: !!entry.full }];
    console.warn(`TFS skips the unknown card type "${card.type}"`);
    return [];
  });
  shown.push(...more.map((item) => ({ ...item, full: false })));
  // Half cards pair up. One left without a partner fills its row.
  let run = 0;
  shown.forEach((item, index) => {
    run = item.full ? 0 : run + 1;
    if (run % 2 === 1 && (shown[index + 1]?.full ?? true)) item.full = true;
  });

  return (
    <>
      {failed}
      {children}
      <div className={`grid cards${busy ? " refreshing" : ""}`} data-page={page} aria-busy={busy}>
        {lead && <div className="card full">{lead}</div>}
        {shown.map(({ type, node, full }, index) => (
          <div key={index} className={`card card-${type}${full ? " full" : ""}`}>
            {node}
          </div>
        ))}
      </div>
    </>
  );
}
