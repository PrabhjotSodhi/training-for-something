import type { Card } from "../catalogue";

export type PageName = "today" | "training";

/** The pages a card shows on. Body draws its own tiles, so sleep, body trends and Labs show only on Today when they do. */
export function pagesOf(card: Card): PageName[] {
  switch (card.type) {
    case "lift":
    case "sets_by_muscle":
      return ["training"];
    case "sleep":
      return [];
    case "trend":
      return card.metric === "training_load" ? ["today"] : [];
    case "labs":
      return card.data.outside.length ? ["today"] : [];
    default:
      return ["today"];
  }
}
