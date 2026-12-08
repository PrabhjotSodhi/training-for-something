import type { ComponentType } from "react";
import { Food } from "./food/Food";
import { Labs } from "./labs/Labs";
import { Review } from "./labs/Review";
import { Overview } from "./Overview";
import { Settings } from "./Settings";
import { Welcome } from "./welcome/Welcome";

/** A page opened on top of another has a back button, no gear, and closes with Escape. */
type Route = { page: ComponentType; pushed?: boolean };

/** Resolve a report or marker below its page. Unknown hashes keep the Overview fallback. */
export function resolveRoute(hash: string): Route {
  const root = hash.split("/")[0];
  return routes[hash] ?? (root === "#labs" || root === "#lab-review" ? routes[root] : routes[""]);
}

/** Every page by its location hash. Any other hash opens the Overview. */
export const routes: Record<string, Route> = {
  "": { page: Overview },
  "#settings": { page: Settings, pushed: true },
  "#labs": { page: Labs, pushed: true },
  "#lab-review": { page: Review, pushed: true },
  "#food": { page: Food, pushed: true },
  "#welcome": { page: Welcome, pushed: true },
};
