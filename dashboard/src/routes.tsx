import type { ComponentType } from "react";
import { Food } from "./food/Food";
import { Labs } from "./labs/Labs";
import { Review } from "./labs/Review";
import { tabs, type Tab } from "./nav/tabs";
import { Metric } from "./body/Metric";
import { Body } from "./pages/Body";
import { Today } from "./pages/Today";
import { Training } from "./pages/Training";
import { Workout } from "./workout/Workout";
import { Settings } from "./Settings";
import { Welcome } from "./welcome/Welcome";
import { Recap2026, RECAP_HASH } from "./recap/2026/Recap2026";

/**
 * `tab` is the page lit in the sidebar and tab bar. A pushed page opens on top of its tab: it has a back button
 * to `back`, no page head, and Escape goes back too. A bare page hides the sidebar and tab bar.
 */
export type Back = { hash: string; label: string };
type Route = { page: ComponentType<{ hash: string }>; tab?: Tab | "Settings"; pushed?: boolean; back?: Back; bare?: boolean };

/** Where the back button goes. A marker opened from Labs goes back to Labs. A metric goes back to Body, a workout to Training. */
export function backOf(hash: string): Back | undefined {
  return hash.startsWith("#labs/") ? { hash: "#labs", label: "Labs" } : resolveRoute(hash).back;
}

/** Resolve a report, marker, metric or workout below its page. Unknown hashes open Today. */
export function resolveRoute(hash: string): Route {
  const root = hash.split("/")[0];
  if ((root === "#body" || root === "#training") && hash !== root) return routes[`${root}/`];
  return routes[hash] ?? (root === "#labs" || root === "#lab-review" ? routes[root] : routes[""]);
}

/** One name for each page: a tab's own hash, however its page was reached, or the hash as it is. */
export function pageOf(hash: string): string {
  const route = resolveRoute(hash);
  return route.pushed || route.bare ? hash : tabs.find((tab) => tab.name === route.tab)!.hash;
}

/** Every page by its location hash. */
export const routes: Record<string, Route> = {
  "": { page: Today, tab: "Today" },
  "#today": { page: Today, tab: "Today" },
  "#training": { page: Training, tab: "Training" },
  "#training/": { page: Workout, tab: "Training", pushed: true, back: { hash: "#training", label: "Training" } },
  "#body": { page: Body, tab: "Body" },
  "#body/": { page: Metric, tab: "Body", pushed: true, back: { hash: "#body", label: "Body" } },
  "#food": { page: Food, tab: "Food" },
  "#settings": { page: Settings, tab: "Settings", pushed: true, back: { hash: "#today", label: "Today" } },
  "#labs": { page: Labs, tab: "Body", pushed: true, back: { hash: "#body", label: "Body" } },
  "#lab-review": { page: Review, tab: "Body", pushed: true, back: { hash: "#labs", label: "Labs" } },
  "#welcome": { page: Welcome, pushed: true, bare: true },
  [RECAP_HASH]: { page: Recap2026, bare: true },
};
